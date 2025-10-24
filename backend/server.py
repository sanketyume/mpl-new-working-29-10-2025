from fastapi import FastAPI, APIRouter, HTTPException, Depends, status, UploadFile, File, WebSocket, WebSocketDisconnect
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional, Dict, Any, Tuple
import uuid
from datetime import datetime, timezone, timedelta
import jwt
import bcrypt
import hashlib
import base64
import json
from enum import Enum
from config import WEIGHT_TOLERANCE, BARCODE_UNIQUENESS, STATION_LOCKING, MULTI_SCAN_STEPS, SUPERVISOR_PIN
from database import get_database, close_database

# Packing Steps Configuration (for audit trail)
PACKING_STEPS = {
    1: {"name": "Select MPL", "description": "Confirm MPL line for packing"},
    2: {"name": "Scan Station Barcode", "description": "Scan station barcode"},
    3: {"name": "Identify Coil (Pre-Weighing)", "description": "Scan coil barcode to bind identity"},
    4: {"name": "Take Bare (Net) Weight", "description": "Enter net weight"},
    5: {"name": "Place Coil on Manual Station", "description": "Physical control matches digital lock"},
    6: {"name": "Remove Duplicate ID Barcode", "description": "Remove ID sticker (duplicate of OD)"},
    7: {"name": "Park ID Sticker on Station Board", "description": "Paste ID sticker on station board"},
    8: {"name": "Link Coil ↔ Station (Duo-Scan)", "description": "Scan OD on coil + Station barcode"},
    9: {"name": "System Validation", "description": "Validate labels, link, identity chain"},
    10: {"name": "Photo Evidence (Bare Stage)", "description": "Photo showing OD on coil + ID on board"},
    11: {"name": "Start Packing to Metal Jacketing", "description": "Progress only after identity locked"},
    12: {"name": "Acknowledge Ready for Metal Jacketing", "description": "Explicit human checkpoint"},
    13: {"name": "Move ID Sticker to Metal Jacket", "description": "Keep continuous identity"},
    14: {"name": "Write Coil Details on Jacket", "description": "Write CoilNo, Thickness, Width"},
    15: {"name": "Scan Jacket + OD (Duo-Scan)", "description": "Scan Metal Jacket sticker + Coil OD"},
    16: {"name": "System Validation", "description": "Sequence & consistency validation"},
    17: {"name": "Photo Evidence (Jacket Stage)", "description": "Photo showing jacket label + OD"},
    18: {"name": "Mark Complete Packing (Pre-Gross)", "description": "Formal checkpoint before weight closure"},
    19: {"name": "Lift Coil to Gross Weight Station", "description": "Control flow"},
    20: {"name": "Scan Jacket + Gross Weight", "description": "Scan jacket + capture gross weight"},
    21: {"name": "Move to FG Label Pasting Station", "description": "Final labeling in controlled zone"},
    22: {"name": "Generate Final FG Sticker", "description": "Create unique shipping identity"},
    23: {"name": "Scan FG + Jacket (Duo-Scan)", "description": "Bind new shipping identity to coil"},
    24: {"name": "System Validation", "description": "Final FG & Jacket validation"},
    25: {"name": "Paste FG Sticker on Coil", "description": "Physical label matches validated digital state"},
    26: {"name": "Photo Final Evidence", "description": "Photo of FG label on coil"},
    27: {"name": "Close Session & Release Station", "description": "Final audit, unlock station"}
}

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# Database connection (will be initialized on startup)
db = None

# JWT Configuration
JWT_SECRET = os.environ.get('JWT_SECRET', 'mpl-secret-key-change-in-production')
JWT_ALGORITHM = 'HS256'
JWT_EXPIRATION_HOURS = 24

security = HTTPBearer()

# Create the main app
app = FastAPI()
api_router = APIRouter(prefix="/api")

# WebSocket Connection Manager
class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        self.active_connections.remove(websocket)

    async def broadcast(self, message: dict):
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except Exception:
                pass

manager = ConnectionManager()

# Enums
class UserRole(str, Enum):
    ADMIN = "ADMIN"
    PLANNER = "PLANNER"
    OPERATOR = "OPERATOR"
    SUPERVISOR = "SUPERVISOR"
    MANAGER = "MANAGER"

class MESStatus(str, Enum):
    ZA = "ZA"  # Available
    ZR = "ZR"  # Reserved
    ZP = "ZP"  # In Progress
    ZC = "ZC"  # Completed

class PackingStatus(str, Enum):
    NOT_STARTED = "NOT_STARTED"
    IN_PROGRESS = "IN_PROGRESS"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    ABORTED = "ABORTED"


# Helper Functions for Phase 1 (Ship-Safe)

async def check_barcode_uniqueness(barcode: str, barcode_type: str = "COIL", current_work_order_id: str = None) -> bool:
    """
    Check if barcode is unique within retention period (2 days, plant-wide).
    Excludes scans from current work order (for redo scenarios).
    Returns True if unique (safe to use), False if duplicate found.
    """
    if barcode_type not in BARCODE_UNIQUENESS["check_types"]:
        return True  # Skip check for types not configured
    
    retention_days = BARCODE_UNIQUENESS["retention_days"]
    cutoff_date = datetime.now(timezone.utc) - timedelta(days=retention_days)
    
    # Check in scans collection (exclude current work order)
    query = {
        "barcode": barcode,
        "timestamp": {"$gte": cutoff_date.isoformat()}
    }
    
    # Exclude scans from current work order to allow redo
    if current_work_order_id:
        query["work_order_id"] = {"$ne": current_work_order_id}
    
    duplicate_scan = await db.scans.find_one(query)
    
    if duplicate_scan:
        return False
    
    # Check in work_orders for FG codes (exclude current work order)
    if barcode_type == "FG":
        fg_query = {
            "fg_code": barcode,
            "created_at": {"$gte": cutoff_date.isoformat()}
        }
        if current_work_order_id:
            fg_query["id"] = {"$ne": current_work_order_id}
        
        duplicate_fg = await db.work_orders.find_one(fg_query)
        if duplicate_fg:
            return False
    
    return True

async def validate_weight_tolerance(net_weight: float, gross_weight: float) -> Dict[str, Any]:
    """
    Validate gross weight against net weight using configured tolerance rules.
    Returns: {
        "valid": bool,
        "delta_kg": float,
        "delta_percent": float,
        "tolerance_band": str,
        "error_message": str (if invalid)
    }
    """
    # Ensure weights are float (MS SQL might return Decimal)
    net_weight = float(net_weight)
    gross_weight = float(gross_weight)
    
    # Convert tons to kg
    net_kg = net_weight * 1000
    gross_kg = gross_weight * 1000
    delta_kg = gross_kg - net_kg
    delta_percent = (delta_kg / net_kg) * 100 if net_kg > 0 else 0
    
    # Floor rule: gross must exceed net
    if gross_weight < net_weight:
        return {
            "valid": False,
            "delta_kg": delta_kg,
            "delta_percent": delta_percent,
            "tolerance_band": "FLOOR_VIOLATION",
            "error_message": f"Gross weight ({gross_weight}t) cannot be less than net weight ({net_weight}t)"
        }
    
    # Minimum delta rule
    min_delta = WEIGHT_TOLERANCE["floor_rules"]["minimum_delta_kg"]
    if delta_kg < min_delta:
        return {
            "valid": False,
            "delta_kg": delta_kg,
            "delta_percent": delta_percent,
            "tolerance_band": "MINIMUM_DELTA_VIOLATION",
            "error_message": f"Packaging weight too low: {delta_kg:.2f}kg. Minimum required: {min_delta}kg"
        }
    
    # Find applicable tolerance band
    tolerance_band = None
    for band in WEIGHT_TOLERANCE["tolerance_bands"]:
        if net_kg <= band["net_weight_max_kg"]:
            tolerance_band = band
            break
    
    if not tolerance_band:
        tolerance_band = WEIGHT_TOLERANCE["tolerance_bands"][-1]
    
    # Check band limits
    if delta_kg < tolerance_band["delta_min_kg"] or delta_kg > tolerance_band["delta_max_kg"]:
        # Check percentage guard
        if WEIGHT_TOLERANCE["percentage_guard"]["enabled"]:
            max_percent = WEIGHT_TOLERANCE["percentage_guard"]["max_delta_percent"]
            if delta_percent <= max_percent:
                # Pass on percentage guard
                return {
                    "valid": True,
                    "delta_kg": delta_kg,
                    "delta_percent": delta_percent,
                    "tolerance_band": f"{tolerance_band['description']} (% guard)",
                    "warning": f"Delta {delta_kg:.2f}kg exceeds band but within {max_percent}% guard"
                }
        
        return {
            "valid": False,
            "delta_kg": delta_kg,
            "delta_percent": delta_percent,
            "tolerance_band": tolerance_band["description"],
            "error_message": f"Packaging weight {delta_kg:.2f}kg out of tolerance. Expected: {tolerance_band['delta_min_kg']}-{tolerance_band['delta_max_kg']}kg for {tolerance_band['description']}"
        }
    
    # All checks passed
    return {
        "valid": True,
        "delta_kg": delta_kg,
        "delta_percent": delta_percent,
        "tolerance_band": tolerance_band["description"]
    }

async def check_station_availability(station_id: str, mpl: str) -> Dict[str, Any]:
    """
    Check if station is available for new session (hard block enforcement).
    Returns: {
        "available": bool,
        "current_work_order_id": str (if occupied),
        "error_message": str (if not available)
    }
    """
    station = await db.stations.find_one({"mpl": mpl, "station_code": station_id})
    
    if not station:
        return {
            "available": False,
            "error_message": f"Station {station_id} not found in {mpl}"
        }
    
    if station["state"] == "OCCUPIED" and station.get("current_work_order_id"):
        if STATION_LOCKING["hard_block"]:
            return {
                "available": False,
                "current_work_order_id": station["current_work_order_id"],
                "error_message": f"Station {mpl}-{station_id} is OCCUPIED with work order. Supervisor takeover required."
            }
    
    return {"available": True}

def validate_supervisor_pin(pin: str) -> bool:
    """
    Validate supervisor PIN.
    Returns True if PIN is valid.
    """
    # In production, this should check against hashed PINs in database
    # For now, using configured default PIN
    return pin == SUPERVISOR_PIN["default_pin"]

async def validate_identity_chain(work_order_id: str, new_scan: str, step_number: int) -> Dict[str, Any]:
    """
    Validate that scanned barcode matches the coil_id from Step 3 throughout the packing process.
    This enforces the identity chain: Step 3 coil_id must equal all subsequent coil-related scans.
    
    Returns: {
        "valid": bool,
        "step3_coil_id": str,
        "scanned_coil_id": str,
        "error_message": str (if invalid)
    }
    """
    # Get Step 3 coil scan to establish identity (exclude superseded)
    step3_scan = await db.scans.find_one({
        "work_order_id": work_order_id,
        "step_number": 3,
        "scan_type": "COIL",
        "is_superseded": {"$ne": True}
    })
    
    if not step3_scan:
        return {
            "valid": False,
            "error_message": "No Step 3 coil scan found. Identity chain cannot be validated."
        }
    
    # Parse Step 3 barcode to extract coil_id
    import re
    pattern = r'^(\S+)\s+'
    step3_match = re.match(pattern, step3_scan["barcode"])
    
    if not step3_match:
        return {
            "valid": False,
            "error_message": "Step 3 barcode format invalid. Cannot extract coil ID."
        }
    
    step3_coil_id = step3_match.group(1)
    
    # Parse new scan to extract coil_id
    new_scan_match = re.match(pattern, new_scan)
    
    if not new_scan_match:
        # If no pattern match, assume the scan IS the coil_id (for jacket/FG scans)
        scanned_coil_id = new_scan
    else:
        scanned_coil_id = new_scan_match.group(1)
    
    # Compare
    if step3_coil_id != scanned_coil_id:
        return {
            "valid": False,
            "step3_coil_id": step3_coil_id,
            "scanned_coil_id": scanned_coil_id,
            "error_message": f"Identity chain broken! Step 3 coil: {step3_coil_id}, Current scan: {scanned_coil_id}"
        }
    
    return {
        "valid": True,
        "step3_coil_id": step3_coil_id,
        "scanned_coil_id": scanned_coil_id
    }

def validate_password_complexity(password: str) -> Dict[str, Any]:
    """
    Validate password against ISO 27001:2022 compliant policy:
    - Minimum 8 characters
    - At least one uppercase letter
    - At least one lowercase letter
    - At least one number
    - At least one special character
    
    Returns: {"valid": bool, "errors": [list of error messages]}
    """
    errors = []
    
    if len(password) < 8:
        errors.append("Password must be at least 8 characters long")
    
    if not any(c.isupper() for c in password):
        errors.append("Password must contain at least one uppercase letter")
    
    if not any(c.islower() for c in password):
        errors.append("Password must contain at least one lowercase letter")
    
    if not any(c.isdigit() for c in password):
        errors.append("Password must contain at least one number")
    
    # Special characters
    special_chars = "!@#$%^&*()_+-=[]{}|;:,.<>?"
    if not any(c in special_chars for c in password):
        errors.append("Password must contain at least one special character (!@#$%^&*()_+-=[]{}|;:,.<>?)")
    
    return {
        "valid": len(errors) == 0,
        "errors": errors
    }

async def check_password_history(user_id: str, new_password: str) -> bool:
    """
    Check if password was used in last 3 passwords (ISO 27001:2022 - A.5.18)
    Returns: True if password is allowed (not in history), False if reused
    """
    # Get last 3 password hashes for this user
    password_history = await db.password_history.find(
        {"user_id": user_id},
        {"_id": 0}
    ).sort("created_at", -1).limit(3).to_list(None)
    
    # Check if new password matches any in history
    for hist in password_history:
        if bcrypt.checkpw(new_password.encode('utf-8'), hist["password_hash"].encode('utf-8')):
            return False
    
    return True

async def save_password_to_history(user_id: str, password_hash: str):
    """
    Save password hash to history for compliance tracking
    ISO 27001:2022 - A.5.18 (Password management)
    """
    history_entry = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "password_hash": password_hash,
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.password_history.insert_one(history_entry)
    
    # Keep only last 10 entries for audit purposes (even though we check last 3)
    all_history = await db.password_history.find(
        {"user_id": user_id}
    ).sort("created_at", -1).to_list(None)
    
    if len(all_history) > 10:
        # Delete oldest entries beyond 10
        for old_entry in all_history[10:]:
            await db.password_history.delete_one({"id": old_entry["id"]})



async def mark_old_records_as_superseded(work_order_id: str, step_number: int):
    """
    Mark old records as superseded when a step is re-executed.
    This maintains audit trail while ensuring reports show only latest data.
    
    Marks as superseded:
    - step_executions for this step
    - scans for this step
    - photos for this step  
    - weights for this step
    """
    # Mark old step executions as superseded
    # Note: For MS SQL, use {"$ne": True} instead of {"$exists": False}
    # because is_superseded has a default value of 0/FALSE, so it's never NULL
    await db.step_executions.update_many(
        {
            "work_order_id": work_order_id,
            "step_number": step_number,
            "is_superseded": {"$ne": True}  # Mark all non-superseded records
        },
        {"$set": {"is_superseded": True, "superseded_at": datetime.now(timezone.utc).isoformat()}}
    )
    
    # Mark old scans as superseded
    await db.scans.update_many(
        {
            "work_order_id": work_order_id,
            "step_number": step_number,
            "is_superseded": {"$ne": True}
        },
        {"$set": {"is_superseded": True, "superseded_at": datetime.now(timezone.utc).isoformat()}}
    )
    
    # Mark old photos as superseded
    await db.photos.update_many(
        {
            "work_order_id": work_order_id,
            "step_number": step_number,
            "is_superseded": {"$ne": True}
        },
        {"$set": {"is_superseded": True, "superseded_at": datetime.now(timezone.utc).isoformat()}}
    )
    
    # Mark old weights as superseded
    # Weights don't have step_number, so we use weight_type
    # Step 4 = NET weight, Step 20 = GROSS weight
    weight_type = None
    if step_number == 4:
        weight_type = "NET"
    elif step_number == 20:
        weight_type = "GROSS"
    
    if weight_type:
        await db.weights.update_many(
            {
                "work_order_id": work_order_id,
                "weight_type": weight_type,
                "is_superseded": {"$ne": True}  # Mark all non-superseded records
            },
            {"$set": {"is_superseded": True, "superseded_at": datetime.now(timezone.utc).isoformat()}}
        )
    
    print(f"[DEBUG] Marked old records as superseded for work_order={work_order_id}, step={step_number}")


# ===== SHIFT HELPER FUNCTIONS =====

def time_to_minutes(time_str: str) -> int:
    """Convert HH:MM or HH:MM:SS time string to minutes since midnight"""
    time_parts = time_str.split(':')
    hours = int(time_parts[0])
    minutes = int(time_parts[1])
    # Ignore seconds if present (HH:MM:SS format)
    return hours * 60 + minutes

def get_current_shift_name(timestamp: datetime = None) -> str:
    """
    Determine which shift a timestamp falls into
    Returns shift name or "Unknown" if no shift found
    """
    if timestamp is None:
        timestamp = datetime.now(timezone.utc)
    
    # Convert to minutes since midnight
    current_minutes = timestamp.hour * 60 + timestamp.minute
    
    # This is a synchronous function, so we can't use async/await
    # We'll create an async wrapper for actual usage
    return "Default"  # Placeholder, will be replaced by async function

async def get_shift_for_timestamp(timestamp: datetime) -> Optional[Dict]:
    """
    Get shift information for a given timestamp
    Returns shift dict or None if no shift found
    """
    # Get all active shifts
    shifts = await db.shifts.find({"is_active": True}, {"_id": 0}).to_list(None)
    
    if not shifts:
        return None
    
    # Convert timestamp to minutes since midnight
    current_minutes = timestamp.hour * 60 + timestamp.minute
    
    # Check each shift
    for shift in shifts:
        start_minutes = time_to_minutes(shift["start_time"])
        end_minutes = time_to_minutes(shift["end_time"])
        
        # Handle shifts that cross midnight (e.g., 22:00 to 06:00)
        if end_minutes < start_minutes:
            # Shift crosses midnight
            if current_minutes >= start_minutes or current_minutes < end_minutes:
                return shift
        else:
            # Normal shift (e.g., 06:00 to 14:00)
            if start_minutes <= current_minutes < end_minutes:
                return shift
    
    return None

async def get_shift_boundaries(shift_name: str, reference_date: datetime) -> Tuple[datetime, datetime]:
    """
    Get start and end datetime for a shift on a specific date
    Handles shifts that cross midnight
    """
    shift = await db.shifts.find_one({"name": shift_name, "is_active": True}, {"_id": 0})
    
    if not shift:
        raise HTTPException(status_code=404, detail=f"Shift {shift_name} not found")
    
    # Parse shift times
    start_time_parts = shift["start_time"].split(":")
    end_time_parts = shift["end_time"].split(":")
    
    # Create start datetime
    start_dt = reference_date.replace(
        hour=int(start_time_parts[0]),
        minute=int(start_time_parts[1]),
        second=0,
        microsecond=0
    )
    
    # Create end datetime
    end_dt = reference_date.replace(
        hour=int(end_time_parts[0]),
        minute=int(end_time_parts[1]),
        second=0,
        microsecond=0
    )
    
    # If end time is before start time, shift crosses midnight
    if time_to_minutes(shift["end_time"]) < time_to_minutes(shift["start_time"]):
        end_dt = end_dt + timedelta(days=1)
    
    return start_dt, end_dt

def check_shift_overlap(new_start: str, new_end: str, existing_shifts: List[Dict], exclude_shift_id: str = None) -> bool:
    """
    Check if new shift times overlap with existing shifts
    Returns True if overlap detected, False otherwise
    """
    new_start_minutes = time_to_minutes(new_start)
    new_end_minutes = time_to_minutes(new_end)
    
    # Handle midnight crossing for new shift
    new_crosses_midnight = new_end_minutes < new_start_minutes
    
    for shift in existing_shifts:
        # Skip the shift being updated
        if exclude_shift_id and shift.get("id") == exclude_shift_id:
            continue
        
        if not shift.get("is_active", True):
            continue
        
        existing_start_minutes = time_to_minutes(shift["start_time"])
        existing_end_minutes = time_to_minutes(shift["end_time"])
        existing_crosses_midnight = existing_end_minutes < existing_start_minutes
        
        # Check for overlap
        if new_crosses_midnight and existing_crosses_midnight:
            # Both cross midnight - they will overlap
            return True
        elif new_crosses_midnight:
            # New shift crosses midnight, existing doesn't
            # Overlap if: existing starts before new ends OR existing ends after new starts
            if existing_start_minutes < new_end_minutes or existing_end_minutes > new_start_minutes:
                return True
        elif existing_crosses_midnight:
            # Existing crosses midnight, new doesn't
            if new_start_minutes < existing_end_minutes or new_end_minutes > existing_start_minutes:
                return True
        else:
            # Neither crosses midnight - standard overlap check
            if not (new_end_minutes <= existing_start_minutes or new_start_minutes >= existing_end_minutes):
                return True
    
    return False


class StationState(str, Enum):
    IDLE = "IDLE"
    OCCUPIED = "OCCUPIED"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    COMPLETED = "COMPLETED"
    LOCKED = "LOCKED"

class PackingStyle(str, Enum):
    DOM1 = "DOM1"
    DOM2 = "DOM2"
    EXP1 = "EXP1"
    EXP2 = "EXP2"

# Models
class UserLogin(BaseModel):
    username: str
    password: str

class UserCreate(BaseModel):
    username: str
    password: str
    role: UserRole
    full_name: str

class User(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    username: str
    role: UserRole
    full_name: str
    status: str = "ACTIVE"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_login: Optional[datetime] = None

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: User

class UserUpdate(BaseModel):
    username: Optional[str] = None
    full_name: Optional[str] = None
    role: Optional[UserRole] = None
    status: Optional[str] = None

class ChangePassword(BaseModel):
    user_id: str
    new_password: str
    
class ChangeOwnPassword(BaseModel):
    current_password: str
    new_password: str

class PasswordHistory(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    password_hash: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Coil(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    coil_id: str  # e.g., "24AC40002"
    mes_status: MESStatus = MESStatus.ZA
    thickness: float  # mm
    width: float  # mm
    diameter: float  # mm
    net_weight: float  # tons
    gross_weight: Optional[float] = None
    packing_style: PackingStyle
    customer: Optional[str] = None
    order_number: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class CoilCreate(BaseModel):
    coil_id: str
    thickness: float
    width: float
    diameter: float
    net_weight: float
    packing_style: PackingStyle
    customer: Optional[str] = None
    order_number: Optional[str] = None

class WorkOrder(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    coil_id: str
    coil: Optional[Dict[str, Any]] = None
    assigned_mpl: Optional[str] = None  # MPL1, MPL2, MPL3
    assigned_station: Optional[str] = None  # MPS1-MPS20
    packing_status: PackingStatus = PackingStatus.NOT_STARTED
    current_step: int = 0
    assigned_by: Optional[str] = None
    assigned_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    operator_id: Optional[str] = None
    shift_name: Optional[str] = None  # Auto-detected shift name (e.g., "Shift-A")
    shift_id: Optional[str] = None  # Shift ID for tracking
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class AssignWorkOrder(BaseModel):
    coil_ids: List[str]
    mpl: str  # MPL1, MPL2, or MPL3 - for reference only, operator will choose in workflow

class StartPacking(BaseModel):
    work_order_id: str
    mpl: str  # Selected in Step 1
    station: str  # Determined from Step 2 barcode scan
    operator_id: Optional[str] = None  # Optional - will use current_user if not provided

class DirectStartPacking(BaseModel):
    mpl: str  # Selected in Step 1
    station: str  # Determined from Step 2 barcode scan
    operator_id: Optional[str] = None  # Optional - will use current_user if not provided

class StepExecution(BaseModel):
    work_order_id: str
    step_number: int
    data: Dict[str, Any]  # Flexible data for scans, weights, confirmations
    # For multi-scan steps, data["scans"] will be a list of scan objects
    # Example: data["scans"] = [{"type": "OD", "barcode": "..."}, {"type": "ID", "barcode": "..."}]
    supervisor_override: Optional[Dict[str, Any]] = None  # {"pin": str, "reason": str, "photo_id": str}


# ===== SHIFT MANAGEMENT MODELS =====

class Shift(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str  # e.g., "Shift-A", "Morning Shift", etc.
    start_time: str  # Format: "HH:MM" (24-hour format)
    end_time: str  # Format: "HH:MM" (24-hour format)
    is_active: bool = True
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class ShiftCreate(BaseModel):
    name: str
    start_time: str  # Format: "HH:MM"
    end_time: str  # Format: "HH:MM"

class ShiftUpdate(BaseModel):
    name: Optional[str] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    is_active: Optional[bool] = None

class ShiftSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = "shift_settings"  # Singleton document
    allow_overlap: bool = False  # Admin toggle for overlapping shifts
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class SupervisorOverride(BaseModel):
    pin: str
    reason: str
    work_order_id: str
    step_number: int
    override_type: str  # "WEIGHT_TOLERANCE", "VALIDATION", "STATION_UNLOCK"

class StationUnlockRequest(BaseModel):
    mpl: str
    station: str
    supervisor_pin: str
    reason: str

class Station(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    mpl: str  # MPL1, MPL2, MPL3
    station_number: int  # 1-20
    station_code: str  # MPS1-MPS20
    state: StationState = StationState.IDLE
    current_work_order_id: Optional[str] = None
    current_coil_id: Optional[str] = None
    operator_id: Optional[str] = None
    locked_reason: Optional[str] = None
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class ScanRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    work_order_id: str
    step_number: int
    scan_type: str  # "COIL", "STATION", "METAL_JACKET", "FG_STICKER"
    barcode: str
    operator_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class PhotoRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    work_order_id: str
    step_number: int
    filename: str
    file_path: str
    file_hash: str
    operator_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    is_superseded: bool = False  # Track if photo was superseded when step re-executed
    superseded_at: Optional[datetime] = None

class WeightRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    work_order_id: str
    weight_type: str  # "NET", "GROSS", "TARE"
    weight_value: float  # tons
    operator_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class AuditLog(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    action: str
    entity_type: str
    entity_id: str
    old_value: Optional[str] = None  # JSON string in SQL
    new_value: Optional[str] = None  # JSON string in SQL
    ip_address: Optional[str] = None
    user_agent: Optional[str] = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class DashboardStats(BaseModel):
    total_coils: int
    completed_today: int
    in_progress: int
    avg_pack_time_minutes: float
    utilization_percentage: float
    mpl_stats: Dict[str, Any]

class PackingStyleConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    code: str  # DOM1, DOM2, EXP1, etc.
    name: str  # Human-readable name
    description: Optional[str] = None
    materials: List[Dict[str, Any]] = []  # [{item, uom, quantity, alternates}]
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class PackingStyleCreate(BaseModel):
    code: str
    name: str
    description: Optional[str] = None
    materials: List[Dict[str, Any]] = []

# Helper Functions
def create_jwt_token(user: User) -> str:
    payload = {
        "sub": user.id,
        "username": user.username,
        "role": user.role,
        "exp": datetime.now(timezone.utc) + timedelta(hours=JWT_EXPIRATION_HOURS)
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)) -> Dict[str, Any]:
    try:
        token = credentials.credentials
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

def require_role(required_roles: List[UserRole]):
    async def role_checker(current_user: Dict[str, Any] = Depends(get_current_user)):
        if current_user.get("role") not in required_roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
        return current_user
    return role_checker

async def log_audit(user_id: str, action: str, entity_type: str, entity_id: str, old_value: Optional[Dict] = None, new_value: Optional[Dict] = None, reason: Optional[str] = None):
    import json as json_lib
    audit = AuditLog(
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        old_value=json_lib.dumps(old_value) if old_value else None,
        new_value=json_lib.dumps(new_value) if new_value else None,
        ip_address=None,  # Can be added from request if needed
        user_agent=None   # Can be added from request if needed
    )
    doc = audit.model_dump()
    doc['timestamp'] = doc['timestamp'].isoformat()
    await db.audit_logs.insert_one(doc)

# Root Route
@api_router.get("/")
async def root():
    return {"message": "MPL System API", "version": "1.0", "status": "running"}

# Auth Routes
@api_router.post("/auth/register", response_model=User)
async def register(user_data: UserCreate):
    # Check if user exists
    existing = await db.users.find_one({"username": user_data.username})
    if existing:
        raise HTTPException(status_code=400, detail="Username already exists")
    
    # Hash password
    hashed_password = bcrypt.hashpw(user_data.password.encode('utf-8'), bcrypt.gensalt())
    
    user = User(
        username=user_data.username,
        role=user_data.role,
        full_name=user_data.full_name
    )
    
    doc = user.model_dump()
    doc['created_at'] = doc['created_at'].isoformat()
    doc['password_hash'] = hashed_password.decode('utf-8')
    
    await db.users.insert_one(doc)
    return user

@api_router.post("/auth/login", response_model=TokenResponse)
async def login(credentials: UserLogin):
    user_doc = await db.users.find_one({"username": credentials.username})
    if not user_doc:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    if not bcrypt.checkpw(credentials.password.encode('utf-8'), user_doc['password_hash'].encode('utf-8')):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    # Update last login
    await db.users.update_one(
        {"username": credentials.username},
        {"$set": {"last_login": datetime.now(timezone.utc).isoformat()}}
    )
    
    user = User(
        id=user_doc['id'],
        username=user_doc['username'],
        role=user_doc['role'],
        full_name=user_doc['full_name'],
        status=user_doc.get('status', 'ACTIVE')
    )
    
    token = create_jwt_token(user)
    return TokenResponse(access_token=token, user=user)

@api_router.get("/auth/me", response_model=User)
async def get_me(current_user: Dict[str, Any] = Depends(get_current_user)):
    user_doc = await db.users.find_one({"id": current_user["sub"]}, {"_id": 0})
    if not user_doc:
        raise HTTPException(status_code=404, detail="User not found")
    return User(**user_doc)

@api_router.post("/auth/verify-password")
async def verify_password(password_data: Dict[str, str], current_user: Dict = Depends(get_current_user)):
    """Verify user's password for sensitive operations"""
    password = password_data.get("password")
    
    if not password:
        raise HTTPException(status_code=400, detail="Password required")
    
    # Get current user's password hash
    user_doc = await db.users.find_one({"id": current_user["sub"]})
    if not user_doc:
        raise HTTPException(status_code=404, detail="User not found")
    
    # Verify password
    if not bcrypt.checkpw(password.encode('utf-8'), user_doc['password_hash'].encode('utf-8')):
        # Log failed verification attempt
        await log_audit(current_user["sub"], "PASSWORD_VERIFICATION_FAILED", "USER", current_user["sub"], 
                       old_value=None, new_value={"reason": "incorrect_password"})
        raise HTTPException(status_code=401, detail="Invalid password")
    
    # Log successful verification
    await log_audit(current_user["sub"], "PASSWORD_VERIFICATION_SUCCESS", "USER", current_user["sub"], 
                   old_value=None, new_value={"verified_at": datetime.now(timezone.utc).isoformat()})
    
    return {"message": "Password verified", "verified": True}


# ===== USER ADMINISTRATION ENDPOINTS (ISO 27001:2022 & ISO 9001:2015 Compliant) =====

@api_router.get("/users", response_model=List[User])
async def get_all_users(current_user: Dict = Depends(require_role([UserRole.ADMIN]))):
    """Get all users (Admin only) - ISO 9001:2015 - 7.1.2 (People)"""
    users = await db.users.find({}, {"_id": 0, "password_hash": 0}).to_list(None)
    return users

@api_router.post("/users", response_model=User)
async def create_user(user_data: UserCreate, current_user: Dict = Depends(require_role([UserRole.ADMIN]))):
    """
    Create new user (Admin only)
    ISO 27001:2022 - A.5.17 (Authentication information)
    ISO 9001:2015 - 7.1.2 (People)
    """
    # Check if username already exists
    existing = await db.users.find_one({"username": user_data.username})
    if existing:
        raise HTTPException(status_code=400, detail="Username already exists")
    
    # Validate password complexity
    password_validation = validate_password_complexity(user_data.password)
    if not password_validation["valid"]:
        raise HTTPException(
            status_code=400, 
            detail=f"Password does not meet complexity requirements: {', '.join(password_validation['errors'])}"
        )
    
    # Hash password
    password_hash = bcrypt.hashpw(user_data.password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    
    # Create user
    user = User(
        username=user_data.username,
        role=user_data.role,
        full_name=user_data.full_name,
        status="ACTIVE"
    )
    
    user_doc = user.model_dump()
    user_doc['password_hash'] = password_hash
    user_doc['created_at'] = user_doc['created_at'].isoformat()
    user_doc['last_login'] = None
    
    await db.users.insert_one(user_doc)
    
    # Save password to history
    await save_password_to_history(user.id, password_hash)
    
    # Audit log (ISO 27001:2022 - A.8.15)
    await log_audit(
        current_user["sub"],
        "CREATE_USER",
        "USER",
        user.id,
        new_value={"username": user.username, "role": user.role, "full_name": user.full_name}
    )
    
    return user

@api_router.put("/users/{user_id}", response_model=User)
async def update_user(user_id: str, user_data: UserUpdate, current_user: Dict = Depends(require_role([UserRole.ADMIN]))):
    """
    Update user details (Admin only)
    ISO 27001:2022 - A.5.18 (Access rights)
    ISO 9001:2015 - 7.1.2 (People)
    """
    # Check if user exists
    existing_user = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not existing_user:
        raise HTTPException(status_code=404, detail="User not found")
    
    # Build update dict (only include provided fields)
    update_data = {}
    old_values = {}
    
    if user_data.username is not None:
        # Check if new username already exists
        username_check = await db.users.find_one({"username": user_data.username, "id": {"$ne": user_id}})
        if username_check:
            raise HTTPException(status_code=400, detail="Username already exists")
        update_data["username"] = user_data.username
        old_values["username"] = existing_user.get("username")
    
    if user_data.full_name is not None:
        update_data["full_name"] = user_data.full_name
        old_values["full_name"] = existing_user.get("full_name")
    
    if user_data.role is not None:
        update_data["role"] = user_data.role
        old_values["role"] = existing_user.get("role")
    
    if user_data.status is not None:
        update_data["status"] = user_data.status
        old_values["status"] = existing_user.get("status")
    
    if not update_data:
        raise HTTPException(status_code=400, detail="No fields to update")
    
    # Update user
    await db.users.update_one({"id": user_id}, {"$set": update_data})
    
    # Audit log (ISO 27001:2022 - A.8.15)
    await log_audit(
        current_user["sub"],
        "UPDATE_USER",
        "USER",
        user_id,
        old_value=old_values,
        new_value=update_data
    )
    
    # Return updated user
    updated_user = await db.users.find_one({"id": user_id}, {"_id": 0, "password_hash": 0})
    return User(**updated_user)

@api_router.delete("/users/{user_id}")
async def delete_user(user_id: str, current_user: Dict = Depends(require_role([UserRole.ADMIN]))):
    """
    Delete user (Admin only)
    ISO 27001:2022 - A.5.18 (Access rights)
    ISO 9001:2015 - 7.1.2 (People)
    """
    # Check if user exists
    existing_user = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not existing_user:
        raise HTTPException(status_code=404, detail="User not found")
    
    # Prevent self-deletion
    if user_id == current_user["sub"]:
        raise HTTPException(status_code=400, detail="Cannot delete your own account")
    
    # Delete user
    await db.users.delete_one({"id": user_id})
    
    # Audit log (ISO 27001:2022 - A.8.15)
    await log_audit(
        current_user["sub"],
        "DELETE_USER",
        "USER",
        user_id,
        old_value={"username": existing_user.get("username"), "role": existing_user.get("role")}
    )
    
    return {"message": f"User {existing_user.get('username')} deleted successfully"}

@api_router.post("/users/{user_id}/change-password")
async def admin_change_user_password(user_id: str, password_data: ChangePassword, current_user: Dict = Depends(require_role([UserRole.ADMIN]))):
    """
    Admin changes user password
    ISO 27001:2022 - A.5.17, A.5.18 (Authentication information, Password management)
    """
    # Check if user exists
    existing_user = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not existing_user:
        raise HTTPException(status_code=404, detail="User not found")
    
    # Validate password complexity
    password_validation = validate_password_complexity(password_data.new_password)
    if not password_validation["valid"]:
        raise HTTPException(
            status_code=400,
            detail=f"Password does not meet complexity requirements: {', '.join(password_validation['errors'])}"
        )
    
    # Check password history (prevent reuse of last 3 passwords)
    password_allowed = await check_password_history(user_id, password_data.new_password)
    if not password_allowed:
        raise HTTPException(
            status_code=400,
            detail="Password was used recently. Please choose a different password (cannot reuse last 3 passwords)"
        )
    
    # Hash new password
    new_password_hash = bcrypt.hashpw(password_data.new_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    
    # Update password
    await db.users.update_one(
        {"id": user_id},
        {"$set": {"password_hash": new_password_hash}}
    )
    
    # Save to password history
    await save_password_to_history(user_id, new_password_hash)
    
    # Audit log (ISO 27001:2022 - A.8.15)
    await log_audit(
        current_user["sub"],
        "ADMIN_CHANGE_PASSWORD",
        "USER",
        user_id,
        new_value={"changed_by_admin": current_user["sub"], "username": existing_user.get("username")}
    )
    
    return {"message": f"Password changed successfully for user {existing_user.get('username')}"}

@api_router.post("/users/change-own-password")
async def change_own_password(password_data: ChangeOwnPassword, current_user: Dict = Depends(get_current_user)):
    """
    User changes their own password
    ISO 27001:2022 - A.5.17, A.5.18 (Authentication information, Password management)
    """
    user_id = current_user["sub"]
    
    # Get current user
    existing_user = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not existing_user:
        raise HTTPException(status_code=404, detail="User not found")
    
    # Verify current password
    if not bcrypt.checkpw(password_data.current_password.encode('utf-8'), existing_user['password_hash'].encode('utf-8')):
        raise HTTPException(status_code=401, detail="Current password is incorrect")
    
    # Validate new password complexity
    password_validation = validate_password_complexity(password_data.new_password)
    if not password_validation["valid"]:
        raise HTTPException(
            status_code=400,
            detail=f"Password does not meet complexity requirements: {', '.join(password_validation['errors'])}"
        )
    
    # Check password history (prevent reuse of last 3 passwords)
    password_allowed = await check_password_history(user_id, password_data.new_password)
    if not password_allowed:
        raise HTTPException(
            status_code=400,
            detail="Password was used recently. Please choose a different password (cannot reuse last 3 passwords)"
        )
    
    # Hash new password
    new_password_hash = bcrypt.hashpw(password_data.new_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    
    # Update password
    await db.users.update_one(
        {"id": user_id},
        {"$set": {"password_hash": new_password_hash}}
    )
    
    # Save to password history
    await save_password_to_history(user_id, new_password_hash)
    
    # Audit log (ISO 27001:2022 - A.8.15)
    await log_audit(
        user_id,
        "CHANGE_OWN_PASSWORD",
        "USER",
        user_id,
        new_value={"username": existing_user.get("username")}
    )
    
    return {"message": "Password changed successfully"}



# ===== SHIFT MANAGEMENT ENDPOINTS =====

@api_router.get("/shifts/settings")
async def get_shift_settings(current_user: Dict = Depends(get_current_user)):
    """Get shift settings (allow_overlap toggle)"""
    settings = await db.shift_settings.find_one({"id": "shift_settings"}, {"_id": 0})
    if not settings:
        # Create default settings
        default_settings = {
            "id": "shift_settings",
            "allow_overlap": False,
            "updated_at": datetime.now(timezone.utc).isoformat()
        }
        await db.shift_settings.insert_one(default_settings)
        return default_settings
    return settings

@api_router.put("/shifts/settings")
async def update_shift_settings(allow_overlap: bool, current_user: Dict = Depends(require_role([UserRole.ADMIN]))):
    """Update shift settings (Admin only)"""
    # Check if settings exist
    existing = await db.shift_settings.find_one({"id": "shift_settings"})
    
    if existing:
        # Update existing
        await db.shift_settings.update_one(
            {"id": "shift_settings"},
            {"$set": {"allow_overlap": allow_overlap, "updated_at": datetime.now(timezone.utc).isoformat()}}
        )
    else:
        # Insert new
        await db.shift_settings.insert_one({
            "id": "shift_settings",
            "allow_overlap": allow_overlap,
            "updated_at": datetime.now(timezone.utc).isoformat()
        })
    
    # Audit log
    await log_audit(
        current_user["sub"],
        "UPDATE_SHIFT_SETTINGS",
        "SHIFT_SETTINGS",
        "shift_settings",
        new_value={"allow_overlap": allow_overlap}
    )
    
    return {"message": "Shift settings updated successfully", "allow_overlap": allow_overlap}

@api_router.get("/shifts", response_model=List[Shift])
async def get_all_shifts(current_user: Dict = Depends(get_current_user)):
    """Get all shifts"""
    shifts = await db.shifts.find({}, {"_id": 0}).sort("start_time", 1).to_list(None)
    return shifts

@api_router.post("/shifts", response_model=Shift)
async def create_shift(shift_data: ShiftCreate, current_user: Dict = Depends(require_role([UserRole.ADMIN]))):
    """Create new shift (Admin only)"""
    
    # Validate time format
    try:
        time_to_minutes(shift_data.start_time)
        time_to_minutes(shift_data.end_time)
    except:
        raise HTTPException(status_code=400, detail="Invalid time format. Use HH:MM (24-hour format)")
    
    # Check for duplicate name
    existing = await db.shifts.find_one({"name": shift_data.name})
    if existing:
        raise HTTPException(status_code=400, detail=f"Shift with name '{shift_data.name}' already exists")
    
    # Check for overlap (if not allowed)
    settings = await db.shift_settings.find_one({"id": "shift_settings"})
    allow_overlap = settings.get("allow_overlap", False) if settings else False
    
    if not allow_overlap:
        existing_shifts = await db.shifts.find({}, {"_id": 0}).to_list(None)
        if check_shift_overlap(shift_data.start_time, shift_data.end_time, existing_shifts):
            raise HTTPException(
                status_code=400,
                detail="Shift times overlap with existing shifts. Enable 'Allow Overlap' in settings if needed."
            )
    
    # Create shift
    shift = Shift(
        name=shift_data.name,
        start_time=shift_data.start_time,
        end_time=shift_data.end_time
    )
    
    shift_doc = shift.model_dump()
    shift_doc['created_at'] = shift_doc['created_at'].isoformat()
    shift_doc['updated_at'] = shift_doc['updated_at'].isoformat()
    
    await db.shifts.insert_one(shift_doc)
    
    # Audit log
    await log_audit(
        current_user["sub"],
        "CREATE_SHIFT",
        "SHIFT",
        shift.id,
        new_value={"name": shift.name, "start_time": shift.start_time, "end_time": shift.end_time}
    )
    
    return shift

@api_router.put("/shifts/{shift_id}", response_model=Shift)
async def update_shift(shift_id: str, shift_data: ShiftUpdate, current_user: Dict = Depends(require_role([UserRole.ADMIN]))):
    """Update shift (Admin only)"""
    
    # Check if shift exists
    existing_shift = await db.shifts.find_one({"id": shift_id}, {"_id": 0})
    if not existing_shift:
        raise HTTPException(status_code=404, detail="Shift not found")
    
    # Build update dict
    update_data = {}
    old_values = {}
    
    if shift_data.name is not None:
        # Check for duplicate name
        name_check = await db.shifts.find_one({"name": shift_data.name, "id": {"$ne": shift_id}})
        if name_check:
            raise HTTPException(status_code=400, detail=f"Shift with name '{shift_data.name}' already exists")
        update_data["name"] = shift_data.name
        old_values["name"] = existing_shift.get("name")
    
    # Validate and check overlap for time changes
    if shift_data.start_time is not None or shift_data.end_time is not None:
        new_start = shift_data.start_time if shift_data.start_time else existing_shift["start_time"]
        new_end = shift_data.end_time if shift_data.end_time else existing_shift["end_time"]
        
        # Validate time format
        try:
            time_to_minutes(new_start)
            time_to_minutes(new_end)
        except:
            raise HTTPException(status_code=400, detail="Invalid time format. Use HH:MM (24-hour format)")
        
        # Check for overlap (if not allowed)
        settings = await db.shift_settings.find_one({"id": "shift_settings"})
        allow_overlap = settings.get("allow_overlap", False) if settings else False
        
        if not allow_overlap:
            existing_shifts = await db.shifts.find({}, {"_id": 0}).to_list(None)
            if check_shift_overlap(new_start, new_end, existing_shifts, exclude_shift_id=shift_id):
                raise HTTPException(
                    status_code=400,
                    detail="Shift times overlap with existing shifts. Enable 'Allow Overlap' in settings if needed."
                )
        
        if shift_data.start_time:
            update_data["start_time"] = shift_data.start_time
            old_values["start_time"] = existing_shift.get("start_time")
        if shift_data.end_time:
            update_data["end_time"] = shift_data.end_time
            old_values["end_time"] = existing_shift.get("end_time")
    
    if shift_data.is_active is not None:
        update_data["is_active"] = shift_data.is_active
        old_values["is_active"] = existing_shift.get("is_active")
    
    if not update_data:
        raise HTTPException(status_code=400, detail="No fields to update")
    
    update_data["updated_at"] = datetime.now(timezone.utc).isoformat()
    
    # Update shift
    await db.shifts.update_one({"id": shift_id}, {"$set": update_data})
    
    # Audit log
    await log_audit(
        current_user["sub"],
        "UPDATE_SHIFT",
        "SHIFT",
        shift_id,
        old_value=old_values,
        new_value=update_data
    )
    
    # Return updated shift
    updated_shift = await db.shifts.find_one({"id": shift_id}, {"_id": 0})
    return Shift(**updated_shift)

@api_router.delete("/shifts/{shift_id}")
async def delete_shift(shift_id: str, current_user: Dict = Depends(require_role([UserRole.ADMIN]))):
    """Delete shift (Admin only)"""
    
    # Check if shift exists
    existing_shift = await db.shifts.find_one({"id": shift_id}, {"_id": 0})
    if not existing_shift:
        raise HTTPException(status_code=404, detail="Shift not found")
    
    # Delete shift
    await db.shifts.delete_one({"id": shift_id})
    
    # Audit log
    await log_audit(
        current_user["sub"],
        "DELETE_SHIFT",
        "SHIFT",
        shift_id,
        old_value={"name": existing_shift.get("name"), "start_time": existing_shift.get("start_time"), "end_time": existing_shift.get("end_time")}
    )
    
    return {"message": f"Shift '{existing_shift.get('name')}' deleted successfully"}

@api_router.get("/shifts/current")
async def get_current_shift(current_user: Dict = Depends(get_current_user)):
    """Get current shift based on current time"""
    current_shift = await get_shift_for_timestamp(datetime.now(timezone.utc))
    if current_shift:
        return current_shift
    return {"message": "No shift configured for current time"}


# Coil Routes (Mock MES Integration)
@api_router.post("/coils", response_model=Coil)
async def create_coil(coil_data: CoilCreate, current_user: Dict = Depends(get_current_user)):
    coil = Coil(**coil_data.model_dump())
    doc = coil.model_dump()
    doc['created_at'] = doc['created_at'].isoformat()
    doc['updated_at'] = doc['updated_at'].isoformat()
    await db.coils.insert_one(doc)
    
    await log_audit(current_user["sub"], "CREATE", "COIL", coil.id, new_value=doc)
    return coil

@api_router.get("/coils", response_model=List[Coil])
async def get_coils(current_user: Dict = Depends(get_current_user)):
    coils = await db.coils.find({}, {"_id": 0}).to_list(1000)
    return coils

@api_router.post("/coils/create-manual")
async def create_manual_coil(coil_data: CoilCreate, current_user: Dict = Depends(require_role([UserRole.ADMIN, UserRole.PLANNER]))):
    """Create a single coil manually"""
    # Check if coil already exists
    existing = await db.coils.find_one({"coil_id": coil_data.coil_id})
    if existing:
        raise HTTPException(status_code=400, detail=f"Coil {coil_data.coil_id} already exists")
    
    coil = Coil(**coil_data.model_dump())
    doc = coil.model_dump()
    doc['created_at'] = doc['created_at'].isoformat()
    doc['updated_at'] = doc['updated_at'].isoformat()
    await db.coils.insert_one(doc)
    
    await log_audit(current_user["sub"], "CREATE_MANUAL_COIL", "COIL", coil_data.coil_id)
    
    return {"message": f"Coil {coil_data.coil_id} created successfully", "coil_id": coil_data.coil_id}

@api_router.post("/coils/import-mes")
async def import_mes_coils(current_user: Dict = Depends(require_role([UserRole.ADMIN, UserRole.PLANNER]))):
    # Mock MES import - generate sample coils with customer names
    customers = ["ACME Corp", "TechSteel Ltd", "Global Industries", "MetalWorks Inc", "Steel Solutions"]
    sample_coils = [
        CoilCreate(
            coil_id=f"24AC{40000 + i}", 
            thickness=3.6, 
            width=1250, 
            diameter=1500, 
            net_weight=23.6, 
            packing_style=PackingStyle.DOM1,
            customer=customers[(i-1) % len(customers)],  # Rotate through customers
            order_number=f"ORD-2024-{1000 + i}"
        )
        for i in range(1, 11)
    ]
    
    imported_count = 0
    for coil_data in sample_coils:
        existing = await db.coils.find_one({"coil_id": coil_data.coil_id})
        if not existing:
            coil = Coil(**coil_data.model_dump())
            doc = coil.model_dump()
            doc['created_at'] = doc['created_at'].isoformat()
            doc['updated_at'] = doc['updated_at'].isoformat()
            await db.coils.insert_one(doc)
            imported_count += 1
    
    return {"message": f"Imported {imported_count} coils from MES", "count": imported_count}

# Work Order Routes
@api_router.get("/work-orders")
async def get_work_orders(current_user: Dict = Depends(get_current_user)):
    """Get all work orders (assigned coils) and available coils (unassigned) - OPTIMIZED"""
    
    # OPTIMIZATION: Fetch all data in 2 queries instead of N+1
    # Query 1: Get all work orders
    work_orders = await db.work_orders.find({}, {"_id": 0}).to_list(1000)
    
    # Query 2: Get all coils in one query
    all_coils = await db.coils.find({}, {"_id": 0}).to_list(1000)
    
    # Create coil lookup map for O(1) access
    coil_map = {coil["coil_id"]: coil for coil in all_coils}
    
    # Enrich work orders with coil data from map (no additional queries!)
    assigned_coil_ids = set()
    for wo in work_orders:
        coil_id = wo.get("coil_id")
        if coil_id and coil_id in coil_map:
            wo["coil"] = coil_map[coil_id]
        assigned_coil_ids.add(coil_id)
    
    # Create "unassigned" work order entries for display
    unassigned_work_orders = []
    for coil in all_coils:
        if coil["coil_id"] not in assigned_coil_ids:
            # Create a pseudo work order for unassigned coils
            unassigned_wo = {
                "id": f"unassigned-{coil['coil_id']}",
                "coil_id": coil["coil_id"],
                "coil": coil,
                "assigned_mpl": None,
                "assigned_station": None,
                "packing_status": "UNASSIGNED",
                "operator_id": None,
                "started_at": None,
                "paused_at": None,
                "completed_at": None,
                "aborted_at": None,
                "abort_reason": None,
                "current_step": 0,
                "updated_at": coil.get("created_at"),
                "created_at": coil.get("created_at")
            }
            unassigned_work_orders.append(unassigned_wo)
    
    # Combine: unassigned first, then assigned work orders
    all_work_orders = unassigned_work_orders + work_orders
    
    return all_work_orders

@api_router.post("/work-orders/assign")
async def assign_work_orders(assignment: AssignWorkOrder, current_user: Dict = Depends(require_role([UserRole.ADMIN, UserRole.PLANNER, UserRole.SUPERVISOR]))):
    """Assign coils to MPL for reference - operator will select actual MPL in packing workflow Step 1"""
    # Validate MPL
    if assignment.mpl not in ["MPL1", "MPL2", "MPL3"]:
        raise HTTPException(status_code=400, detail="Invalid MPL")
    
    assigned_count = 0
    for coil_id in assignment.coil_ids:
        # Check if coil exists
        coil = await db.coils.find_one({"coil_id": coil_id})
        if not coil:
            continue
        
        # Check if already assigned (prevent duplicate assignment)
        existing_wo = await db.work_orders.find_one({
            "coil_id": coil_id,
            "packing_status": {"$in": ["NOT_STARTED", "IN_PROGRESS", "PAUSED"]}
        })
        if existing_wo:
            raise HTTPException(status_code=400, detail=f"Coil {coil_id} is already assigned for packing")
        
        # Create work order with suggested MPL (can be changed in workflow)
        wo = WorkOrder(
            coil_id=coil_id,
            assigned_mpl=assignment.mpl,  # Suggested MPL, operator can choose different one in Step 1
            assigned_by=current_user["sub"],
            assigned_at=datetime.now(timezone.utc)
        )
        doc = wo.model_dump(exclude={'coil'})  # Exclude embedded coil data for SQL
        doc['assigned_at'] = doc['assigned_at'].isoformat()
        doc['created_at'] = doc['created_at'].isoformat()
        doc['updated_at'] = doc['updated_at'].isoformat()
        await db.work_orders.insert_one(doc)
        
        await log_audit(current_user["sub"], "ASSIGN", "WORK_ORDER", wo.id, new_value={"coil_id": coil_id, "suggested_mpl": assignment.mpl})
        assigned_count += 1
    
    await manager.broadcast({"type": "work_orders_updated"})
    return {"message": f"Assigned {assigned_count} coils to {assignment.mpl}", "count": assigned_count}

@api_router.post("/work-orders/unassign/{work_order_id}")
async def unassign_work_order(work_order_id: str, current_user: Dict = Depends(require_role([UserRole.ADMIN, UserRole.PLANNER, UserRole.SUPERVISOR]))):
    wo = await db.work_orders.find_one({"id": work_order_id})
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")
    
    if wo["packing_status"] == "IN_PROGRESS":
        raise HTTPException(status_code=400, detail="Cannot unassign work order in progress")
    
    await db.work_orders.delete_one({"id": work_order_id})
    await log_audit(current_user["sub"], "UNASSIGN", "WORK_ORDER", work_order_id, old_value=wo)
    
    await manager.broadcast({"type": "work_orders_updated"})
    return {"message": "Work order unassigned"}

@api_router.put("/work-orders/{work_order_id}/net-weight")
async def update_net_weight(work_order_id: str, weight_data: Dict[str, float], current_user: Dict = Depends(get_current_user)):
    """Update net weight for a work order before packing starts"""
    
    # Check if this is an unassigned coil (pseudo work order)
    if work_order_id.startswith("unassigned-"):
        # Extract coil_id from pseudo work order id
        coil_id = work_order_id.replace("unassigned-", "")
        
        net_weight = weight_data.get("net_weight")
        if not net_weight or net_weight <= 0:
            raise HTTPException(status_code=400, detail="Invalid weight value")
        
        # Get old weight for audit
        coil = await db.coils.find_one({"coil_id": coil_id})
        if not coil:
            raise HTTPException(status_code=404, detail="Coil not found")
        
        # Convert Decimal to float for JSON serialization
        old_weight = float(coil.get("net_weight")) if coil.get("net_weight") else None
        
        # Update coil net weight
        await db.coils.update_one(
            {"coil_id": coil_id},
            {"$set": {"net_weight": net_weight, "updated_at": datetime.now(timezone.utc).isoformat()}}
        )
        
        await log_audit(current_user["sub"], "UPDATE_NET_WEIGHT", "COIL", coil_id, 
                       old_value={"net_weight": old_weight},
                       new_value={"net_weight": net_weight})
        
        return {"message": "Net weight updated", "net_weight": net_weight}
    
    # Handle regular work orders
    wo = await db.work_orders.find_one({"id": work_order_id})
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")
    
    # Allow updates for UNASSIGNED, NOT_STARTED, and PAUSED statuses
    if wo["packing_status"] not in ["NOT_STARTED", "UNASSIGNED", "PAUSED"]:
        raise HTTPException(status_code=400, detail=f"Cannot update weight for status: {wo['packing_status']}. Only allowed for UNASSIGNED, NOT_STARTED, or PAUSED coils.")
    
    net_weight = weight_data.get("net_weight")
    if not net_weight or net_weight <= 0:
        raise HTTPException(status_code=400, detail="Invalid weight value")
    
    # Convert Decimal to float for JSON serialization (MS SQL returns Decimal)
    old_weight = float(wo.get("coil", {}).get("net_weight")) if wo.get("coil", {}).get("net_weight") else None
    
    # Update coil net weight
    await db.coils.update_one(
        {"coil_id": wo["coil_id"]},
        {"$set": {"net_weight": net_weight, "updated_at": datetime.now(timezone.utc).isoformat()}}
    )
    
    await log_audit(current_user["sub"], "UPDATE_NET_WEIGHT", "COIL", wo["coil_id"], 
                   old_value={"net_weight": old_weight},
                   new_value={"net_weight": net_weight})
    
    return {"message": "Net weight updated", "net_weight": net_weight}

@api_router.put("/coils/{coil_id}/customer")
async def update_coil_customer(coil_id: str, customer_data: Dict[str, str], current_user: Dict = Depends(get_current_user)):
    """Update customer and order number for a coil"""
    
    # Check if coil exists
    coil = await db.coils.find_one({"coil_id": coil_id})
    if not coil:
        raise HTTPException(status_code=404, detail="Coil not found")
    
    customer = customer_data.get("customer", "").strip()
    order_number = customer_data.get("order_number", "").strip()
    
    # Convert empty strings to None for NULL in database
    update_data = {
        "customer": customer if customer else None,
        "order_number": order_number if order_number else None,
        "updated_at": datetime.now(timezone.utc).isoformat()
    }
    
    # Get old values for audit log
    old_customer = coil.get("customer")
    old_order = coil.get("order_number")
    
    # Update coil
    await db.coils.update_one(
        {"coil_id": coil_id},
        {"$set": update_data}
    )
    
    await log_audit(current_user["sub"], "UPDATE_CUSTOMER", "COIL", coil_id, 
                   old_value={"customer": old_customer, "order_number": old_order},
                   new_value={"customer": customer if customer else None, "order_number": order_number if order_number else None})
    
    return {"message": "Customer & Order details updated", "customer": customer, "order_number": order_number}

@api_router.put("/coils/{coil_id}")
async def update_coil(coil_id: str, coil_data: Dict[str, Any], current_user: Dict = Depends(get_current_user)):
    """Update all coil fields"""
    
    # Check if coil exists
    coil = await db.coils.find_one({"coil_id": coil_id})
    if not coil:
        raise HTTPException(status_code=404, detail="Coil not found")
    
    # Extract and validate fields
    thickness = coil_data.get("thickness")
    width = coil_data.get("width")
    diameter = coil_data.get("diameter")
    net_weight = coil_data.get("net_weight")
    packing_style = coil_data.get("packing_style", "").strip()
    customer = coil_data.get("customer", "").strip()
    order_number = coil_data.get("order_number", "").strip()
    
    # Validate required fields
    if not all([thickness, width, diameter, net_weight]):
        raise HTTPException(status_code=400, detail="Thickness, width, diameter, and net weight are required")
    
    # Prepare update data
    update_data = {
        "thickness": float(thickness),
        "width": float(width),
        "diameter": float(diameter),
        "net_weight": float(net_weight),
        "packing_style": packing_style if packing_style else None,
        "customer": customer if customer else None,
        "order_number": order_number if order_number else None,
        "updated_at": datetime.now(timezone.utc).isoformat()
    }
    
    # Get old values for audit log
    old_values = {
        "thickness": float(coil.get("thickness")) if coil.get("thickness") else None,
        "width": float(coil.get("width")) if coil.get("width") else None,
        "diameter": float(coil.get("diameter")) if coil.get("diameter") else None,
        "net_weight": float(coil.get("net_weight")) if coil.get("net_weight") else None,
        "packing_style": coil.get("packing_style"),
        "customer": coil.get("customer"),
        "order_number": coil.get("order_number")
    }
    
    # Update coil
    await db.coils.update_one(
        {"coil_id": coil_id},
        {"$set": update_data}
    )
    
    # Log with password verification indicator
    await log_audit(current_user["sub"], "UPDATE_COIL", "COIL", coil_id, 
                   old_value=old_values,
                   new_value={**update_data, "password_verified": True, "updated_by": current_user["sub"]})
    
    return {"message": "Coil updated successfully", "coil": update_data}

# Station Routes
@api_router.get("/stations/{mpl}", response_model=List[Station])
async def get_stations(mpl: str, current_user: Dict = Depends(get_current_user)):
    if mpl not in ["MPL1", "MPL2", "MPL3"]:
        raise HTTPException(status_code=400, detail="Invalid MPL")
    
    # Initialize stations if not exist
    existing_count = await db.stations.count_documents({"mpl": mpl})
    if existing_count == 0:
        for i in range(1, 21):
            station = Station(
                mpl=mpl,
                station_number=i,
                station_code=f"MPS{i}"
            )
            doc = station.model_dump()
            doc['updated_at'] = doc['updated_at'].isoformat()
            await db.stations.insert_one(doc)
    
    stations = await db.stations.find({"mpl": mpl}, {"_id": 0}).sort("station_number", 1).to_list(20)
    return stations

@api_router.post("/stations/unlock")
async def unlock_station(unlock_req: StationUnlockRequest, current_user: Dict = Depends(get_current_user)):
    """Supervisor endpoint to unlock a locked/occupied station"""
    # Validate supervisor PIN
    if not validate_supervisor_pin(unlock_req.supervisor_pin):
        raise HTTPException(status_code=403, detail="Invalid supervisor PIN")
    
    # Find station
    station = await db.stations.find_one({
        "mpl": unlock_req.mpl,
        "station_code": unlock_req.station
    })
    
    if not station:
        raise HTTPException(status_code=404, detail=f"Station {unlock_req.station} not found in {unlock_req.mpl}")
    
    # Get current work order if any
    current_wo_id = station.get("current_work_order_id")
    
    # Unlock station
    await db.stations.update_one(
        {"mpl": unlock_req.mpl, "station_code": unlock_req.station},
        {"$set": {
            "state": "IDLE",
            "current_work_order_id": None,
            "current_coil_id": None,
            "operator_id": None,
            "locked_reason": None,
            "updated_at": datetime.now(timezone.utc).isoformat()
        }}
    )
    
    # If there was a work order, mark it as aborted
    if current_wo_id:
        await db.work_orders.update_one(
            {"id": current_wo_id},
            {"$set": {
                "packing_status": "ABORTED",
                "updated_at": datetime.now(timezone.utc).isoformat()
            }}
        )
    
    # Log supervisor override
    await log_audit(
        current_user["sub"],
        "SUPERVISOR_STATION_UNLOCK",
        "STATION",
        f"{unlock_req.mpl}-{unlock_req.station}",
        old_value={"work_order_id": current_wo_id} if current_wo_id else None,
        reason=unlock_req.reason
    )
    
    return {
        "message": f"Station {unlock_req.mpl}-{unlock_req.station} unlocked successfully",
        "aborted_work_order": current_wo_id
    }

# Packing Workflow Routes
@api_router.post("/packing/direct-start")
async def direct_start_packing(start_data: DirectStartPacking, current_user: Dict = Depends(get_current_user)):
    """Create a placeholder work order for direct start packing (coil determined at Step 8)"""
    # Validate MPL
    if start_data.mpl not in ["MPL1", "MPL2", "MPL3"]:
        raise HTTPException(status_code=400, detail="Invalid MPL selected")
    
    # Get station
    station = await db.stations.find_one({
        "mpl": start_data.mpl,
        "station_code": start_data.station
    })
    if not station:
        raise HTTPException(status_code=404, detail=f"Station {start_data.station} not found in {start_data.mpl}")
    
    if station["state"] not in ["IDLE", "COMPLETED"]:
        raise HTTPException(status_code=400, detail=f"Station {start_data.station} is {station['state'].lower()}, not available")
    
    # Create placeholder work order (coil will be determined at Step 8)
    work_order_id = str(uuid.uuid4())
    
    # Auto-detect current shift
    current_shift = await get_shift_for_timestamp(datetime.now(timezone.utc))
    
    work_order = {
        "id": work_order_id,
        "coil_id": "PENDING",  # Will be updated at Step 8
        "assigned_mpl": start_data.mpl,
        "assigned_station": start_data.station,
        "packing_status": "IN_PROGRESS",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "current_step": 3,  # Start from Step 3 (Steps 1 & 2 already done)
        "operator_id": current_user["sub"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat()
    }
    
    await db.work_orders.insert_one(work_order)
    
    # Create scan record for Step 2 (station barcode)
    station_barcode = f"{start_data.mpl} {start_data.station}"
    station_scan = ScanRecord(
        work_order_id=work_order_id,
        step_number=2,
        scan_type="STATION",
        barcode=station_barcode,
        operator_id=current_user["sub"]
    )
    scan_doc = station_scan.model_dump()
    scan_doc['timestamp'] = scan_doc['timestamp'].isoformat()
    await db.scans.insert_one(scan_doc)
    
    # Update station
    await db.stations.update_one(
        {"id": station["id"]},
        {"$set": {
            "state": "OCCUPIED",
            "current_work_order_id": work_order_id,
            "current_coil_id": "PENDING",
            "operator_id": current_user["sub"],
            "updated_at": datetime.now(timezone.utc).isoformat()
        }}
    )
    
    await log_audit(current_user["sub"], "DIRECT_START_PACKING", "WORK_ORDER", work_order_id, 
                   new_value={"mpl": start_data.mpl, "station": start_data.station})
    await manager.broadcast({"type": "packing_started", "work_order_id": work_order_id, "mpl": start_data.mpl})
    
    return {
        "message": "Direct packing started",
        "work_order_id": work_order_id,
        "current_step": 3,
        "mpl": start_data.mpl,
        "station": start_data.station
    }

@api_router.post("/packing/start")
async def start_packing(start_data: StartPacking, current_user: Dict = Depends(get_current_user)):
    """Start packing after Step 1 (MPL selected) and Step 2 (station scanned)"""
    # Get work order
    wo = await db.work_orders.find_one({"id": start_data.work_order_id})
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")
    
    if wo["packing_status"] not in ["NOT_STARTED", "PAUSED"]:
        raise HTTPException(status_code=400, detail="Work order cannot be started")
    
    # CRITICAL CHECK: Ensure coil is not already being packed at another station
    if wo.get("coil_id") and wo["coil_id"] != "PENDING":
        active_packing = await db.work_orders.find_one({
            "coil_id": wo["coil_id"],
            "packing_status": "IN_PROGRESS",
            "id": {"$ne": start_data.work_order_id}
        })
        
        if active_packing:
            raise HTTPException(
                status_code=409,
                detail=f"🚨 COIL ALREADY IN PROGRESS\n\n"
                       f"Coil {wo['coil_id']} is currently being packed at:\n"
                       f"Station: {active_packing.get('assigned_mpl')}-{active_packing.get('assigned_station')}\n"
                       f"Step: {active_packing.get('current_step')}/27\n\n"
                       f"Please complete or abort the existing packing session first."
            )
    
    # Validate MPL
    if start_data.mpl not in ["MPL1", "MPL2", "MPL3"]:
        raise HTTPException(status_code=400, detail="Invalid MPL selected")
    
    # Get station
    station = await db.stations.find_one({
        "mpl": start_data.mpl,
        "station_code": start_data.station
    })
    if not station:
        raise HTTPException(status_code=404, detail=f"Station {start_data.station} not found in {start_data.mpl}")
    
    # Allow OCCUPIED station if it's occupied by the SAME work order (resume case)
    if station["state"] == "OCCUPIED" and station.get("current_work_order_id") == start_data.work_order_id:
        # This is a resume case - station is occupied by the same work order
        pass  # Allow to continue
    elif station["state"] not in ["IDLE", "COMPLETED"]:
        raise HTTPException(status_code=400, detail=f"Station {start_data.station} is {station['state'].lower()}, not available")
    
    # Check if any other coil is on this station
    if station.get("current_work_order_id") and station["current_work_order_id"] != start_data.work_order_id:
        raise HTTPException(status_code=400, detail=f"Station {start_data.station} is occupied by another coil")
    
    # Auto-detect current shift (for logging purposes)
    current_shift = await get_shift_for_timestamp(datetime.now(timezone.utc))
    
    # Update work order with MPL, station, and shift
    update_data = {
        "assigned_mpl": start_data.mpl,  # Set from Step 1
        "assigned_station": start_data.station,  # Set from Step 2 scan
        "packing_status": "IN_PROGRESS",
        "operator_id": current_user["sub"],
        "started_at": datetime.now(timezone.utc).isoformat(),
        "current_step": 3,  # Start from Step 3 (Steps 1 & 2 already done)
        "updated_at": datetime.now(timezone.utc).isoformat()
    }
    
    await db.work_orders.update_one(
        {"id": start_data.work_order_id},
        {"$set": update_data}
    )
    
    # Create scan record for Step 2 (station barcode)
    station_barcode = f"{start_data.mpl} {start_data.station}"
    station_scan = ScanRecord(
        work_order_id=start_data.work_order_id,
        step_number=2,
        scan_type="STATION",
        barcode=station_barcode,
        operator_id=current_user["sub"]
    )
    scan_doc = station_scan.model_dump()
    scan_doc['timestamp'] = scan_doc['timestamp'].isoformat()
    await db.scans.insert_one(scan_doc)
    
    # Update station
    await db.stations.update_one(
        {"id": station["id"]},
        {"$set": {
            "state": "OCCUPIED",
            "current_work_order_id": start_data.work_order_id,
            "current_coil_id": wo["coil_id"],
            "operator_id": current_user["sub"],
            "updated_at": datetime.now(timezone.utc).isoformat()
        }}
    )
    
    await log_audit(current_user["sub"], "START_PACKING", "WORK_ORDER", start_data.work_order_id, 
                   new_value={"mpl": start_data.mpl, "station": start_data.station})
    await manager.broadcast({"type": "packing_started", "work_order_id": start_data.work_order_id, "mpl": start_data.mpl})
    
    return {"message": "Packing started", "current_step": 3, "mpl": start_data.mpl, "station": start_data.station}

@api_router.post("/packing/restart")
async def restart_packing(start_data: StartPacking, current_user: Dict = Depends(get_current_user)):
    """Restart packing with new MPL/Station (when operator goes back from Step 3)"""
    # Get work order
    wo = await db.work_orders.find_one({"id": start_data.work_order_id})
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")
    
    # Release old station if exists
    if wo.get("assigned_station"):
        old_station = await db.stations.find_one({
            "mpl": wo.get("assigned_mpl"),
            "station_code": wo["assigned_station"]
        })
        if old_station and old_station.get("current_work_order_id") == start_data.work_order_id:
            await db.stations.update_one(
                {"id": old_station["id"]},
                {"$set": {
                    "state": "IDLE",
                    "current_work_order_id": None,
                    "current_coil_id": None,
                    "operator_id": None,
                    "updated_at": datetime.now(timezone.utc).isoformat()
                }}
            )
    
    # Validate new MPL
    if start_data.mpl not in ["MPL1", "MPL2", "MPL3"]:
        raise HTTPException(status_code=400, detail="Invalid MPL selected")
    
    # Get new station
    new_station = await db.stations.find_one({
        "mpl": start_data.mpl,
        "station_code": start_data.station
    })
    if not new_station:
        raise HTTPException(status_code=404, detail=f"Station {start_data.station} not found in {start_data.mpl}")
    
    if new_station["state"] not in ["IDLE", "COMPLETED"]:
        raise HTTPException(status_code=400, detail=f"Station {start_data.station} is not available")
    
    # Update work order with new MPL and station, reset to step 3
    await db.work_orders.update_one(
        {"id": start_data.work_order_id},
        {"$set": {
            "assigned_mpl": start_data.mpl,
            "assigned_station": start_data.station,
            "packing_status": "IN_PROGRESS",
            "operator_id": current_user["sub"],
            "current_step": 3,  # Reset to Step 3
            "updated_at": datetime.now(timezone.utc).isoformat()
        }}
    )
    
    # Update new station
    await db.stations.update_one(
        {"id": new_station["id"]},
        {"$set": {
            "state": "OCCUPIED",
            "current_work_order_id": start_data.work_order_id,
            "current_coil_id": wo["coil_id"],
            "operator_id": current_user["sub"],
            "updated_at": datetime.now(timezone.utc).isoformat()
        }}
    )
    
    await log_audit(current_user["sub"], "RESTART_PACKING", "WORK_ORDER", start_data.work_order_id, 
                   old_value={"mpl": wo.get("assigned_mpl"), "station": wo.get("assigned_station")},
                   new_value={"mpl": start_data.mpl, "station": start_data.station})
    
    return {"message": "Packing restarted with new MPL/Station", "current_step": 3}

@api_router.post("/packing/validate-step/{work_order_id}/{step_number}")
async def validate_step_only(work_order_id: str, step_number: int, current_user: Dict = Depends(get_current_user)):
    """Validate a step without progressing (for validation steps like 9, 16, 24, 27)"""
    wo = await db.work_orders.find_one({"id": work_order_id})
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")
    
    if wo["packing_status"] != "IN_PROGRESS":
        raise HTTPException(status_code=400, detail="Packing not in progress")
    
    # Import regex for barcode parsing
    import re
    
    # Run validation based on step number
    validation_results = []
    all_passed = True
    
    if step_number == 9:
        # Step 9 validation logic (copied from execute_step)
        # Check 1: Step 2 Station scan
        step2_scan = await db.scans.find_one({"work_order_id": work_order_id, "step_number": 2})
        station_ok = step2_scan is not None
        all_passed = all_passed and station_ok
        validation_results.append({
            "check": "Step 2: Station Barcode Scanned",
            "passed": station_ok,
            "message": f"Station: {step2_scan['barcode']}" if step2_scan else "Not scanned"
        })
        
        # Check 2: Step 3 Coil identity scan
        step3_scan = await db.scans.find_one({"work_order_id": work_order_id, "step_number": 3})
        coil_identity_ok = step3_scan is not None
        all_passed = all_passed and coil_identity_ok
        validation_results.append({
            "check": "Step 3: Coil Identity Binding",
            "passed": coil_identity_ok,
            "message": f"Coil: {wo['coil_id']}" if step3_scan else "Not scanned"
        })
        
        # Check 3: Step 4 Net weight captured
        net_weight = await db.weights.find_one({"work_order_id": work_order_id, "weight_type": "NET"})
        weight_ok = net_weight is not None and net_weight['weight_value'] > 0
        all_passed = all_passed and weight_ok
        validation_results.append({
            "check": "Step 4: Net Weight Captured",
            "passed": weight_ok,
            "message": f"{net_weight['weight_value']}t" if net_weight else "Not captured"
        })
        
        # Check 4: Step 8 Tri-scan complete
        step8_scans_raw = await db.scans.find({"work_order_id": work_order_id, "step_number": 8}, {"_id": 0}).to_list(None)
        step8_scans = []
        seen_types = set()
        for scan in step8_scans_raw:
            if scan["scan_type"] not in seen_types:
                step8_scans.append(scan)
                seen_types.add(scan["scan_type"])
        
        tri_scan_ok = len(step8_scans) >= 3
        all_passed = all_passed and tri_scan_ok
        validation_results.append({
            "check": "Step 8: Tri-Scan Complete (ID + Station + OD)",
            "passed": tri_scan_ok,
            "message": f"{len(step8_scans)}/3 unique scan types" if len(step8_scans) < 3 else "Complete"
        })
        
        # Check 5: Label types correct
        if tri_scan_ok:
            scan_types = sorted([s["scan_type"] for s in step8_scans])
            expected_types = sorted(["ID", "STATION", "OD"])
            label_types_ok = scan_types == expected_types
            all_passed = all_passed and label_types_ok
            validation_results.append({
                "check": "Step 8: Label Types Correct",
                "passed": label_types_ok,
                "message": f"Found: {', '.join(scan_types)}" if label_types_ok else f"Expected: ID, STATION, OD"
            })
        else:
            all_passed = False
            validation_results.append({
                "check": "Step 8: Label Types Correct",
                "passed": False,
                "message": "Tri-scan incomplete"
            })
        
        # Check 6: Identity chain
        if step3_scan and tri_scan_ok:
            step8_od = await db.scans.find_one({"work_order_id": work_order_id, "step_number": 8, "scan_type": "OD"})
            step8_id = await db.scans.find_one({"work_order_id": work_order_id, "step_number": 8, "scan_type": "ID"})
            
            if step8_od and step8_id:
                identity_check = await validate_identity_chain(work_order_id, step8_od["barcode"], 9)
                pattern = r'^(\S+)\s+'
                od_match = re.match(pattern, step8_od["barcode"])
                id_match = re.match(pattern, step8_id["barcode"])
                
                if od_match and id_match:
                    od_coil_id = od_match.group(1)
                    id_coil_id = id_match.group(1)
                    id_od_match = od_coil_id == id_coil_id
                else:
                    id_od_match = False
                
                identity_ok = identity_check["valid"] and id_od_match
                all_passed = all_passed and identity_ok
                validation_results.append({
                    "check": "Identity Chain: Step 3 ↔ Step 8 Match (ID == OD)",
                    "passed": identity_ok,
                    "message": f"Coil {wo['coil_id']} consistent" if identity_ok else "Mismatch detected"
                })
            else:
                all_passed = False
                validation_results.append({
                    "check": "Identity Chain: Step 3 ↔ Step 8 Match (ID == OD)",
                    "passed": False,
                    "message": "Step 8 OD or ID scan not found"
                })
        else:
            all_passed = False
            validation_results.append({
                "check": "Identity Chain: Step 3 ↔ Step 8 Match (ID == OD)",
                "passed": False,
                "message": "Prerequisites missing"
            })
        
        # Check 7: Station Assignment & Reassignment (Flexible)
        station_reassignment_performed = False
        
        if station_ok and tri_scan_ok:
            step8_station = await db.scans.find_one({"work_order_id": work_order_id, "step_number": 8, "scan_type": "STATION"})
            
            if step8_station and step2_scan:
                step2_station = step2_scan["barcode"]
                step8_station_barcode = step8_station["barcode"]
                
                if step2_station != step8_station_barcode:
                    # REASSIGNMENT LOGIC
                    parts = step8_station_barcode.split()
                    if len(parts) == 2:
                        new_mpl = parts[0]
                        new_station_code = parts[1]
                        
                        new_station = await db.stations.find_one({"mpl": new_mpl, "station_code": new_station_code})
                        
                        if new_station:
                            if new_station.get("state") == "IDLE" or new_station.get("current_work_order_id") == work_order_id:
                                # Release old station
                                old_parts = step2_station.split()
                                if len(old_parts) == 2:
                                    old_mpl = old_parts[0]
                                    old_station_code = old_parts[1]
                                    
                                    await db.stations.update_one(
                                        {"mpl": old_mpl, "station_code": old_station_code},
                                        {"$set": {"state": "IDLE", "current_work_order_id": None, "current_coil_id": None, "updated_at": datetime.now(timezone.utc).isoformat()}}
                                    )
                                
                                # Lock new station
                                await db.stations.update_one(
                                    {"mpl": new_mpl, "station_code": new_station_code},
                                    {"$set": {"state": "OCCUPIED", "current_work_order_id": work_order_id, "current_coil_id": wo.get("coil_id"), "updated_at": datetime.now(timezone.utc).isoformat()}}
                                )
                                
                                # Update work order
                                await db.work_orders.update_one(
                                    {"id": work_order_id},
                                    {"$set": {"assigned_mpl": new_mpl, "assigned_station": new_station_code, "updated_at": datetime.now(timezone.utc).isoformat()}}
                                )
                                
                                # Refresh work order
                                wo = await db.work_orders.find_one({"id": work_order_id})
                                
                                # Update Step 2 scan
                                await db.scans.update_one(
                                    {"work_order_id": work_order_id, "step_number": 2},
                                    {"$set": {"barcode": step8_station_barcode}}
                                )
                                
                                station_reassignment_performed = True
                                
                                validation_results.append({
                                    "check": "Station Assignment (Flexible Reassignment)",
                                    "passed": True,
                                    "message": f"✅ Station reassigned: {step2_station} → {step8_station_barcode} (Old station released, new station locked)"
                                })
                            else:
                                all_passed = False
                                validation_results.append({
                                    "check": "Station Assignment (Flexible Reassignment)",
                                    "passed": False,
                                    "message": f"❌ Cannot reassign: New station {step8_station_barcode} is occupied by another work order"
                                })
                        else:
                            all_passed = False
                            validation_results.append({
                                "check": "Station Assignment (Flexible Reassignment)",
                                "passed": False,
                                "message": f"❌ Station {step8_station_barcode} not found in system"
                            })
                    else:
                        all_passed = False
                        validation_results.append({
                            "check": "Station Assignment (Flexible Reassignment)",
                            "passed": False,
                            "message": f"❌ Invalid station barcode format: {step8_station_barcode}"
                        })
                else:
                    validation_results.append({
                        "check": "Station Assignment (Flexible Reassignment)",
                        "passed": True,
                        "message": f"Station consistent: {step2_station}"
                    })
        
        # Check 8: Barcode uniqueness (plant-wide) - Check only COIL ID, not full barcodes
        if step3_scan:
            all_unique = True
            duplicate_info = []
            
            coil_id = wo.get("coil_id")
            
            if coil_id:
                # Check if this coil ID is being used in ANY OTHER work order (not this one)
                other_active_wo = await db.work_orders.find_one({
                    "coil_id": coil_id,
                    "packing_status": {"$in": ["IN_PROGRESS", "PAUSED"]},
                    "id": {"$ne": work_order_id}  # Critical: exclude current WO
                })
                
                if other_active_wo:
                    all_unique = False
                    other_wo_id = other_active_wo.get('id', 'unknown')
                    duplicate_info.append(f"Coil {coil_id} in use at {other_active_wo.get('assigned_mpl')}-{other_active_wo.get('assigned_station')} (WO: {other_wo_id[:8]}...)")
            
            all_passed = all_passed and all_unique
            validation_results.append({
                "check": "Barcode Uniqueness (Plant-Wide)",
                "passed": all_unique,
                "message": "Coil not in use elsewhere" if all_unique else f"Duplicate work order found: {', '.join(duplicate_info)}"
            })
        
        # Check 9: Coil NOT previously FG-labeled
        existing_fg = await db.work_orders.find_one({
            "coil_id": wo.get("coil_id"),
            "fg_code": {"$exists": True, "$ne": None},
            "packing_status": "COMPLETED",
            "id": {"$ne": work_order_id}
        })
        
        not_fg_labeled = existing_fg is None
        all_passed = all_passed and not_fg_labeled
        validation_results.append({
            "check": "Coil NOT Previously FG-Labeled",
            "passed": not_fg_labeled,
            "message": f"Fresh coil" if not_fg_labeled else f"Already has FG: {existing_fg.get('fg_code')}"
        })
        
        # Check 10: Station lock
        station = await db.stations.find_one({
            "mpl": wo.get("assigned_mpl"),
            "station_code": wo.get("assigned_station")
        })
        station_ok = station and station.get("current_work_order_id") == work_order_id
        all_passed = all_passed and station_ok
        validation_results.append({
            "check": "Station Lock Active",
            "passed": station_ok,
            "message": f"{wo.get('assigned_mpl')}-{wo.get('assigned_station')} locked" if station_ok else "Not locked"
        })
    
    elif step_number == 16:
        # Step 16 validation logic - comprehensive jacket stage validation
        print(f"[DEBUG] validate-step endpoint - Step 16 validation started")
        
        # Check 1: Step 2 Station scan
        step2_scan = await db.scans.find_one({"work_order_id": work_order_id, "step_number": 2})
        station_ok = step2_scan is not None
        all_passed = all_passed and station_ok
        validation_results.append({
            "check": "Step 2: Station Barcode Scanned",
            "passed": station_ok,
            "message": f"Station: {step2_scan['barcode']}" if step2_scan else "Not scanned"
        })
        
        # Check 2: Step 3 Coil identity scan
        step3_scan = await db.scans.find_one({"work_order_id": work_order_id, "step_number": 3})
        coil_identity_ok = step3_scan is not None
        all_passed = all_passed and coil_identity_ok
        validation_results.append({
            "check": "Step 3: Coil Identity Binding",
            "passed": coil_identity_ok,
            "message": f"Coil: {wo['coil_id']}" if step3_scan else "Not scanned"
        })
        
        # Check 3: Step 8 Tri-scan complete
        step8_scans_raw = await db.scans.find({"work_order_id": work_order_id, "step_number": 8}, {"_id": 0}).to_list(None)
        step8_scans = []
        seen_types = set()
        for scan in step8_scans_raw:
            if scan["scan_type"] not in seen_types:
                step8_scans.append(scan)
                seen_types.add(scan["scan_type"])
        
        tri_scan_ok = len(step8_scans) >= 3
        all_passed = all_passed and tri_scan_ok
        validation_results.append({
            "check": "Step 8: Tri-Scan Complete (ID + Station + OD)",
            "passed": tri_scan_ok,
            "message": f"{len(step8_scans)}/3 unique scan types" if len(step8_scans) < 3 else "Complete"
        })
        
        # Check 4: Step 15 Duo-scan complete
        step15_scans_raw = await db.scans.find({"work_order_id": work_order_id, "step_number": 15}, {"_id": 0}).to_list(None)
        step15_scans = []
        seen_types = set()
        for scan in step15_scans_raw:
            if scan["scan_type"] not in seen_types:
                step15_scans.append(scan)
                seen_types.add(scan["scan_type"])
        
        duo_scan_ok = len(step15_scans) >= 2
        all_passed = all_passed and duo_scan_ok
        validation_results.append({
            "check": "Step 15: Duo-Scan Complete (JACKET + OD)",
            "passed": duo_scan_ok,
            "message": f"{len(step15_scans)}/2 unique scan types" if len(step15_scans) < 2 else "Complete"
        })
        
        # Check 5: CRITICAL - ID (Step 8) matches JACKET (Step 15)
        step8_id_scan = next((s for s in step8_scans if s["scan_type"] == "ID"), None)
        step15_jacket_scan = next((s for s in step15_scans if s["scan_type"] == "JACKET"), None)
        
        id_jacket_match = False
        if step8_id_scan and step15_jacket_scan:
            step8_id_barcode = step8_id_scan["barcode"].strip().upper()
            step15_jacket_barcode = step15_jacket_scan["barcode"].strip().upper()
            id_jacket_match = step8_id_barcode == step15_jacket_barcode
            
            all_passed = all_passed and id_jacket_match
            validation_results.append({
                "check": "Step 8 ID → Step 15 JACKET Match",
                "passed": id_jacket_match,
                "message": f"Match: {step8_id_barcode[:20]}..." if id_jacket_match else f"ID: {step8_id_barcode[:20]}... ≠ JACKET: {step15_jacket_barcode[:20]}..."
            })
        else:
            all_passed = False
            validation_results.append({
                "check": "Step 8 ID → Step 15 JACKET Match",
                "passed": False,
                "message": "Missing ID or JACKET scan"
            })
        
        # Check 6: CRITICAL - OD (Step 8) matches OD (Step 15)
        step8_od_scan = next((s for s in step8_scans if s["scan_type"] == "OD"), None)
        step15_od_scan = next((s for s in step15_scans if s["scan_type"] == "OD"), None)
        
        od_match = False
        if step8_od_scan and step15_od_scan:
            step8_od_barcode = step8_od_scan["barcode"].strip().upper()
            step15_od_barcode = step15_od_scan["barcode"].strip().upper()
            od_match = step8_od_barcode == step15_od_barcode
            
            all_passed = all_passed and od_match
            validation_results.append({
                "check": "Step 8 OD → Step 15 OD Match",
                "passed": od_match,
                "message": f"Match: {step8_od_barcode[:20]}..." if od_match else f"Step 8: {step8_od_barcode[:20]}... ≠ Step 15: {step15_od_barcode[:20]}..."
            })
        else:
            all_passed = False
            validation_results.append({
                "check": "Step 8 OD → Step 15 OD Match",
                "passed": False,
                "message": "Missing OD scan in Step 8 or Step 15"
            })
        
        # Check 7: Step 14 Manual entry completed
        print(f"[DEBUG] validate-step - Checking Step 14 for work_order: {work_order_id}")
        
        # Query for non-superseded Step 14 execution
        step14_executions_list = await db.step_executions.find({
            "work_order_id": work_order_id,
            "step_number": 14,
            "is_superseded": {"$ne": True}
        }).sort([("completed_at", -1)]).to_list(1)
        
        step14_execution = step14_executions_list[0] if step14_executions_list else None
        print(f"[DEBUG] validate-step - Found {len(step14_executions_list)} non-superseded Step 14 executions")
        
        # Parse the JSON data field to check for manual_data
        manual_entry_ok = False
        if step14_execution:
            print(f"[DEBUG] validate-step - Step 14 execution found, checking data structure")
            if "data" in step14_execution:
                import json
                raw_data = step14_execution["data"]
                try:
                    data_obj = json.loads(raw_data) if isinstance(raw_data, str) else raw_data
                    print(f"[DEBUG] validate-step - Parsed data_obj keys: {list(data_obj.keys())}")
                    
                    # Check for input.manual_data structure
                    if "input" in data_obj and "manual_data" in data_obj["input"]:
                        manual_entry_ok = True
                        print(f"[DEBUG] validate-step - Found manual_data: {data_obj['input']['manual_data']}")
                    else:
                        print(f"[DEBUG] validate-step - manual_data not found in expected structure")
                except Exception as e:
                    print(f"[ERROR] validate-step - Failed to parse Step 14 data: {e}")
        else:
            print(f"[WARNING] validate-step - No Step 14 execution found!")
        
        all_passed = all_passed and manual_entry_ok
        validation_results.append({
            "check": "Step 14: Manual Entry Completed",
            "passed": manual_entry_ok,
            "message": "Coil details written on jacket" if manual_entry_ok else "Not completed"
        })
        
        print(f"[DEBUG] validate-step endpoint - Step 16 validation complete. Total checks: {len(validation_results)}, All passed: {all_passed}")
    
    elif step_number == 24:
        # Step 24 validation logic - FG Label and Jacket Coil ID matching
        print(f"[DEBUG] validate-step endpoint - Step 24 validation started")
        
        # Check 1: FG Label generated
        fg_label = await db.fg_labels.find_one({"work_order_id": work_order_id})
        fg_label_ok = fg_label is not None
        all_passed = all_passed and fg_label_ok
        validation_results.append({
            "check": "Step 22: FG Label Generated",
            "passed": fg_label_ok,
            "message": f"FG Code: {fg_label['fg_code']}" if fg_label else "Not generated"
        })
        
        # Check 2: Step 23 FG scan
        step23_fg_scan = await db.scans.find_one({
            "work_order_id": work_order_id,
            "step_number": 23,
            "scan_type": "FG"
        })
        fg_scan_ok = step23_fg_scan is not None
        all_passed = all_passed and fg_scan_ok
        validation_results.append({
            "check": "Step 23: FG Scanned",
            "passed": fg_scan_ok,
            "message": f"Scanned: {step23_fg_scan['barcode']}" if step23_fg_scan else "Not scanned"
        })
        
        # Check 3: Step 23 Jacket scan
        step23_jacket_scan = await db.scans.find_one({
            "work_order_id": work_order_id,
            "step_number": 23,
            "scan_type": "JACKET"
        })
        jacket_scan_ok = step23_jacket_scan is not None
        all_passed = all_passed and jacket_scan_ok
        validation_results.append({
            "check": "Step 23: Jacket Scanned",
            "passed": jacket_scan_ok,
            "message": f"Scanned: {step23_jacket_scan['barcode'][:30]}..." if step23_jacket_scan else "Not scanned"
        })
        
        # Check 4: CRITICAL - Coil ID Match
        if fg_label and step23_jacket_scan:
            pattern = r'^(\S+)'
            jacket_match = re.match(pattern, step23_jacket_scan["barcode"])
            jacket_coil_id = jacket_match.group(1) if jacket_match else step23_jacket_scan["barcode"]
            
            # FGLabels table doesn't store coil_id, retrieve it from work order
            fg_coil_id = wo.get("coil_id")
            
            coil_id_match = fg_coil_id and jacket_coil_id.upper() == fg_coil_id.upper()
            all_passed = all_passed and coil_id_match
            validation_results.append({
                "check": "FG Label ↔ Jacket Coil ID Match",
                "passed": coil_id_match,
                "message": f"Both for Coil: {fg_coil_id}" if coil_id_match else f"FG: {fg_coil_id} ≠ Jacket: {jacket_coil_id}"
            })
        else:
            all_passed = False
            validation_results.append({
                "check": "FG Label ↔ Jacket Coil ID Match",
                "passed": False,
                "message": "Missing FG label or Jacket scan"
            })
        
        # Check 5: Net weight
        net_weight = await db.weights.find_one({
            "work_order_id": work_order_id,
            "weight_type": "NET"
        })
        net_weight_ok = net_weight is not None
        all_passed = all_passed and net_weight_ok
        validation_results.append({
            "check": "Net Weight Captured",
            "passed": net_weight_ok,
            "message": f"{net_weight['weight_value']}t" if net_weight else "Not captured"
        })
        
        # Check 6: Gross weight
        gross_weight = await db.weights.find_one({
            "work_order_id": work_order_id,
            "weight_type": "GROSS"
        })
        gross_weight_ok = gross_weight is not None
        all_passed = all_passed and gross_weight_ok
        validation_results.append({
            "check": "Gross Weight Captured",
            "passed": gross_weight_ok,
            "message": f"{gross_weight['weight_value']}t" if gross_weight else "Not captured"
        })
        
        print(f"[DEBUG] validate-step endpoint - Step 24 validation complete. Total checks: {len(validation_results)}, All passed: {all_passed}")
    
    return {
        "validation_passed": all_passed,
        "validation_results": validation_results,
        "message": f"✅ All {len(validation_results)} validations passed" if all_passed else f"❌ {sum(1 for v in validation_results if not v['passed'])} validation(s) failed"
    }

@api_router.get("/packing/fg-label/{work_order_id}")
async def get_fg_label(work_order_id: str, current_user: Dict = Depends(get_current_user)):
    """Get or generate FG label data for preview/confirmation"""
    wo = await db.work_orders.find_one({"id": work_order_id})
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")
    
    # Check if FG label already exists
    existing_label = await db.fg_labels.find_one({"work_order_id": work_order_id}, {"_id": 0})
    
    if existing_label:
        # Enrich with data from Coils table for display
        coil = await db.coils.find_one({"coil_id": wo["coil_id"]})
        
        # Get net and gross weight records for display
        net_weight_record = await db.weights.find_one({
            "work_order_id": work_order_id,
            "weight_type": "NET"
        })
        gross_weight_record = await db.weights.find_one({
            "work_order_id": work_order_id,
            "weight_type": "GROSS"
        })
        
        # Get Step 3 scan for coil barcode
        step3_scan = await db.scans.find_one({
            "work_order_id": work_order_id,
            "step_number": 3
        })
        
        # Get Step 15 jacket scan
        step15_jacket = await db.scans.find_one({
            "work_order_id": work_order_id,
            "step_number": 15,
            "scan_type": "JACKET"
        })
        
        enriched_label = {
            "fg_code": existing_label.get("fg_code"),
            "customer": coil.get("customer") if coil else None,
            "order_number": coil.get("order_number") if coil else None,
            "thickness": float(coil.get("thickness")) if coil and coil.get("thickness") else None,
            "width": float(coil.get("width")) if coil and coil.get("width") else None,
            "diameter": float(coil.get("diameter")) if coil and coil.get("diameter") else None,
            "net_weight": float(net_weight_record["weight_value"]) if net_weight_record else None,
            "gross_weight": float(gross_weight_record["weight_value"]) if gross_weight_record else None,
            "net_weighing_station": net_weight_record.get("weighing_station") if net_weight_record else None,
            "gross_weighing_station": gross_weight_record.get("weighing_station") if gross_weight_record else None,
            "coil_barcode": step3_scan["barcode"] if step3_scan else None,
            "jacket_barcode": step15_jacket["barcode"] if step15_jacket else None,
            "mpl": wo.get("assigned_mpl"),
            "station": wo.get("assigned_station"),
            "operator_id": wo.get("started_by"),
            "packing_style": coil.get("packing_style") if coil else None,
            "generated_at": existing_label.get("generated_at"),
            "generated_by": existing_label.get("generated_by")
        }
        return {
            "exists": True,
            "label": enriched_label,
            "message": "FG Label already generated. You can reprint or regenerate."
        }
    
    # Get coil data from Coils table (MS SQL schema - normalized)
    print(f"[DEBUG] FG Label - Fetching coil data for coil_id: {wo['coil_id']}")
    coil = await db.coils.find_one({"coil_id": wo["coil_id"]})
    print(f"[DEBUG] FG Label - Coil found: {coil is not None}")
    if coil:
        print(f"[DEBUG] FG Label - Coil keys: {list(coil.keys())}")
        print(f"[DEBUG] FG Label - Customer: {coil.get('customer')}")
        print(f"[DEBUG] FG Label - Order Number: {coil.get('order_number')}")
        print(f"[DEBUG] FG Label - Thickness: {coil.get('thickness')}")
        print(f"[DEBUG] FG Label - Width: {coil.get('width')}")
        print(f"[DEBUG] FG Label - Diameter: {coil.get('diameter')}")
    if not coil:
        raise HTTPException(status_code=400, detail=f"Coil data not found for coil_id: {wo['coil_id']}")
    
    # Get Step 3 scan for coil barcode
    step3_scan = await db.scans.find_one({
        "work_order_id": work_order_id,
        "step_number": 3
    })
    
    # Get Step 15 jacket scan
    step15_jacket = await db.scans.find_one({
        "work_order_id": work_order_id,
        "step_number": 15,
        "scan_type": "JACKET"
    })
    
    # Get net weight
    net_weight_record = await db.weights.find_one({
        "work_order_id": work_order_id,
        "weight_type": "NET"
    })
    
    # Get gross weight
    gross_weight_record = await db.weights.find_one({
        "work_order_id": work_order_id,
        "weight_type": "GROSS"
    })
    
    if not all([step3_scan, net_weight_record, gross_weight_record]):
        raise HTTPException(
            status_code=400,
            detail="Missing required data. Ensure Steps 3, 4, and 20 are completed."
        )
    
    # Get packing style details
    packing_style_code = wo.get("packing_style_code")
    packing_style_name = coil.get("packing_style", packing_style_code)  # Use packing_style from Coils table
    
    if packing_style_code:
        packing_style_rec = await db.packing_styles.find_one({"code": packing_style_code})
        if packing_style_rec:
            packing_style_name = packing_style_rec.get("name", packing_style_code)
    
    # Prepare FG label data with all fields from Coils table
    label_data = {
        "coil_id": wo["coil_id"],
        "customer": coil.get("customer"),  # From Coils table
        "order_number": coil.get("order_number"),  # From Coils table
        "thickness": float(coil.get("thickness")) if coil.get("thickness") else None,  # From Coils table
        "width": float(coil.get("width")) if coil.get("width") else None,  # From Coils table
        "diameter": float(coil.get("diameter")) if coil.get("diameter") else None,  # From Coils table
        "net_weight": float(net_weight_record["weight_value"]),
        "gross_weight": float(gross_weight_record["weight_value"]),
        "net_weighing_station": net_weight_record.get("weighing_station"),  # Weighing station for NET weight (Step 4)
        "gross_weighing_station": gross_weight_record.get("weighing_station"),  # Weighing station for GROSS weight (Step 20)
        "coil_barcode": step3_scan["barcode"],
        "jacket_barcode": step15_jacket["barcode"] if step15_jacket else None,
        "mpl": wo.get("assigned_mpl"),
        "station": wo.get("assigned_station"),
        "packing_style": packing_style_name,
        "operator_id": wo.get("started_by")  # operator_id field doesn't exist in WorkOrders, use started_by
    }
    
    return {
        "exists": False,
        "label_data": label_data,
        "message": "FG Label data generated. Please confirm to create label."
    }

@api_router.post("/packing/fg-label/generate/{work_order_id}")
async def generate_fg_label(work_order_id: str, regenerate: bool = False, current_user: Dict = Depends(get_current_user)):
    """Generate and save FG label"""
    wo = await db.work_orders.find_one({"id": work_order_id})
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")
    
    # Check if label already exists
    existing_label = await db.fg_labels.find_one({"work_order_id": work_order_id})
    
    if existing_label and not regenerate:
        raise HTTPException(
            status_code=400,
            detail="FG Label already exists. Set regenerate=true to create a new one."
        )
    
    # Get label data
    label_response = await get_fg_label(work_order_id, current_user)
    label_data = label_response.get("label_data") or label_response.get("label", {})
    
    # Generate unique FG code
    fg_code = f"FG{uuid.uuid4().hex[:12].upper()}"
    
    # Check uniqueness
    is_unique = await check_barcode_uniqueness(fg_code, "FG", work_order_id)
    while not is_unique:
        fg_code = f"FG{uuid.uuid4().hex[:12].upper()}"
        is_unique = await check_barcode_uniqueness(fg_code, "FG", work_order_id)
    
    # Create FG label record
    # Note: MS SQL FGLabels schema only has these 5 columns:
    # id, work_order_id, fg_code, generated_at, generated_by
    fg_label = {
        "id": str(uuid.uuid4()),  # Generate UUID for id field
        "work_order_id": work_order_id,
        "fg_code": fg_code,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generated_by": current_user["sub"]
    }
    
    # For display purposes, keep the full label data (not saved to FGLabels table)
    fg_label_display = {
        **fg_label,
        "fg_code": fg_code,  # For frontend compatibility
        "customer": label_data.get("customer"),
        "order_number": label_data.get("order_number"),
        "thickness": label_data["thickness"],
        "width": label_data["width"],
        "diameter": label_data["diameter"],
        "net_weighing_station": label_data.get("net_weighing_station"),
        "gross_weighing_station": label_data.get("gross_weighing_station"),
        "coil_barcode": label_data["coil_barcode"],
        "jacket_barcode": label_data.get("jacket_barcode"),
        "mpl": label_data["mpl"],
        "station": label_data["station"],
        "operator_id": label_data["operator_id"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "print_count": 0,
        "last_printed_at": None
    }
    
    # Delete old label if regenerating
    if regenerate and existing_label:
        await db.fg_labels.delete_one({"work_order_id": work_order_id})
    
    # Save new label (only MS SQL schema fields)
    await db.fg_labels.insert_one(fg_label)
    
    # Update work order with FG code
    await db.work_orders.update_one(
        {"id": work_order_id},
        {"$set": {"fg_code": fg_code, "updated_at": datetime.now(timezone.utc).isoformat()}}
    )
    
    # Log audit
    await log_audit(
        current_user["sub"],
        "GENERATE_FG_LABEL" if not regenerate else "REGENERATE_FG_LABEL",
        "FG_LABEL",
        work_order_id,
        new_value={"fg_code": fg_code, "coil_id": label_data["coil_id"]}
    )
    
    return {
        "message": "FG Label generated successfully",
        "fg_label": fg_label_display  # Return full display version for frontend
    }

@api_router.post("/packing/fg-label/print/{work_order_id}")
async def print_fg_label(work_order_id: str, current_user: Dict = Depends(get_current_user)):
    """Send FG label to printer API"""
    # Get FG label
    fg_label = await db.fg_labels.find_one({"work_order_id": work_order_id}, {"_id": 0})
    if not fg_label:
        raise HTTPException(status_code=404, detail="FG Label not found. Generate label first.")
    
    # Get work order
    wo = await db.work_orders.find_one({"id": work_order_id})
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")
    
    # Get coil data for enrichment
    coil = await db.coils.find_one({"coil_id": wo["coil_id"]})
    
    # Get weight records
    net_weight_record = await db.weights.find_one({
        "work_order_id": work_order_id,
        "weight_type": "NET"
    })
    gross_weight_record = await db.weights.find_one({
        "work_order_id": work_order_id,
        "weight_type": "GROSS"
    })
    
    # Prepare printer payload with enriched data
    printer_payload = {
        "label_type": "FG_COIL",
        "fg_code": fg_label["fg_code"],
        "coil_id": wo["coil_id"],
        "customer": coil.get("customer") if coil else None,
        "order_number": coil.get("order_number") if coil else None,
        "thickness": float(coil.get("thickness")) if coil and coil.get("thickness") else None,
        "width": float(coil.get("width")) if coil and coil.get("width") else None,
        "diameter": float(coil.get("diameter")) if coil and coil.get("diameter") else None,
        "net_weight": float(net_weight_record["weight_value"]) if net_weight_record else None,
        "gross_weight": float(gross_weight_record["weight_value"]) if gross_weight_record else None,
        "mpl": wo.get("assigned_mpl"),
        "station": wo.get("assigned_station"),
        "timestamp": datetime.now(timezone.utc).isoformat()
    }
    
    # TODO: Replace with actual printer API call
    # For now, mock the printer API response
    try:
        # Simulated printer API call
        # response = requests.post("http://printer-api/print", json=printer_payload, timeout=5)
        # response.raise_for_status()
        
        # Mock success response
        printer_response = {
            "status": "success",
            "printer_id": "FG_PRINTER_01",
            "job_id": f"PRINT_{uuid.uuid4().hex[:8].upper()}",
            "message": "Label sent to printer successfully"
        }
        
        # Note: FGLabels table doesn't have print_count or last_printed columns
        # Print history is tracked via audit log instead
        
        # Log audit
        await log_audit(
            current_user["sub"],
            "PRINT_FG_LABEL",
            "FG_LABEL",
            work_order_id,
            new_value={"fg_code": fg_label["fg_code"], "printer_job": printer_response["job_id"]}
        )
        
        return {
            "message": "FG Label printed successfully",
            "printer_response": printer_response,
            "fg_code": fg_label["fg_code"]
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Printer API error: {str(e)}")

@api_router.get("/fg-labels/work-order/{work_order_id}")
async def get_fg_label_by_work_order(work_order_id: str, current_user: Dict = Depends(get_current_user)):
    """Get FG label for a specific work order"""
    fg_label = await db.fg_labels.find_one({"work_order_id": work_order_id}, {"_id": 0})
    
    if not fg_label:
        raise HTTPException(status_code=404, detail="FG label not found for this work order")
    
    return fg_label

@api_router.get("/reports/coil-packing-customer/{coil_id}")
async def get_coil_packing_customer_report(coil_id: str, current_user: Dict = Depends(get_current_user)):
    """Generate customer-facing coil packing report with all completed steps, actions, barcodes, photos, and timestamps"""
    
    # Get the most recent completed work order for this coil
    # Use find() with sort and limit since find_one() doesn't support sort in MS SQL
    work_orders = await db.work_orders.find(
        {"coil_id": coil_id, "packing_status": "COMPLETED"},
        {"_id": 0}
    ).sort("completed_at", -1).limit(1).to_list(1)
    
    if not work_orders:
        raise HTTPException(status_code=404, detail=f"No completed work order found for Coil ID: {coil_id}")
    
    wo = work_orders[0]
    work_order_id = wo["id"]
    
    # Get coil data from Coils table (not embedded data which may be incomplete)
    coil = await db.coils.find_one({"coil_id": coil_id}, {"_id": 0})
    if not coil:
        # Fallback to embedded coil data if not found in Coils table
        coil = wo.get("coil", {})
    
    # Get FG label
    fg_label = await db.fg_labels.find_one({"work_order_id": work_order_id}, {"_id": 0})
    
    # Get ALL step executions (customer wants all completed steps with actions)
    # Filter out superseded records
    step_executions = await db.step_executions.find(
        {
            "work_order_id": work_order_id,
            "is_superseded": {"$ne": True}
        },
        {"_id": 0}
    ).sort("step_number", 1).to_list(None)
    
    # Get all scans (exclude superseded)
    scans = await db.scans.find(
        {
            "work_order_id": work_order_id,
            "is_superseded": {"$ne": True}
        },
        {"_id": 0}
    ).sort([("step_number", 1), ("timestamp", 1)]).to_list(None)
    
    # Get all weights (exclude superseded)
    weights = await db.weights.find(
        {
            "work_order_id": work_order_id,
            "is_superseded": {"$ne": True}
        },
        {"_id": 0}
    ).sort("timestamp", 1).to_list(None)
    
    # Get all photos (exclude superseded)
    photos = await db.photos.find(
        {
            "work_order_id": work_order_id,
            "is_superseded": {"$ne": True}
        },
        {"_id": 0}
    ).sort([("step_number", 1), ("timestamp", 1)]).to_list(None)
    
    # Get all unique operator IDs and fetch their names
    # Note: StepExecutions table uses 'executed_by' field, not 'operator_id'
    operator_ids = set()
    for step_exec in step_executions:
        # Check both executed_by (MS SQL field) and operator_id (legacy field)
        op_id = step_exec.get("executed_by") or step_exec.get("operator_id")
        if op_id:
            operator_ids.add(op_id)
    
    # Fetch operator details
    operator_map = {}
    if operator_ids:
        users = await db.users.find({"id": {"$in": list(operator_ids)}}, {"_id": 0}).to_list(None)
        for user in users:
            operator_map[user["id"]] = user.get("full_name", user.get("username", "Unknown"))
    
    # Build step-wise summary with all actions
    step_summary = []
    for step_exec in step_executions:
        step_num = step_exec["step_number"]
        step_name = step_exec.get("step_name", f"Step {step_num}")
        
        # Get scans for this step
        step_scans = [s for s in scans if s["step_number"] == step_num]
        
        # Get photos for this step
        step_photos = [p for p in photos if p["step_number"] == step_num]
        
        # Get weights for this step
        step_weights = []
        if step_num == 4:  # Net weight
            net_weight = next((w for w in weights if w["weight_type"] == "NET"), None)
            if net_weight:
                step_weights.append(net_weight)
        elif step_num == 20:  # Gross weight
            gross_weight = next((w for w in weights if w["weight_type"] == "GROSS"), None)
            if gross_weight:
                step_weights.append(gross_weight)
        
        # Get operator name from map
        # Check both executed_by (MS SQL field) and operator_id (legacy field)
        operator_id = step_exec.get("executed_by") or step_exec.get("operator_id")
        operator_name = operator_map.get(operator_id, step_exec.get("operator_name", "Unknown"))
        
        # Build step data
        step_data = {
            "step_number": step_num,
            "step_name": step_name,
            "status": step_exec.get("status"),
            "operator_name": operator_name,
            "operator_id": operator_id,
            "completed_at": step_exec.get("completed_at"),
            "actions_performed": [],
            "barcodes_scanned": [{"type": s.get("scan_type"), "barcode": s.get("barcode")} for s in step_scans],
            "photos_captured": len(step_photos),
            "photos": step_photos,
            "weights": step_weights,
            "last_action_timestamp": step_exec.get("completed_at")
        }
        
        # Add action descriptions
        if step_scans:
            step_data["actions_performed"].append(f"Scanned {len(step_scans)} barcode(s)")
        if step_photos:
            step_data["actions_performed"].append(f"Captured {len(step_photos)} photo(s)")
        if step_weights:
            step_data["actions_performed"].append(f"Recorded weight: {step_weights[0]['weight_value']}t")
        if step_exec.get("validation_results"):
            step_data["actions_performed"].append("System validation performed")
        if not step_data["actions_performed"]:
            step_data["actions_performed"].append("Step completed")
        
        step_summary.append(step_data)
    
    # Get packing materials from packing style
    packing_materials = []
    packing_style_code = coil.get("packing_style") or wo.get("packing_style")  # Try coil first, then work order
    if packing_style_code:
        packing_style = await db.packing_styles.find_one({"code": packing_style_code}, {"_id": 0})
        if packing_style:
            materials_value = packing_style.get('materials')
            if materials_value:
                # Handle materials - can be JSON string or NULL
                if isinstance(materials_value, str) and materials_value.strip():
                    try:
                        packing_materials = json.loads(materials_value)
                    except:
                        packing_materials = []
                elif isinstance(materials_value, list):
                    packing_materials = materials_value
    
    # Compile customer report
    report = {
        "report_id": f"CRPT-{coil_id}",
        "report_type": "CUSTOMER_FACING",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "coil": {
            "coil_id": coil.get("coil_id"),
            "customer": coil.get("customer"),
            "order_number": coil.get("order_number"),
            "thickness": coil.get("thickness"),
            "width": coil.get("width"),
            "diameter": coil.get("diameter"),
            "net_weight": coil.get("net_weight"),
            "gross_weight": coil.get("gross_weight"),
            "packing_style": coil.get("packing_style") or wo.get("packing_style")  # Try coil first, then work order
        },
        "fg_label": {
            "fg_code": fg_label["fg_code"] if fg_label else None,
            "generated_at": fg_label.get("generated_at") if fg_label else None,
            "print_count": 0  # Print count not tracked in simplified schema
        },
        "packing_materials": packing_materials,  # Bill of Packing Materials (BOPM)
        "packing_summary": {
            "total_steps_completed": len(step_executions),
            "total_barcodes_scanned": len(scans),
            "total_photos_captured": len(photos),
            "packing_started_at": wo.get("started_at"),
            "packing_completed_at": wo.get("completed_at"),
            "assigned_mpl": wo.get("assigned_mpl")
        },
        "steps": step_summary
    }
    
    return report

@api_router.get("/reports/coil-packing/{coil_id}")
async def get_coil_packing_report(coil_id: str, current_user: Dict = Depends(get_current_user)):
    """Generate comprehensive coil packing report data by Coil ID"""
    
    # Get the most recent completed work order for this coil
    # Use find() with sort and limit since find_one() doesn't support sort in MS SQL
    work_orders = await db.work_orders.find(
        {"coil_id": coil_id, "packing_status": "COMPLETED"},
        {"_id": 0}
    ).sort("completed_at", -1).limit(1).to_list(1)
    
    if not work_orders:
        raise HTTPException(status_code=404, detail=f"No completed work order found for Coil ID: {coil_id}")
    
    wo = work_orders[0]
    
    work_order_id = wo["id"]
    
    # Get coil data from Coils table (not embedded data which may be incomplete)
    coil = await db.coils.find_one({"coil_id": coil_id}, {"_id": 0})
    if not coil:
        # Fallback to embedded coil data if not found in Coils table
        coil = wo.get("coil", {})
    
    # Get FG label
    fg_label = await db.fg_labels.find_one({"work_order_id": work_order_id}, {"_id": 0})
    
    # Get ALL step executions including superseded for complete audit trail
    # Internal report needs complete history
    step_executions = await db.step_executions.find(
        {"work_order_id": work_order_id},
        {"_id": 0}
    ).sort([("step_number", 1), ("completed_at", 1)]).to_list(None)
    
    # Get ALL scans including superseded for complete audit trail
    scans = await db.scans.find(
        {"work_order_id": work_order_id},
        {"_id": 0}
    ).sort([("step_number", 1), ("timestamp", 1)]).to_list(None)
    
    # Get ALL weights including superseded for complete audit trail
    weights = await db.weights.find(
        {"work_order_id": work_order_id},
        {"_id": 0}
    ).sort([("step_number", 1), "captured_at", 1]).to_list(None)
    
    # Get ALL photos including superseded for complete audit trail
    photos = await db.photos.find(
        {"work_order_id": work_order_id},
        {"_id": 0}
    ).sort([("step_number", 1), ("timestamp", 1)]).to_list(None)
    
    # Get all unique operator IDs and fetch their names
    # Note: StepExecutions table uses 'executed_by' field, not 'operator_id'
    operator_ids = set()
    for step_exec in step_executions:
        # Check both executed_by (MS SQL field) and operator_id (legacy field)
        op_id = step_exec.get("executed_by") or step_exec.get("operator_id")
        if op_id:
            operator_ids.add(op_id)
    
    # Fetch operator details
    operator_map = {}
    if operator_ids:
        users = await db.users.find({"id": {"$in": list(operator_ids)}}, {"_id": 0}).to_list(None)
        for user in users:
            operator_map[user["id"]] = user.get("full_name", user.get("username", "Unknown"))
    
    # Build step-wise summary with complete audit trail
    # Group executions by step number to show all attempts/re-executions
    from collections import defaultdict
    steps_by_number = defaultdict(list)
    for step_exec in step_executions:
        steps_by_number[step_exec["step_number"]].append(step_exec)
    
    step_summary = []
    # Iterate through all 27 steps in sequence
    for step_num in range(1, 28):
        executions = steps_by_number.get(step_num, [])
        
        if not executions:
            # Step not yet executed
            continue
        
        # Process each execution (including superseded ones for audit trail)
        for exec_idx, step_exec in enumerate(executions):
            step_name = step_exec.get("step_name", f"Step {step_num}")
            is_superseded = step_exec.get("is_superseded", False)
            
            # Get scans for this specific execution
            step_scans = [s for s in scans 
                         if s["step_number"] == step_num 
                         and s.get("is_superseded") == is_superseded
                         and abs((datetime.fromisoformat(s["timestamp"].replace('Z', '+00:00')) - 
                                 datetime.fromisoformat(step_exec["completed_at"].replace('Z', '+00:00'))).total_seconds()) < 60]
            
            # Get photos for this specific execution
            step_photos = [p for p in photos 
                          if p["step_number"] == step_num 
                          and p.get("is_superseded") == is_superseded
                          and abs((datetime.fromisoformat(p["timestamp"].replace('Z', '+00:00')) - 
                                  datetime.fromisoformat(step_exec["completed_at"].replace('Z', '+00:00'))).total_seconds()) < 60]
            
            # Get ALL weights for this step to show complete history
            # Weights are matched by timestamp proximity to step execution
            step_weights = []
            if step_num == 4:  # Net weight
                # Get all NET weights and match by timestamp
                for w in weights:
                    if w.get("weight_type") == "NET":
                        # Try to match weight to this execution by timestamp
                        try:
                            weight_time = datetime.fromisoformat(w["captured_at"].replace('Z', '+00:00'))
                            exec_time = datetime.fromisoformat(step_exec["completed_at"].replace('Z', '+00:00'))
                            # If within 2 minutes, consider it part of this execution
                            if abs((weight_time - exec_time).total_seconds()) < 120:
                                step_weights.append(w)
                        except:
                            # If can't parse timestamps, include all with matching superseded status
                            if w.get("is_superseded") == is_superseded:
                                step_weights.append(w)
            elif step_num == 20:  # Gross weight
                # Get all GROSS weights and match by timestamp
                for w in weights:
                    if w.get("weight_type") == "GROSS":
                        try:
                            weight_time = datetime.fromisoformat(w["captured_at"].replace('Z', '+00:00'))
                            exec_time = datetime.fromisoformat(step_exec["completed_at"].replace('Z', '+00:00'))
                            if abs((weight_time - exec_time).total_seconds()) < 120:
                                step_weights.append(w)
                        except:
                            if w.get("is_superseded") == is_superseded:
                                step_weights.append(w)
            
            # Get operator name from map
            # Check both executed_by (MS SQL field) and operator_id (legacy field)
            operator_id = step_exec.get("executed_by") or step_exec.get("operator_id")
            operator_name = operator_map.get(operator_id, step_exec.get("operator_name", "Unknown"))
            
            # Build step data with audit trail indicators
            step_data = {
                "step_number": step_num,
                "step_name": step_name,
                "execution_sequence": exec_idx + 1,  # 1st attempt, 2nd attempt, etc.
                "is_superseded": is_superseded,
                "status": step_exec.get("status"),
                "operator_name": operator_name,
                "operator_id": operator_id,
                "completed_at": step_exec.get("completed_at"),
                "superseded_at": step_exec.get("superseded_at") if is_superseded else None,
                "scans": step_scans,
                "weights": step_weights,
                "photos": step_photos,
                "validation_results": step_exec.get("validation_results"),
                "validation_passed": step_exec.get("validation_passed"),
                "supervisor_override": step_exec.get("supervisor_override"),
                "warnings": step_exec.get("warnings")
            }
            
            step_summary.append(step_data)
    
    # Get packing materials from packing style
    packing_materials = []
    packing_style_code = coil.get("packing_style") or wo.get("packing_style")  # Try coil first, then work order
    if packing_style_code:
        packing_style = await db.packing_styles.find_one({"code": packing_style_code}, {"_id": 0})
        if packing_style:
            materials_value = packing_style.get('materials')
            if materials_value:
                # Handle materials - can be JSON string or NULL
                if isinstance(materials_value, str) and materials_value.strip():
                    try:
                        packing_materials = json.loads(materials_value)
                    except:
                        packing_materials = []
                elif isinstance(materials_value, list):
                    packing_materials = materials_value
    
    # Compile report
    report = {
        "report_id": f"RPT-{coil_id}",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generated_by": current_user.get("name", current_user["sub"]),
        "work_order": {
            "id": wo["id"],
            "coil_id": wo["coil_id"],
            "status": wo["packing_status"],
            "assigned_mpl": wo.get("assigned_mpl"),
            "assigned_station": wo.get("assigned_station"),
            "operator_id": wo.get("operator_id"),
            "started_at": wo.get("started_at"),
            "completed_at": wo.get("completed_at")
        },
        "coil": {
            "coil_id": coil.get("coil_id"),
            "customer": coil.get("customer"),
            "order_number": coil.get("order_number"),
            "thickness": coil.get("thickness"),
            "width": coil.get("width"),
            "diameter": coil.get("diameter"),
            "net_weight": coil.get("net_weight"),
            "gross_weight": coil.get("gross_weight"),
            "packing_style": coil.get("packing_style") or wo.get("packing_style")  # Try coil first, then work order
        },
        "fg_label": fg_label,
        "packing_materials": packing_materials,  # Bill of Packing Materials (BOPM)
        "step_summary": step_summary,
        "total_steps_completed": len(step_executions),
        "total_scans": len(scans),
        "total_photos": len(photos)
    }
    
    return report

@api_router.post("/packing/execute-step")
async def execute_step(step_data: StepExecution, current_user: Dict = Depends(get_current_user)):
    """
    Execute a step in the 27-step packing process with comprehensive validation.
    Supports multi-scan steps, identity chain validation, weight tolerance checks, and supervisor overrides.
    """
    print(f"[DEBUG] ========================================")
    print(f"[DEBUG] execute_step called with step_number: {step_data.step_number}")
    print(f"[DEBUG] step_data: {step_data}")
    print(f"[DEBUG] ========================================")
    
    wo = await db.work_orders.find_one({"id": step_data.work_order_id})
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")
    
    if wo["packing_status"] != "IN_PROGRESS":
        raise HTTPException(status_code=400, detail="Packing not in progress")
    
    # Validate step sequence
    if step_data.step_number != wo["current_step"]:
        raise HTTPException(status_code=400, detail=f"Invalid step. Expected step {wo['current_step']}")
    
    # Check for supervisor override
    has_override = step_data.supervisor_override is not None
    if has_override:
        if not validate_supervisor_pin(step_data.supervisor_override.get("pin", "")):
            raise HTTPException(status_code=403, detail="Invalid supervisor PIN")
    
    # Import regex for barcode parsing
    import re
    
    # Mark old records as superseded (maintains audit trail while preventing duplicates in reports)
    # EXCEPT for photo-only steps (10, 17, 26) where photos are uploaded separately and should persist
    photo_only_steps = [10, 17, 26]
    if step_data.step_number not in photo_only_steps:
        await mark_old_records_as_superseded(step_data.work_order_id, step_data.step_number)
    
    # Response warnings and messages
    warnings = []
    response_data = {}
    
    # ===== STEP 1: Select/Update MPL =====
    if step_data.step_number == 1:
        if "mpl" not in step_data.data or not step_data.data["mpl"]:
            raise HTTPException(status_code=400, detail="MPL selection required")
        
        new_mpl = step_data.data["mpl"]
        old_mpl = wo.get("assigned_mpl")
        
        # Validate MPL exists
        valid_mpls = ["MPL1", "MPL2", "MPL3"]
        if new_mpl not in valid_mpls:
            raise HTTPException(status_code=400, detail=f"Invalid MPL. Must be one of: {', '.join(valid_mpls)}")
        
        # Update work order with new MPL
        if new_mpl != old_mpl:
            # If MPL changed, release old station (if assigned) since it's from wrong MPL
            old_station = wo.get("assigned_station")
            if old_station and old_mpl:
                await db.stations.update_one(
                    {"mpl": old_mpl, "station_code": old_station},
                    {"$set": {
                        "state": "IDLE",
                        "current_work_order_id": None,
                        "current_coil_id": None,
                        "updated_at": datetime.now(timezone.utc).isoformat()
                    }}
                )
                print(f"[INFO] Released station from old MPL: {old_mpl} {old_station}")
                
                # Clear station assignment from work order (will be reassigned in Step 2)
                await db.work_orders.update_one(
                    {"id": step_data.work_order_id},
                    {"$set": {
                        "assigned_mpl": new_mpl,
                        "assigned_station": None,  # Clear old station
                        "updated_at": datetime.now(timezone.utc).isoformat()
                    }}
                )
            else:
                # Just update MPL
                await db.work_orders.update_one(
                    {"id": step_data.work_order_id},
                    {"$set": {
                        "assigned_mpl": new_mpl,
                        "updated_at": datetime.now(timezone.utc).isoformat()
                    }}
                )
            
            # Log MPL change in audit
            await log_audit(
                current_user["sub"],
                "MPL_CHANGE",
                "WORK_ORDER",
                step_data.work_order_id,
                old_value=old_mpl,
                new_value=new_mpl
            )
            
            response_data["message"] = f"MPL changed from {old_mpl} to {new_mpl}"
            warnings.append(f"⚠️ MPL changed from {old_mpl} to {new_mpl}. Previous station released. Please proceed to Step 2 to scan new station barcode.")
        else:
            response_data["message"] = f"MPL confirmed: {new_mpl}"
        
        response_data["assigned_mpl"] = new_mpl
    
    # ===== STEP 2: Scan Station Barcode =====
    elif step_data.step_number == 2:
        if "scan" not in step_data.data:
            raise HTTPException(status_code=400, detail="Station barcode scan required")
        
        station_barcode = step_data.data["scan"].strip()
        
        # Parse station barcode: "MPL3 MPS4" or "MPL3MPS4"
        # Try with space first
        parts = station_barcode.split()
        if len(parts) == 2:
            mpl = parts[0].upper()
            station_code = parts[1].upper()
        else:
            # Try without space: "MPL3MPS4" -> extract "MPL3" and "MPS4"
            import re
            match = re.match(r'(MPL\d+)\s*(MPS\d+)', station_barcode, re.IGNORECASE)
            if match:
                mpl = match.group(1).upper()
                station_code = match.group(2).upper()
            else:
                raise HTTPException(status_code=400, detail=f"Invalid station barcode format. Expected 'MPL# MPS#' (e.g., 'MPL3 MPS4'), got: '{station_barcode}'")
        
        # Validate MPL matches work order's assigned MPL
        if mpl != wo.get("assigned_mpl"):
            raise HTTPException(
                status_code=400,
                detail=f"Station MPL mismatch! Work order is assigned to {wo.get('assigned_mpl')}, but scanned station is {mpl}. Please scan a station from {wo.get('assigned_mpl')}."
            )
        
        # Check if station exists
        station = await db.stations.find_one({"mpl": mpl, "station_code": station_code})
        if not station:
            raise HTTPException(status_code=400, detail=f"Station {mpl} {station_code} not found in database")
        
        # Update work order with station assignment
        old_station = wo.get("assigned_station")
        if station_code != old_station:
            # Release old station if it exists
            if old_station:
                await db.stations.update_one(
                    {"mpl": mpl, "station_code": old_station},
                    {"$set": {
                        "state": "IDLE",
                        "current_work_order_id": None,
                        "current_coil_id": None,
                        "updated_at": datetime.now(timezone.utc).isoformat()
                    }}
                )
                print(f"[INFO] Released old station: {mpl} {old_station}")
            
            # Lock new station
            await db.stations.update_one(
                {"mpl": mpl, "station_code": station_code},
                {"$set": {
                    "state": "OCCUPIED",
                    "current_work_order_id": step_data.work_order_id,
                    "current_coil_id": wo.get("coil_id"),
                    "updated_at": datetime.now(timezone.utc).isoformat()
                }}
            )
            print(f"[INFO] Locked new station: {mpl} {station_code}")
            
            # Update work order
            await db.work_orders.update_one(
                {"id": step_data.work_order_id},
                {"$set": {
                    "assigned_station": station_code,
                    "updated_at": datetime.now(timezone.utc).isoformat()
                }}
            )
            
            # Log station change
            await log_audit(
                current_user["sub"],
                "STATION_CHANGE",
                "WORK_ORDER",
                step_data.work_order_id,
                old_value={"mpl": mpl, "station": old_station},
                new_value={"mpl": mpl, "station": station_code}
            )
            
            response_data["message"] = f"Station changed from {mpl} {old_station} to {mpl} {station_code}"
            warnings.append(f"⚠️ Station changed from {old_station} to {station_code}")
        else:
            # Confirm station is locked (in case it was released)
            await db.stations.update_one(
                {"mpl": mpl, "station_code": station_code},
                {"$set": {
                    "state": "OCCUPIED",
                    "current_work_order_id": step_data.work_order_id,
                    "current_coil_id": wo.get("coil_id"),
                    "updated_at": datetime.now(timezone.utc).isoformat()
                }}
            )
            response_data["message"] = f"Station confirmed: {mpl} {station_code}"
        
        # Store the scan
        scan_doc = {
            "id": str(uuid.uuid4()),
            "work_order_id": step_data.work_order_id,
            "step_number": 2,
            "scan_type": "STATION",
            "barcode": station_barcode,
            "operator_id": wo["operator_id"],
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        await db.scans.insert_one(scan_doc)
        
        response_data["station_barcode"] = station_barcode
        response_data["assigned_mpl"] = mpl
        response_data["assigned_station"] = station_code
    
    # ===== STEP 3: Identify Coil BEFORE Net Weighing =====
    elif step_data.step_number == 3:
        if "scan" not in step_data.data:
            raise HTTPException(status_code=400, detail="Coil barcode scan required")
        
        barcode = step_data.data["scan"]
        # Parse barcode: "24AC40002 3.6X1250X1500 23.6"
        pattern = r'^(\S+)\s+([\d.]+)X([\d.]+)X([\d.]+)\s+([\d.]+)$'
        match = re.match(pattern, barcode)
        
        if not match:
            raise HTTPException(status_code=400, detail="Invalid coil barcode format. Expected: CoilID ThicknessXWidthXDiameter Weight")
        
        scanned_coil_id = match.group(1)
        scanned_thickness = float(match.group(2))
        scanned_width = float(match.group(3))
        scanned_diameter = float(match.group(4))
        scanned_weight = float(match.group(5))
        
        # Check barcode uniqueness (plant-wide, 2-day retention, exclude current work order)
        is_unique = await check_barcode_uniqueness(scanned_coil_id, "COIL", step_data.work_order_id)
        if not is_unique and not has_override:
            raise HTTPException(
                status_code=400, 
                detail=f"🚨 BARCODE DUPLICATE DETECTED\n\nCoil barcode '{scanned_coil_id}' was used within the last 2 days.\n\nThis may indicate:\n1. Coil already packed\n2. Barcode reuse\n3. Session not properly closed\n\nSupervisor override required to proceed."
            )
        
        # Check if coil exists in database
        existing_coil = await db.coils.find_one({"coil_id": scanned_coil_id})
        if not existing_coil:
            raise HTTPException(status_code=404, detail=f"Coil {scanned_coil_id} not found in system")
        
        # Validate barcode parameters match database (with tolerances)
        validation_errors = []
        thickness_tolerance = 0.1  # ±0.1mm
        width_tolerance = 2.0      # ±2mm
        diameter_tolerance = 15.0  # ±15mm
        weight_tolerance = 0.5     # ±0.5t (warning only)
        
        # Convert Decimal to float for comparison (MS SQL returns Decimal types)
        db_thickness = float(existing_coil["thickness"])
        db_width = float(existing_coil["width"])
        db_diameter = float(existing_coil["diameter"])
        db_net_weight = float(existing_coil["net_weight"])
        
        thickness_diff = abs(scanned_thickness - db_thickness)
        width_diff = abs(scanned_width - db_width)
        diameter_diff = abs(scanned_diameter - db_diameter)
        
        if thickness_diff > thickness_tolerance:
            validation_errors.append(f"❌ THICKNESS: Barcode={scanned_thickness}mm vs DB={db_thickness}mm")
        if width_diff > width_tolerance:
            validation_errors.append(f"❌ WIDTH: Barcode={scanned_width}mm vs DB={db_width}mm")
        if diameter_diff > diameter_tolerance:
            validation_errors.append(f"❌ DIAMETER: Barcode={scanned_diameter}mm vs DB={db_diameter}mm")
        
        if validation_errors and not has_override:
            raise HTTPException(
                status_code=400,
                detail=f"🚨 COIL DATA MISMATCH for {scanned_coil_id}\n\n" + "\n".join(validation_errors) + 
                       "\n\nVerify physical barcode or contact supervisor."
            )
        
        # Weight warning (non-blocking)
        net_weight_diff = abs(scanned_weight - db_net_weight)
        if net_weight_diff > weight_tolerance:
            warnings.append(f"⚠️ Weight difference: Barcode={scanned_weight}t vs DB={db_net_weight}t (Δ{net_weight_diff:.2f}t)")
        
        # CRITICAL CHECK: Ensure coil is not already being packed at another station (plant-wide)
        active_packing = await db.work_orders.find_one({
            "coil_id": scanned_coil_id,
            "packing_status": "IN_PROGRESS",
            "id": {"$ne": step_data.work_order_id}
        })
        
        if active_packing:
            raise HTTPException(
                status_code=409,  # Conflict
                detail=f"🚨 COIL ALREADY IN PROGRESS\n\n"
                       f"Coil {scanned_coil_id} is currently being packed at:\n"
                       f"Station: {active_packing.get('assigned_mpl')}-{active_packing.get('assigned_station')}\n"
                       f"Step: {active_packing.get('current_step')}/27\n\n"
                       f"A coil can only be packed at one station at a time.\n"
                       f"Please complete or abort the existing packing session first."
            )
        
        # For direct start mode: assign coil now (skip work order list check)
        if wo.get("coil_id") == "PENDING":
            existing_wo = await db.work_orders.find_one({
                "coil_id": scanned_coil_id,
                "packing_status": {"$in": ["IN_PROGRESS", "COMPLETED"]},
                "id": {"$ne": step_data.work_order_id}
            })
            if existing_wo:
                raise HTTPException(status_code=400, detail=f"Coil {scanned_coil_id} already being packed")
            
            # Update work order with coil_id only (MS SQL doesn't support embedded documents)
            await db.work_orders.update_one(
                {"id": step_data.work_order_id},
                {"$set": {"coil_id": scanned_coil_id, "updated_at": datetime.now(timezone.utc).isoformat()}}
            )
            await db.stations.update_one(
                {"current_work_order_id": step_data.work_order_id},
                {"$set": {"current_coil_id": scanned_coil_id, "updated_at": datetime.now(timezone.utc).isoformat()}}
            )
            wo = await db.work_orders.find_one({"id": step_data.work_order_id})
        else:
            # Regular mode: Check coil status (must be in work order list)
            coil_work_order = await db.work_orders.find_one({
                "coil_id": scanned_coil_id,
                "packing_status": {"$in": ["NOT_STARTED", "PAUSED", "IN_PROGRESS"]}
            })
            
            if not coil_work_order:
                raise HTTPException(status_code=403, detail=f"Coil {scanned_coil_id} not in work order list")
            
            # Validate scanned matches assigned
            if scanned_coil_id != wo["coil_id"]:
                raise HTTPException(status_code=400, detail=f"Scanned coil {scanned_coil_id} ≠ assigned {wo['coil_id']}")
        
        # Store coil barcode scan
        scan_doc = {
            "id": str(uuid.uuid4()),
            "work_order_id": step_data.work_order_id,
            "step_number": 3,
            "scan_type": "COIL",
            "barcode": barcode,
            "operator_id": wo["operator_id"],
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        await db.scans.insert_one(scan_doc)
    
    # ===== STEP 4: Take Bare (Net) Weight =====
    elif step_data.step_number == 4:
        if "weight" not in step_data.data:
            raise HTTPException(status_code=400, detail="Net weight required")
        
        if "weighing_station" not in step_data.data or not step_data.data["weighing_station"]:
            raise HTTPException(status_code=400, detail="Weighing station is required. Please select a weighing station.")
        
        net_weight = step_data.data["weight"]
        weighing_station = step_data.data["weighing_station"]
        
        if net_weight <= 0:
            raise HTTPException(status_code=400, detail="Net weight must be > 0")
        
        # Store weight record (MS SQL schema: id, work_order_id, weight_type, weight_value, weighing_station, captured_at, operator_id)
        weight_doc = {
            "id": str(uuid.uuid4()),
            "work_order_id": step_data.work_order_id,
            "weight_type": "NET",
            "weight_value": net_weight,
            "weighing_station": weighing_station,  # NEW: Track which station was used for weighing
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "operator_id": current_user["sub"]  # Use authenticated user
        }
        await db.weights.insert_one(weight_doc)
        
        # Update coil net_weight atomically
        await db.coils.update_one(
            {"coil_id": wo["coil_id"]},
            {"$set": {"net_weight": net_weight, "updated_at": datetime.now(timezone.utc).isoformat()}}
        )
        
        # Store weighing station in response for display
        response_data["weighing_station"] = weighing_station
        response_data["net_weight"] = net_weight
        
        # Note: For MS SQL, work orders only store coil_id (relational foreign key)
        # Coil data is retrieved via JOIN when needed, not embedded in work_order
    
    # ===== STEP 5-7: Manual operations (no validation) =====
    elif step_data.step_number in [5, 6, 7]:
        pass  # Acknowledgment steps, no additional logic
    
    # ===== STEP 8: Link Coil ↔ Station Using 3 Barcodes (TRI-SCAN) =====
    elif step_data.step_number == 8:
        # Multi-scan step: expect 3 scans (ID on board, Station, OD on coil)
        if "scans" not in step_data.data:
            raise HTTPException(status_code=400, detail="Multi-scan required: ID on board + Station + OD on coil")
        
        scans = step_data.data["scans"]
        if len(scans) != 3:
            raise HTTPException(status_code=400, detail=f"Expected 3 scans, got {len(scans)}")
        
        # Extract scan barcodes
        id_scan = next((s for s in scans if s.get("type") == "ID"), None)
        station_scan = next((s for s in scans if s.get("type") == "STATION"), None)
        od_scan = next((s for s in scans if s.get("type") == "OD"), None)
        
        if not all([id_scan, station_scan, od_scan]):
            raise HTTPException(status_code=400, detail="Missing required scan types: ID, STATION, OD")
        
        # Parse coil IDs from ID and OD barcodes
        pattern = r'^(\S+)\s+'
        id_match = re.match(pattern, id_scan["barcode"])
        od_match = re.match(pattern, od_scan["barcode"])
        
        if not id_match or not od_match:
            raise HTTPException(status_code=400, detail="Invalid barcode format in ID or OD scan")
        
        id_coil_id = id_match.group(1)
        od_coil_id = od_match.group(1)
        
        # VALIDATE: ID on board == OD on coil (both same coil)
        if id_coil_id != od_coil_id:
            raise HTTPException(
                status_code=400,
                detail=f"🚨 ID/OD MISMATCH\n\nID on board: {id_coil_id}\nOD on coil: {od_coil_id}\n\nBoth must be from the same coil."
            )
        
        # VALIDATE: Both match Step 3 coil_id (identity chain)
        identity_check = await validate_identity_chain(step_data.work_order_id, od_coil_id, 8)
        if not identity_check["valid"] and not has_override:
            raise HTTPException(
                status_code=400,
                detail=f"🚨 IDENTITY CHAIN BROKEN\n\nStep 3 Coil: {identity_check.get('step3_coil_id')}\nStep 8 Scans: {od_coil_id}\n\n{identity_check['error_message']}"
            )
        
        # CHECK: Station barcode change detection (allow but warn)
        step2_scan = await db.scans.find_one({
            "work_order_id": step_data.work_order_id,
            "step_number": 2,
            "scan_type": "STATION"
        })
        
        station_change_detected = False
        station_change_message = ""
        
        if step2_scan:
            if station_scan["barcode"] != step2_scan["barcode"]:
                station_change_detected = True
                station_change_message = f"⚠️ STATION CHANGE DETECTED\n\n" \
                                       f"Original Station (Step 2): {step2_scan['barcode']}\n" \
                                       f"New Station (Step 8): {station_scan['barcode']}\n\n" \
                                       f"✅ Station will be reassigned in Step 9 validation.\n" \
                                       f"The old station will be released and the new station will be locked."
                
                # Add warning to response (will be shown to user as info)
                warnings.append(station_change_message)
        
        # CHECK: Current assigned station lock status (informational only if station changed)
        if not station_change_detected:
            # Only validate lock if station hasn't changed
            station = await db.stations.find_one({
                "mpl": wo.get("assigned_mpl"),
                "station_code": wo.get("assigned_station")
            })
            
            if not station or station.get("current_work_order_id") != step_data.work_order_id:
                raise HTTPException(
                    status_code=400,
                    detail=f"🚨 STATION NOT LOCKED\n\nStation {wo.get('assigned_mpl')}-{wo.get('assigned_station')} is not locked to this session.\n\nConflicting session detected."
                )
        else:
            # Station changed - skip lock validation, will be handled in Step 9
            pass
        
        # Delete any existing scans for Step 8 to prevent duplicates
        await db.scans.delete_many({
            "work_order_id": step_data.work_order_id,
            "step_number": 8
        })
        
        # Store all 3 scans
        for scan in scans:
            scan_doc = {
                "id": str(uuid.uuid4()),
                "work_order_id": step_data.work_order_id,
                "step_number": 8,
                "scan_type": scan["type"],
                "barcode": scan["barcode"],
                "operator_id": wo["operator_id"],
                "timestamp": datetime.now(timezone.utc).isoformat()
            }
            await db.scans.insert_one(scan_doc)
    
    # ===== STEP 9: System Validation of Labels & Link =====
    elif step_data.step_number == 9:
        # System validation step - comprehensive checks
        validation_results = []
        all_passed = True
        
        # Check 1: Step 2 Station scan
        step2_scan = await db.scans.find_one({"work_order_id": step_data.work_order_id, "step_number": 2})
        station_ok = step2_scan is not None
        all_passed = all_passed and station_ok
        validation_results.append({
            "check": "Step 2: Station Barcode Scanned",
            "passed": station_ok,
            "message": f"Station: {step2_scan['barcode']}" if step2_scan else "Not scanned"
        })
        
        # Check 2: Step 3 Coil identity scan
        step3_scan = await db.scans.find_one({"work_order_id": step_data.work_order_id, "step_number": 3})
        coil_identity_ok = step3_scan is not None
        all_passed = all_passed and coil_identity_ok
        validation_results.append({
            "check": "Step 3: Coil Identity Binding",
            "passed": coil_identity_ok,
            "message": f"Coil: {wo['coil_id']}" if step3_scan else "Not scanned"
        })
        
        # Check 3: Step 4 Net weight captured
        net_weight = await db.weights.find_one({"work_order_id": step_data.work_order_id, "weight_type": "NET"})
        weight_ok = net_weight is not None and net_weight['weight_value'] > 0
        all_passed = all_passed and weight_ok
        validation_results.append({
            "check": "Step 4: Net Weight Captured",
            "passed": weight_ok,
            "message": f"{net_weight['weight_value']}t" if net_weight else "Not captured"
        })
        
        # Check 4: Step 8 Tri-scan complete (ID + Station + OD)
        step8_scans_raw = await db.scans.find({
            "work_order_id": step_data.work_order_id, 
            "step_number": 8
        }, {"_id": 0}).to_list(None)
        
        # Get unique scan types (in case of duplicates from redo)
        step8_scans = []
        seen_types = set()
        for scan in step8_scans_raw:
            if scan["scan_type"] not in seen_types:
                step8_scans.append(scan)
                seen_types.add(scan["scan_type"])
        
        tri_scan_ok = len(step8_scans) >= 3  # At least 3 unique types
        all_passed = all_passed and tri_scan_ok
        validation_results.append({
            "check": "Step 8: Tri-Scan Complete (ID + Station + OD)",
            "passed": tri_scan_ok,
            "message": f"{len(step8_scans)}/3 unique scan types ({len(step8_scans_raw)} total scans)" if len(step8_scans) < 3 else "Complete"
        })
        
        # Check 5: Label types correct in Step 8
        if tri_scan_ok:
            scan_types = sorted([s["scan_type"] for s in step8_scans])
            expected_types = sorted(["ID", "STATION", "OD"])
            label_types_ok = scan_types == expected_types
            all_passed = all_passed and label_types_ok
            validation_results.append({
                "check": "Step 8: Label Types Correct",
                "passed": label_types_ok,
                "message": f"Found: {', '.join(scan_types)}" if label_types_ok else f"Expected: {', '.join(expected_types)}, Found: {', '.join(scan_types)}"
            })
        else:
            all_passed = False
            validation_results.append({
                "check": "Step 8: Label Types Correct",
                "passed": False,
                "message": "Tri-scan incomplete"
            })
        
        # Check 6: ID == OD Exact Match (both barcodes must be identical)
        id_od_exact_match = False
        if tri_scan_ok:
            step8_od = await db.scans.find_one({"work_order_id": step_data.work_order_id, "step_number": 8, "scan_type": "OD"})
            step8_id = await db.scans.find_one({"work_order_id": step_data.work_order_id, "step_number": 8, "scan_type": "ID"})
            
            if step8_od and step8_id:
                # Exact barcode match (not just coil ID)
                id_od_exact_match = step8_id["barcode"] == step8_od["barcode"]
                all_passed = all_passed and id_od_exact_match
                validation_results.append({
                    "check": "Step 8: ID Barcode == OD Barcode (Exact Match)",
                    "passed": id_od_exact_match,
                    "message": f"ID and OD barcodes match: {step8_id['barcode']}" if id_od_exact_match else f"Mismatch: ID='{step8_id['barcode'][:30]}...' vs OD='{step8_od['barcode'][:30]}...'"
                })
            else:
                all_passed = False
                validation_results.append({
                    "check": "Step 8: ID Barcode == OD Barcode (Exact Match)",
                    "passed": False,
                    "message": "Step 8 ID or OD scan not found"
                })
        else:
            all_passed = False
            validation_results.append({
                "check": "Step 8: ID Barcode == OD Barcode (Exact Match)",
                "passed": False,
                "message": "Tri-scan incomplete"
            })
        
        # Check 7: Station Assignment & Reassignment (Flexible)
        station_reassignment_performed = False
        reassignment_message = ""
        
        if station_ok and tri_scan_ok:
            step8_station = await db.scans.find_one({"work_order_id": step_data.work_order_id, "step_number": 8, "scan_type": "STATION"})
            
            if step8_station and step2_scan:
                step2_station = step2_scan["barcode"]  # e.g., "MPL1 MPS1"
                step8_station_barcode = step8_station["barcode"]  # e.g., "MPL2 MPS5"
                
                # Check if operator scanned a different station in Step 8
                if step2_station != step8_station_barcode:
                    # REASSIGNMENT LOGIC: Allow operator to change station before actual packing starts
                    # Parse new station barcode (format: "MPL2 MPS5")
                    parts = step8_station_barcode.split()
                    if len(parts) == 2:
                        new_mpl = parts[0]
                        new_station_code = parts[1]
                        
                        # Verify new station exists and is available
                        new_station = await db.stations.find_one({
                            "mpl": new_mpl,
                            "station_code": new_station_code
                        })
                        
                        if new_station:
                            # Check if new station is IDLE or already occupied by this work order
                            if new_station.get("state") == "IDLE" or new_station.get("current_work_order_id") == step_data.work_order_id:
                                # Release old station (from Step 2)
                                old_parts = step2_station.split()
                                if len(old_parts) == 2:
                                    old_mpl = old_parts[0]
                                    old_station_code = old_parts[1]
                                    
                                    await db.stations.update_one(
                                        {"mpl": old_mpl, "station_code": old_station_code},
                                        {"$set": {
                                            "state": "IDLE",
                                            "current_work_order_id": None,
                                            "current_coil_id": None,
                                            "updated_at": datetime.now(timezone.utc).isoformat()
                                        }}
                                    )
                                
                                # Lock new station
                                await db.stations.update_one(
                                    {"mpl": new_mpl, "station_code": new_station_code},
                                    {"$set": {
                                        "state": "OCCUPIED",
                                        "current_work_order_id": step_data.work_order_id,
                                        "current_coil_id": wo.get("coil_id"),
                                        "updated_at": datetime.now(timezone.utc).isoformat()
                                    }}
                                )
                                
                                # Update work order with new MPL and MPS assignment
                                await db.work_orders.update_one(
                                    {"id": step_data.work_order_id},
                                    {"$set": {
                                        "assigned_mpl": new_mpl,
                                        "assigned_station": new_station_code,
                                        "updated_at": datetime.now(timezone.utc).isoformat()
                                    }}
                                )
                                
                                # Refresh work order data
                                wo = await db.work_orders.find_one({"id": step_data.work_order_id})
                                
                                # Update Step 2 scan to reflect new station
                                await db.scans.update_one(
                                    {"work_order_id": step_data.work_order_id, "step_number": 2},
                                    {"$set": {"barcode": step8_station_barcode}}
                                )
                                
                                # Log station reassignment in audit
                                await log_audit(
                                    current_user["sub"], 
                                    "STATION_REASSIGNMENT", 
                                    "WORK_ORDER", 
                                    step_data.work_order_id,
                                    old_value={"mpl": old_mpl, "station": old_station_code},
                                    new_value={"mpl": new_mpl, "station": new_station_code}
                                )
                                
                                station_reassignment_performed = True
                                reassignment_message = f"Station reassigned: {step2_station} → {step8_station_barcode}"
                                
                                # Station is now consistent after reassignment
                                validation_results.append({
                                    "check": "Station Assignment (Flexible Reassignment)",
                                    "passed": True,
                                    "message": f"✅ {reassignment_message} (Old station released, new station locked)"
                                })
                            else:
                                # New station is occupied by another work order
                                all_passed = False
                                validation_results.append({
                                    "check": "Station Assignment (Flexible Reassignment)",
                                    "passed": False,
                                    "message": f"❌ Cannot reassign: New station {step8_station_barcode} is occupied by another work order"
                                })
                        else:
                            all_passed = False
                            validation_results.append({
                                "check": "Station Assignment (Flexible Reassignment)",
                                "passed": False,
                                "message": f"❌ Station {step8_station_barcode} not found in system"
                            })
                    else:
                        all_passed = False
                        validation_results.append({
                            "check": "Station Assignment (Flexible Reassignment)",
                            "passed": False,
                            "message": f"❌ Invalid station barcode format: {step8_station_barcode}"
                        })
                else:
                    # Station consistent - no reassignment needed
                    validation_results.append({
                        "check": "Station Assignment (Flexible Reassignment)",
                        "passed": True,
                        "message": f"Station consistent: {step2_station}"
                    })
            else:
                all_passed = False
                validation_results.append({
                    "check": "Station Assignment (Flexible Reassignment)",
                    "passed": False,
                    "message": "Step 2 or Step 8 station scan not found"
                })
        else:
            all_passed = False
            validation_results.append({
                "check": "Station Assignment (Flexible Reassignment)",
                "passed": False,
                "message": "Prerequisites missing (Step 2 or Step 8 scan incomplete)"
            })
        
        # Check 9: Identity Chain: Step 3 → Step 8 (Coil ID consistency)
        if step3_scan and tri_scan_ok and id_od_exact_match:
            step8_id = await db.scans.find_one({"work_order_id": step_data.work_order_id, "step_number": 8, "scan_type": "ID"})
            
            if step8_id:
                identity_check = await validate_identity_chain(step_data.work_order_id, step8_id["barcode"], 9)
                identity_chain_ok = identity_check["valid"]
                all_passed = all_passed and identity_chain_ok
                validation_results.append({
                    "check": "Identity Chain: Step 3 → Step 8 (Coil ID Consistency)",
                    "passed": identity_chain_ok,
                    "message": f"Coil {wo['coil_id']} consistent from Step 3 to Step 8" if identity_chain_ok else "Coil ID mismatch between Step 3 and Step 8"
                })
            else:
                all_passed = False
                validation_results.append({
                    "check": "Identity Chain: Step 3 → Step 8 (Coil ID Consistency)",
                    "passed": False,
                    "message": "Step 8 ID scan not found"
                })
        else:
            all_passed = False
            validation_results.append({
                "check": "Identity Chain: Step 3 → Step 8 (Coil ID Consistency)",
                "passed": False,
                "message": "Prerequisites missing (Step 3, Step 8, or ID==OD check failed)"
            })
        
        # Check 10: Barcode uniqueness (plant-wide) - Check only COIL ID, not full barcodes
        if step3_scan:
            # Extract coil ID from scanned barcodes and check if it's being packed elsewhere
            all_unique = True
            duplicate_info = []
            
            # Extract coil ID from Step 3 barcode (format: "CoilID ThicknessXWidthXDiameter Weight")
            coil_id = wo.get("coil_id")
            
            if coil_id:
                # Check if this coil ID is being used in ANY OTHER work order (not this one)
                # Explicitly exclude current work order to avoid false positive
                other_active_wo = await db.work_orders.find_one({
                    "coil_id": coil_id,
                    "packing_status": {"$in": ["IN_PROGRESS", "PAUSED"]},
                    "id": {"$ne": step_data.work_order_id}  # Critical: exclude current WO
                })
                
                if other_active_wo:
                    all_unique = False
                    other_wo_id = other_active_wo.get('id', 'unknown')
                    duplicate_info.append(f"Coil {coil_id} in use at {other_active_wo.get('assigned_mpl')}-{other_active_wo.get('assigned_station')} (WO: {other_wo_id[:8]}...)")
            
            uniqueness_ok = all_unique
            all_passed = all_passed and uniqueness_ok
            validation_results.append({
                "check": "Barcode Uniqueness (Plant-Wide)",
                "passed": uniqueness_ok,
                "message": "Coil not in use elsewhere" if uniqueness_ok else f"Duplicate work order found: {', '.join(duplicate_info)}"
            })
        else:
            # Skip uniqueness check if prerequisites not met
            pass
        
        # Check 11: Coil NOT previously FG-labeled
        existing_fg = await db.work_orders.find_one({
            "coil_id": wo.get("coil_id"),
            "fg_code": {"$exists": True, "$ne": None},
            "packing_status": "COMPLETED",
            "id": {"$ne": step_data.work_order_id}
        })
        
        not_fg_labeled = existing_fg is None
        all_passed = all_passed and not_fg_labeled
        validation_results.append({
            "check": "Coil NOT Previously FG-Labeled",
            "passed": not_fg_labeled,
            "message": f"Coil {wo.get('coil_id')} is fresh (no prior FG)" if not_fg_labeled else f"⚠️ Coil already has FG code: {existing_fg.get('fg_code')}"
        })
        
        # Check 12: MPL & Station Linked to Coil
        mpl_ok = wo.get("assigned_mpl") is not None and wo.get("assigned_station") is not None
        all_passed = all_passed and mpl_ok
        validation_results.append({
            "check": "MPL & Station Linked to Coil",
            "passed": mpl_ok,
            "message": f"{wo.get('assigned_mpl')}-{wo.get('assigned_station')} linked to Coil {wo.get('coil_id')}" if mpl_ok else "Not linked"
        })
        
        # Check 13: Station lock active
        station_ok = False
        if mpl_ok:
            station = await db.stations.find_one({
                "mpl": wo.get("assigned_mpl"),
                "station_code": wo.get("assigned_station")
            })
            station_ok = station and station.get("current_work_order_id") == step_data.work_order_id and station.get("current_coil_id") == wo.get("coil_id")
            all_passed = all_passed and station_ok
            validation_results.append({
                "check": "Station Lock Active with Correct Coil",
                "passed": station_ok,
                "message": f"{wo.get('assigned_mpl')}-{wo.get('assigned_station')} locked to {wo.get('coil_id')}" if station_ok else "Not locked or wrong coil"
            })
        
        response_data["validation_results"] = validation_results
        response_data["validation_passed"] = all_passed
        
        if not all_passed and not has_override:
            failed_checks = [v["check"] for v in validation_results if not v["passed"]]
            raise HTTPException(
                status_code=400, 
                detail=f"❌ Step 9 Validation Failed\n\n{len(failed_checks)} check(s) failed:\n" + "\n".join(f"• {c}" for c in failed_checks) + "\n\nPlease review and correct before proceeding."
            )
    
    # ===== STEP 14: Manual data entry with validation =====
    elif step_data.step_number == 14:
        print(f"[DEBUG] ====== STEP 14 ENTERED ======")
        print(f"[DEBUG] step_data.data = {step_data.data}")
        
        # Manual data entry: coil_no, thickness, width
        if "manual_data" not in step_data.data:
            raise HTTPException(status_code=400, detail="Manual coil data required")
        
        manual_data = step_data.data["manual_data"]
        print(f"[DEBUG] manual_data = {manual_data}")
        
        # Get the scanned barcode from Step 3 to compare against
        step3_scan = await db.scans.find_one({"work_order_id": step_data.work_order_id, "step_number": 3})
        if not step3_scan:
            raise HTTPException(status_code=400, detail="Step 3 scan not found. Cannot validate manual entry.")
        
        # Parse Step 3 barcode to get the values that were scanned
        # Format: "24AC40001 3.6X1250X1500 23.6"
        barcode = step3_scan["barcode"]
        pattern = r'^(\S+)\s+([\d.]+)X([\d.]+)X([\d.]+)\s+([\d.]+)$'
        match = re.match(pattern, barcode)
        
        if not match:
            raise HTTPException(status_code=400, detail="Cannot parse Step 3 barcode for validation")
        
        scanned_coil_id = match.group(1)
        scanned_thickness = float(match.group(2))
        scanned_width = float(match.group(3))
        
        print(f"[DEBUG] Scanned values from Step 3 - coil_id: {scanned_coil_id}, thickness: {scanned_thickness}, width: {scanned_width}")
        
        validation_errors = []
        
        # Validate Coil Number (case-insensitive) - compare with scanned value
        entered_coil_no = manual_data.get("coilNo", "").strip()
        
        # Debug logging
        print(f"[DEBUG] Coil Number - Entered: '{entered_coil_no}', Scanned in Step 3: '{scanned_coil_id}'")
        logger.info(f"Step 14 Coil Number Validation - Entered: '{entered_coil_no}' (upper: '{entered_coil_no.upper()}'), Actual: '{scanned_coil_id}' (upper: '{scanned_coil_id.upper()}'), Match: {entered_coil_no.upper() == scanned_coil_id.upper()}")
        
        if entered_coil_no.upper() != scanned_coil_id.upper():
            validation_errors.append(
                f"❌ COIL NUMBER MISMATCH\n"
                f"   Entered: {entered_coil_no}\n"
                f"   Scanned in Step 3: {scanned_coil_id}"
            )
        
        # Validate Thickness (exact match required) - compare with scanned value
        try:
            entered_thickness = float(manual_data.get("thickness", 0))
            
            # Debug logging
            print(f"[DEBUG] Thickness - Entered: {entered_thickness}, Scanned in Step 3: {scanned_thickness}, Match: {entered_thickness == scanned_thickness}")
            logger.info(f"Step 14 Thickness Validation - Entered: {entered_thickness} (type: {type(entered_thickness)}), Scanned: {scanned_thickness} (type: {type(scanned_thickness)}), Match: {entered_thickness == scanned_thickness}")
            
            if entered_thickness != scanned_thickness:
                validation_errors.append(
                    f"❌ THICKNESS MISMATCH\n"
                    f"   Entered: {entered_thickness}mm\n"
                    f"   Scanned in Step 3: {scanned_thickness}mm"
                )
        except (ValueError, TypeError) as e:
            print(f"[DEBUG] Step 14 Thickness Validation Error: {e}")
            logger.error(f"Step 14 Thickness Validation Error: {e}")
            validation_errors.append("❌ THICKNESS: Invalid number format")
        
        # Validate Width (exact match required) - compare with scanned value
        try:
            entered_width = float(manual_data.get("width", 0))
            
            # Debug logging
            print(f"[DEBUG] Width - Entered: {entered_width}, Scanned in Step 3: {scanned_width}, Match: {entered_width == scanned_width}")
            logger.info(f"Step 14 Width Validation - Entered: {entered_width} (type: {type(entered_width)}), Scanned: {scanned_width} (type: {type(entered_width)}), Match: {entered_width == scanned_width}")
            
            if entered_width != scanned_width:
                validation_errors.append(
                    f"❌ WIDTH MISMATCH\n"
                    f"   Entered: {entered_width}mm\n"
                    f"   Scanned in Step 3: {scanned_width}mm"
                )
        except (ValueError, TypeError) as e:
            print(f"[DEBUG] Step 14 Width Validation Error: {e}")
            logger.error(f"Step 14 Width Validation Error: {e}")
            validation_errors.append("❌ WIDTH: Invalid number format")
        
        # If validation errors exist and no supervisor override, block progression
        print(f"[DEBUG] Step 14 Validation Summary - Errors: {len(validation_errors)}, Has Override: {has_override}, Validation Errors: {validation_errors}")
        logger.info(f"Step 14 Validation Summary - Errors: {len(validation_errors)}, Has Override: {has_override}, Validation Errors: {validation_errors}")
        
        if validation_errors and not has_override:
            error_message = (
                "🚨 MANUAL ENTRY VALIDATION FAILED\n\n"
                "The details you entered DO NOT MATCH the coil scanned in Step 3.\n\n"
                f"📋 Step 3 Barcode Scanned: {barcode}\n"
                f"Format: CoilID ThicknessXWidthXDiameter Weight\n"
                f"        {scanned_coil_id} {scanned_thickness}X{scanned_width}X{match.group(4)} {match.group(5)}\n\n"
                + "\n\n".join(validation_errors) +
                "\n\n⚠️ ACTION REQUIRED:\n"
                "Please cross-check what you wrote on the Metal Jacket manually.\n"
                "Note: Width is the MIDDLE value in the barcode (ThicknessXWidthXDiameter)."
            )
            raise HTTPException(status_code=400, detail=error_message)
        
        # Store manual entry (validated or overridden)
        response_data["manual_entry"] = manual_data
        response_data["validation_status"] = {
            "coil_number_match": entered_coil_no.upper() == scanned_coil_id.upper(),
            "thickness_match": entered_thickness == scanned_thickness if 'entered_thickness' in locals() and 'scanned_thickness' in locals() else False,
            "width_match": entered_width == scanned_width if 'entered_width' in locals() and 'scanned_width' in locals() else False
        }
    
    # ===== STEP 15: Scan Metal Jacket Sticker + Coil OD (DUO-SCAN) =====
    elif step_data.step_number == 15:
        if "scans" not in step_data.data:
            raise HTTPException(status_code=400, detail="Multi-scan required: Jacket + OD")
        
        scans = step_data.data["scans"]
        if len(scans) != 2:
            raise HTTPException(status_code=400, detail=f"Expected 2 scans, got {len(scans)}")
        
        jacket_scan = next((s for s in scans if s.get("type") == "JACKET"), None)
        od_scan = next((s for s in scans if s.get("type") == "OD"), None)
        
        if not all([jacket_scan, od_scan]):
            raise HTTPException(status_code=400, detail="Missing JACKET or OD scan")
        
        # Get the full barcodes
        jacket_barcode = jacket_scan["barcode"].strip()
        od_barcode = od_scan["barcode"].strip()
        
        # Parse coil IDs from both barcodes
        # Format: "24AC40001 3.6X1250X1500 23.6" or just "24AC40001"
        pattern = r'^(\S+)'
        jacket_match = re.match(pattern, jacket_barcode)
        od_match = re.match(pattern, od_barcode)
        
        jacket_coil_id = jacket_match.group(1) if jacket_match else jacket_barcode
        od_coil_id = od_match.group(1) if od_match else od_barcode
        
        print(f"[DEBUG] Step 15 - Jacket barcode: '{jacket_barcode}', OD barcode: '{od_barcode}'")
        print(f"[DEBUG] Step 15 - Jacket coil ID: {jacket_coil_id}, OD coil ID: {od_coil_id}")
        
        # VALIDATE: Jacket coil ID == OD coil ID
        if jacket_coil_id != od_coil_id:
            raise HTTPException(
                status_code=400,
                detail=f"🚨 JACKET/OD MISMATCH\n\nJacket Coil ID: {jacket_coil_id}\nOD Coil ID: {od_coil_id}\n\nBoth must be from the same coil."
            )
        
        # VALIDATE: If both have full barcodes, they must match EXACTLY
        # Full barcode format: "COILID ThicknessXWidthXDiameter Weight" (case-insensitive X)
        full_barcode_pattern = r'^(\S+)\s+([\d.]+)[xX]([\d.]+)[xX]([\d.]+)\s+([\d.]+)$'
        jacket_full_match = re.match(full_barcode_pattern, jacket_barcode)
        od_full_match = re.match(full_barcode_pattern, od_barcode)
        
        print(f"[DEBUG] Step 15 - Jacket full match: {jacket_full_match is not None}, OD full match: {od_full_match is not None}")
        
        if jacket_full_match and od_full_match:
            # Both are full barcodes - they must match exactly (case-insensitive)
            print(f"[DEBUG] Step 15 - Comparing full barcodes: '{jacket_barcode.upper()}' vs '{od_barcode.upper()}'")
            if jacket_barcode.upper() != od_barcode.upper():
                raise HTTPException(
                    status_code=400,
                    detail=f"🚨 JACKET/OD BARCODE MISMATCH\n\nJacket: {jacket_barcode}\nOD: {od_barcode}\n\nBoth barcodes must match exactly (thickness, width, diameter, weight)."
                )
        
        # VALIDATE: Must match Step 8 OD scan from database
        step8_od_scan = await db.scans.find_one({
            "work_order_id": step_data.work_order_id,
            "step_number": 8,
            "scan_type": "OD"
        })
        
        if step8_od_scan:
            step8_od_barcode = step8_od_scan["barcode"].strip()
            step8_od_match = re.match(pattern, step8_od_barcode)
            step8_od_coil_id = step8_od_match.group(1) if step8_od_match else step8_od_barcode
            
            print(f"[DEBUG] Step 15 - Step 8 OD barcode: '{step8_od_barcode}'")
            
            # Coil ID must match
            if od_coil_id != step8_od_coil_id:
                raise HTTPException(
                    status_code=400,
                    detail=f"🚨 OD MISMATCH WITH STEP 8\n\nStep 8 OD: {step8_od_barcode}\nStep 15 OD: {od_barcode}\n\nOD must match the coil scanned in Step 8."
                )
            
            # If Step 8 OD has full barcode and Step 15 OD has full barcode, they should match
            step8_od_full_match = re.match(full_barcode_pattern, step8_od_barcode)
            print(f"[DEBUG] Step 15 - Step 8 OD full match: {step8_od_full_match is not None}, Step 15 OD full match: {od_full_match is not None}")
            
            if step8_od_full_match and od_full_match:
                print(f"[DEBUG] Step 15 - Comparing with Step 8: '{step8_od_barcode.upper()}' vs '{od_barcode.upper()}'")
                if step8_od_barcode.upper() != od_barcode.upper():
                    raise HTTPException(
                        status_code=400,
                        detail=f"🚨 OD BARCODE MISMATCH WITH STEP 8\n\nStep 8 OD: {step8_od_barcode}\nStep 15 OD: {od_barcode}\n\nOD barcode must match Step 8 exactly."
                    )
        
        # VALIDATE: Identity chain with Step 3
        identity_check = await validate_identity_chain(step_data.work_order_id, od_coil_id, 15)
        if not identity_check["valid"] and not has_override:
            raise HTTPException(status_code=400, detail=f"Identity chain broken at Step 15: {identity_check['error_message']}")
        
        # NOTE: Old scans are marked as superseded by mark_old_records_as_superseded() at line 3036
        # No need to delete here - maintains audit trail
        
        # Store scans
        for scan in scans:
            scan_doc = {
                "id": str(uuid.uuid4()),
                "work_order_id": step_data.work_order_id,
                "step_number": 15,
                "scan_type": scan["type"],
                "barcode": scan["barcode"],
                "operator_id": wo["operator_id"],
                "timestamp": datetime.now(timezone.utc).isoformat()
            }
            await db.scans.insert_one(scan_doc)
    
    # ===== STEP 16: System Validation (Sequence & Consistency) =====
    elif step_data.step_number == 16:
        print(f"[DEBUG] ====== STEP 16 ENTERED ======")
        
        # Comprehensive validation similar to Step 9
        validation_results = []
        all_passed = True
        
        print(f"[DEBUG] Step 16 - Starting validation for work_order_id: {step_data.work_order_id}")
        
        # Check 1: Step 2 Station scan
        step2_scan = await db.scans.find_one({"work_order_id": step_data.work_order_id, "step_number": 2})
        station_ok = step2_scan is not None
        all_passed = all_passed and station_ok
        validation_results.append({
            "check": "Step 2: Station Barcode Scanned",
            "passed": station_ok,
            "message": f"Station: {step2_scan['barcode']}" if step2_scan else "Not scanned"
        })
        print(f"[DEBUG] Step 16 - Check 1 (Step 2): {station_ok}")
        
        # Check 2: Step 3 Coil identity scan
        step3_scan = await db.scans.find_one({"work_order_id": step_data.work_order_id, "step_number": 3})
        coil_identity_ok = step3_scan is not None
        all_passed = all_passed and coil_identity_ok
        validation_results.append({
            "check": "Step 3: Coil Identity Binding",
            "passed": coil_identity_ok,
            "message": f"Coil: {wo['coil_id']}" if step3_scan else "Not scanned"
        })
        
        # Check 3: Step 8 Tri-scan complete (ID + STATION + OD)
        step8_scans_raw = await db.scans.find({"work_order_id": step_data.work_order_id, "step_number": 8}, {"_id": 0}).to_list(None)
        step8_scans = []
        seen_types = set()
        for scan in step8_scans_raw:
            if scan["scan_type"] not in seen_types:
                step8_scans.append(scan)
                seen_types.add(scan["scan_type"])
        
        tri_scan_ok = len(step8_scans) >= 3
        all_passed = all_passed and tri_scan_ok
        validation_results.append({
            "check": "Step 8: Tri-Scan Complete (ID + Station + OD)",
            "passed": tri_scan_ok,
            "message": f"{len(step8_scans)}/3 unique scan types" if len(step8_scans) < 3 else "Complete"
        })
        
        # Check 4: Step 15 Duo-scan complete (JACKET + OD)
        step15_scans_raw = await db.scans.find({"work_order_id": step_data.work_order_id, "step_number": 15}, {"_id": 0}).to_list(None)
        step15_scans = []
        seen_types = set()
        for scan in step15_scans_raw:
            if scan["scan_type"] not in seen_types:
                step15_scans.append(scan)
                seen_types.add(scan["scan_type"])
        
        duo_scan_ok = len(step15_scans) >= 2
        all_passed = all_passed and duo_scan_ok
        validation_results.append({
            "check": "Step 15: Duo-Scan Complete (JACKET + OD)",
            "passed": duo_scan_ok,
            "message": f"{len(step15_scans)}/2 unique scan types" if len(step15_scans) < 2 else "Complete"
        })
        
        # Check 5: CRITICAL - ID (Step 8) matches JACKET (Step 15)
        # The ID sticker from Step 8 should have been moved to the metal jacket
        step8_id_scan = next((s for s in step8_scans if s["scan_type"] == "ID"), None)
        step15_jacket_scan = next((s for s in step15_scans if s["scan_type"] == "JACKET"), None)
        
        id_jacket_match = False
        if step8_id_scan and step15_jacket_scan:
            step8_id_barcode = step8_id_scan["barcode"].strip().upper()
            step15_jacket_barcode = step15_jacket_scan["barcode"].strip().upper()
            id_jacket_match = step8_id_barcode == step15_jacket_barcode
            
            all_passed = all_passed and id_jacket_match
            validation_results.append({
                "check": "Step 8 ID → Step 15 JACKET Match",
                "passed": id_jacket_match,
                "message": f"Match: {step8_id_barcode[:20]}..." if id_jacket_match else f"ID: {step8_id_barcode[:20]}... ≠ JACKET: {step15_jacket_barcode[:20]}..."
            })
        else:
            all_passed = False
            validation_results.append({
                "check": "Step 8 ID → Step 15 JACKET Match",
                "passed": False,
                "message": "Missing ID or JACKET scan"
            })
        
        # Check 6: CRITICAL - OD (Step 8) matches OD (Step 15)
        # The OD on the coil should remain the same
        step8_od_scan = next((s for s in step8_scans if s["scan_type"] == "OD"), None)
        step15_od_scan = next((s for s in step15_scans if s["scan_type"] == "OD"), None)
        
        od_match = False
        if step8_od_scan and step15_od_scan:
            step8_od_barcode = step8_od_scan["barcode"].strip().upper()
            step15_od_barcode = step15_od_scan["barcode"].strip().upper()
            od_match = step8_od_barcode == step15_od_barcode
            
            all_passed = all_passed and od_match
            validation_results.append({
                "check": "Step 8 OD → Step 15 OD Match",
                "passed": od_match,
                "message": f"Match: {step8_od_barcode[:20]}..." if od_match else f"Step 8: {step8_od_barcode[:20]}... ≠ Step 15: {step15_od_barcode[:20]}..."
            })
        else:
            all_passed = False
            validation_results.append({
                "check": "Step 8 OD → Step 15 OD Match",
                "passed": False,
                "message": "Missing OD scan in Step 8 or Step 15"
            })
        
        # Check 7: Step 14 Manual entry completed
        print(f"[DEBUG] Step 16 - Checking Step 14 completion...")
        print(f"[DEBUG] Step 16 - work_order_id: {step_data.work_order_id}")
        
        # First, let's see ALL Step 14 executions (including superseded) to understand what's in DB
        all_step14 = await db.step_executions.find({
            "work_order_id": step_data.work_order_id,
            "step_number": 14
        }).to_list(None)
        print(f"[DEBUG] Step 16 - Total Step 14 executions in DB (including superseded): {len(all_step14)}")
        for idx, exec_rec in enumerate(all_step14):
            print(f"[DEBUG] Step 16 - Step 14 execution {idx+1}:")
            print(f"  - id: {exec_rec.get('id')}")
            print(f"  - is_superseded: {exec_rec.get('is_superseded')}")
            print(f"  - has 'data' field: {'data' in exec_rec}")
            print(f"  - completed_at: {exec_rec.get('completed_at')}")
        
        # Now query for non-superseded records
        step14_executions_list = await db.step_executions.find({
            "work_order_id": step_data.work_order_id,
            "step_number": 14,
            "is_superseded": {"$ne": True}
        }).sort([("completed_at", -1)]).to_list(1)
        
        print(f"[DEBUG] Step 16 - Found {len(step14_executions_list)} NON-SUPERSEDED Step 14 executions")
        
        step14_execution = step14_executions_list[0] if step14_executions_list else None
        
        # Parse the JSON data field to check for manual_data
        manual_entry_ok = False
        if step14_execution:
            print(f"[DEBUG] Step 16 - Step 14 execution found!")
            print(f"[DEBUG] Step 16 - Step 14 execution keys: {list(step14_execution.keys())}")
            print(f"[DEBUG] Step 16 - has 'data' field: {'data' in step14_execution}")
            
            if "data" in step14_execution:
                import json
                raw_data = step14_execution["data"]
                print(f"[DEBUG] Step 16 - raw_data type: {type(raw_data)}")
                print(f"[DEBUG] Step 16 - raw_data first 200 chars: {str(raw_data)[:200]}")
                
                try:
                    data_obj = json.loads(raw_data) if isinstance(raw_data, str) else raw_data
                    print(f"[DEBUG] Step 16 - Parsed data_obj type: {type(data_obj)}")
                    print(f"[DEBUG] Step 16 - Parsed data_obj keys: {list(data_obj.keys())}")
                    
                    has_input = "input" in data_obj
                    print(f"[DEBUG] Step 16 - Has 'input': {has_input}")
                    
                    if has_input:
                        print(f"[DEBUG] Step 16 - input keys: {list(data_obj['input'].keys())}")
                        has_manual_data = "manual_data" in data_obj["input"]
                        print(f"[DEBUG] Step 16 - Has 'manual_data' in input: {has_manual_data}")
                        if has_manual_data:
                            print(f"[DEBUG] Step 16 - Manual data: {data_obj['input']['manual_data']}")
                        manual_entry_ok = has_input and has_manual_data
                    else:
                        print(f"[DEBUG] Step 16 - Full data_obj structure: {data_obj}")
                        
                except Exception as e:
                    print(f"[ERROR] Step 16 - Failed to parse Step 14 data: {e}")
                    import traceback
                    traceback.print_exc()
                    manual_entry_ok = False
            else:
                print(f"[DEBUG] Step 16 - No 'data' field in step14_execution")
        else:
            print(f"[WARNING] Step 16 - No Step 14 execution found!")
        
        print(f"[DEBUG] Step 16 - Manual entry check result: {manual_entry_ok}")
        
        all_passed = all_passed and manual_entry_ok
        validation_results.append({
            "check": "Step 14: Manual Entry Completed",
            "passed": manual_entry_ok,
            "message": "Coil details written on jacket" if manual_entry_ok else "Not completed"
        })
        
        response_data["validation_results"] = validation_results
        response_data["validation_passed"] = all_passed
        
        print(f"[DEBUG] Step 16 - Validation complete. Total checks: {len(validation_results)}, All passed: {all_passed}")
        print(f"[DEBUG] Step 16 - validation_results: {validation_results}")
        
        if not all_passed and not has_override:
            failed_checks = [v["check"] for v in validation_results if not v["passed"]]
            raise HTTPException(
                status_code=400, 
                detail=f"🚨 STEP 16 VALIDATION FAILED\n\nFailed checks:\n" + "\n".join(f"• {check}" for check in failed_checks) + "\n\nSupervisor override required to proceed."
            )
    
    # ===== STEP 10: Take Photos of Bare Coil (Evidence: Pre-Jacketing) =====
    elif step_data.step_number == 10:
        # Validate minimum 2 photos uploaded
        photo_count = await db.photos.count_documents({
            "work_order_id": step_data.work_order_id,
            "step_number": 10
        })
        
        if photo_count < 2:
            raise HTTPException(
                status_code=400,
                detail=f"🚨 INSUFFICIENT PHOTOS\n\nMinimum 2 photos required for Step 10.\nCurrent: {photo_count}/2\n\nPlease upload photos of:\n• Bare coil overall view\n• Coil OD barcode (readable)"
            )
        
        response_data["photo_count"] = photo_count
        response_data["message"] = f"✅ {photo_count} photos uploaded"
    
    # ===== STEP 11-13: Manual operations =====
    elif step_data.step_number in [11, 12, 13]:
        pass
    
    # ===== STEP 17: Take Photos After Jacketing (Evidence: Labels & OD) =====
    elif step_data.step_number == 17:
        # Validate minimum 2 photos uploaded
        photo_count = await db.photos.count_documents({
            "work_order_id": step_data.work_order_id,
            "step_number": 17
        })
        
        if photo_count < 2:
            raise HTTPException(
                status_code=400,
                detail=f"🚨 INSUFFICIENT PHOTOS\n\nMinimum 2 photos required for Step 17.\nCurrent: {photo_count}/2\n\nPlease upload photos of:\n• Metal Jacket label (readable)\n• Coil OD barcode (readable)"
            )
        
        response_data["photo_count"] = photo_count
        response_data["message"] = f"✅ {photo_count} photos uploaded"
    
    # ===== STEP 18-19: Manual operations =====
    elif step_data.step_number in [18, 19]:
        pass
    
    # ===== STEP 20: Scan Metal Jacket Sticker & Capture Gross Weight (DUO-SCAN + WEIGHT) =====
    elif step_data.step_number == 20:
        if "scans" not in step_data.data or "weight" not in step_data.data:
            raise HTTPException(status_code=400, detail="Jacket scan and gross weight required")
        
        scans = step_data.data["scans"]
        jacket_scan = next((s for s in scans if s.get("type") == "JACKET"), None)
        
        if not jacket_scan:
            raise HTTPException(status_code=400, detail="Jacket scan missing")
        
        # VALIDATE: Must match Step 15 JACKET barcode (validated in Step 16)
        step15_jacket_scan = await db.scans.find_one({
            "work_order_id": step_data.work_order_id,
            "step_number": 15,
            "scan_type": "JACKET"
        })
        
        if step15_jacket_scan:
            step15_jacket_barcode = step15_jacket_scan["barcode"].strip().upper()
            step20_jacket_barcode = jacket_scan["barcode"].strip().upper()
            
            print(f"[DEBUG] Step 20 - Comparing JACKET: Step 15: '{step15_jacket_barcode}' vs Step 20: '{step20_jacket_barcode}'")
            
            if step15_jacket_barcode != step20_jacket_barcode:
                raise HTTPException(
                    status_code=400,
                    detail=f"🚨 JACKET BARCODE MISMATCH\n\nStep 15 JACKET: {step15_jacket_scan['barcode']}\nStep 20 JACKET: {jacket_scan['barcode']}\n\nMust scan the same jacket barcode validated in Step 16."
                )
        else:
            raise HTTPException(status_code=400, detail="Step 15 JACKET scan not found. Cannot validate Step 20.")
        
        # Validate identity chain
        jacket_id = jacket_scan["barcode"]
        identity_check = await validate_identity_chain(step_data.work_order_id, jacket_id, 20)
        if not identity_check["valid"] and not has_override:
            raise HTTPException(status_code=400, detail=f"Identity chain broken at Step 20: {identity_check['error_message']}")
        
        # Mark old Step 20 scans as superseded (for audit trail)
        # NOTE: This will be handled by mark_old_records_as_superseded later
        # For now, just store the new scan
        
        # Store jacket scan
        scan_doc = {
            "id": str(uuid.uuid4()),
            "work_order_id": step_data.work_order_id,
            "step_number": 20,
            "scan_type": "JACKET",
            "barcode": jacket_scan["barcode"],
            "operator_id": wo["operator_id"],
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        await db.scans.insert_one(scan_doc)
        
        # Capture gross weight
        gross_weight = step_data.data["weight"]
        if gross_weight <= 0:
            raise HTTPException(status_code=400, detail="Gross weight must be > 0")
        
        if "weighing_station" not in step_data.data or not step_data.data["weighing_station"]:
            raise HTTPException(status_code=400, detail="Weighing station is required. Please select a weighing station.")
        
        weighing_station = step_data.data["weighing_station"]
        
        # Get net weight from Step 4
        net_weight_record = await db.weights.find_one({
            "work_order_id": step_data.work_order_id,
            "weight_type": "NET"
        })
        
        if not net_weight_record:
            raise HTTPException(status_code=400, detail="Net weight not found. Complete Step 4 first.")
        
        net_weight = float(net_weight_record["weight_value"])  # Convert Decimal to float for MS SQL compatibility
        
        # VALIDATE: Weight tolerance
        tolerance_result = await validate_weight_tolerance(net_weight, gross_weight)
        
        if not tolerance_result["valid"] and not has_override:
            raise HTTPException(
                status_code=400,
                detail=f"🚨 WEIGHT TOLERANCE VIOLATION\n\n{tolerance_result['error_message']}\n\nΔ={tolerance_result['delta_kg']:.2f}kg ({tolerance_result['delta_percent']:.2f}%)\n\nSupervisor override required."
            )
        
        if not tolerance_result["valid"] and has_override:
            warnings.append(f"⚠️ Weight override applied: {tolerance_result['error_message']}")
        
        if tolerance_result.get("warning"):
            warnings.append(tolerance_result["warning"])
        
        # NOTE: Old GROSS weights will be marked as superseded by mark_old_records_as_superseded()
        # which is called AFTER step execution. This maintains audit trail instead of deleting.
        
        # Store gross weight (MS SQL schema: id, work_order_id, weight_type, weight_value, weighing_station, captured_at, operator_id)
        weight_doc = {
            "id": str(uuid.uuid4()),
            "work_order_id": step_data.work_order_id,
            "weight_type": "GROSS",
            "weight_value": gross_weight,
            "weighing_station": weighing_station,  # NEW: Track which station was used for weighing
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "operator_id": current_user["sub"]  # Use authenticated user
        }
        await db.weights.insert_one(weight_doc)
        
        # Update coil gross_weight
        await db.coils.update_one(
            {"coil_id": wo["coil_id"]},
            {"$set": {"gross_weight": gross_weight, "updated_at": datetime.now(timezone.utc).isoformat()}}
        )
        
        # Note: WorkOrders table doesn't have gross_weight column in MS SQL schema
        # Weight is tracked in Weights table instead
        
        response_data["gross_weight"] = gross_weight
        response_data["net_weight"] = net_weight
        response_data["weight_difference"] = gross_weight - net_weight
        response_data["weighing_station"] = weighing_station
    
    # ===== STEP 21-22: Manual operations and FG generation =====
    elif step_data.step_number in [21, 22]:
        # Step 21 is manual, Step 22 waits for FG label generation via separate endpoint
        pass
    
    # ===== STEP 23: Scan FG Sticker + Metal Jacket Sticker (DUO-SCAN) =====
    elif step_data.step_number == 23:
        if "scans" not in step_data.data:
            raise HTTPException(status_code=400, detail="Multi-scan required: FG + Jacket")
        
        scans = step_data.data["scans"]
        if len(scans) != 2:
            raise HTTPException(status_code=400, detail=f"Expected 2 scans, got {len(scans)}")
        
        fg_scan = next((s for s in scans if s.get("type") == "FG"), None)
        jacket_scan = next((s for s in scans if s.get("type") == "JACKET"), None)
        
        if not all([fg_scan, jacket_scan]):
            raise HTTPException(status_code=400, detail="Missing FG or JACKET scan")
        
        # Validate FG code matches generated one from Step 22
        wo_fg = wo.get("fg_code")
        if not wo_fg:
            raise HTTPException(status_code=400, detail="FG code not generated. Complete Step 22 first.")
        
        if fg_scan["barcode"] != wo_fg:
            raise HTTPException(status_code=400, detail=f"Scanned FG '{fg_scan['barcode']}' ≠ generated FG '{wo_fg}'")
        
        # Validate jacket matches Step 20 jacket scan
        step20_jacket = await db.scans.find_one({
            "work_order_id": step_data.work_order_id,
            "step_number": 20,
            "scan_type": "JACKET"
        })
        
        if step20_jacket:
            if jacket_scan["barcode"].strip().upper() != step20_jacket["barcode"].strip().upper():
                raise HTTPException(
                    status_code=400,
                    detail=f"🚨 JACKET MISMATCH\n\nStep 20 JACKET: {step20_jacket['barcode']}\nStep 23 JACKET: {jacket_scan['barcode']}\n\nMust scan the same jacket."
                )
        else:
            raise HTTPException(status_code=400, detail="Step 20 jacket scan not found. Complete Step 20 first.")
        
        # Validate jacket identity chain
        jacket_id = jacket_scan["barcode"]
        identity_check = await validate_identity_chain(step_data.work_order_id, jacket_id, 23)
        if not identity_check["valid"] and not has_override:
            raise HTTPException(status_code=400, detail=f"Identity chain broken at Step 23: {identity_check['error_message']}")
        
        # Check FG uniqueness (exclude current work order)
        is_unique = await check_barcode_uniqueness(fg_scan["barcode"], "FG", step_data.work_order_id)
        if not is_unique and not has_override:
            raise HTTPException(status_code=400, detail="FG barcode already used")
        
        # Delete existing Step 23 scans to prevent duplicates
        await db.scans.delete_many({
            "work_order_id": step_data.work_order_id,
            "step_number": 23
        })
        
        # Store scans
        for scan in scans:
            scan_doc = {
                "id": str(uuid.uuid4()),
                "work_order_id": step_data.work_order_id,
                "step_number": 23,
                "scan_type": scan["type"],
                "barcode": scan["barcode"],
                "operator_id": wo["operator_id"],
                "timestamp": datetime.now(timezone.utc).isoformat()
            }
            await db.scans.insert_one(scan_doc)
        
        response_data["fg_code"] = fg_scan["barcode"]
        response_data["jacket_barcode"] = jacket_scan["barcode"]
    
    # ===== STEP 24: System Validation of FG & Jacket (Coil ID Matching) =====
    elif step_data.step_number == 24:
        validation_results = []
        all_passed = True
        
        # Check 1: FG Label generated in Step 22
        fg_label = await db.fg_labels.find_one({"work_order_id": step_data.work_order_id})
        fg_label_ok = fg_label is not None
        all_passed = all_passed and fg_label_ok
        validation_results.append({
            "check": "Step 22: FG Label Generated",
            "passed": fg_label_ok,
            "message": f"FG Code: {fg_label['fg_code']}" if fg_label else "Not generated"
        })
        
        # Check 2: Step 23 FG scan
        step23_fg_scan = await db.scans.find_one({
            "work_order_id": step_data.work_order_id,
            "step_number": 23,
            "scan_type": "FG"
        })
        fg_scan_ok = step23_fg_scan is not None
        all_passed = all_passed and fg_scan_ok
        validation_results.append({
            "check": "Step 23: FG Scanned",
            "passed": fg_scan_ok,
            "message": f"Scanned: {step23_fg_scan['barcode']}" if step23_fg_scan else "Not scanned"
        })
        
        # Check 3: Step 23 Jacket scan
        step23_jacket_scan = await db.scans.find_one({
            "work_order_id": step_data.work_order_id,
            "step_number": 23,
            "scan_type": "JACKET"
        })
        jacket_scan_ok = step23_jacket_scan is not None
        all_passed = all_passed and jacket_scan_ok
        validation_results.append({
            "check": "Step 23: Jacket Scanned",
            "passed": jacket_scan_ok,
            "message": f"Scanned: {step23_jacket_scan['barcode'][:30]}..." if step23_jacket_scan else "Not scanned"
        })
        
        # Check 4: CRITICAL - Verify FG Label and Jacket are for the same Coil ID
        if fg_label and step23_jacket_scan:
            # Extract coil ID from jacket barcode
            pattern = r'^(\S+)'
            jacket_match = re.match(pattern, step23_jacket_scan["barcode"])
            jacket_coil_id = jacket_match.group(1) if jacket_match else step23_jacket_scan["barcode"]
            
            # FGLabels table doesn't store coil_id, retrieve it from work order
            fg_coil_id = wo.get("coil_id")
            
            coil_id_match = fg_coil_id and jacket_coil_id.upper() == fg_coil_id.upper()
            all_passed = all_passed and coil_id_match
            validation_results.append({
                "check": "FG Label ↔ Jacket Coil ID Match",
                "passed": coil_id_match,
                "message": f"Both for Coil: {fg_coil_id}" if coil_id_match else f"FG: {fg_coil_id} ≠ Jacket: {jacket_coil_id}"
            })
        else:
            all_passed = False
            validation_results.append({
                "check": "FG Label ↔ Jacket Coil ID Match",
                "passed": False,
                "message": "Missing FG label or Jacket scan"
            })
        
        # Check 5: Net weight captured
        net_weight = await db.weights.find_one({
            "work_order_id": step_data.work_order_id,
            "weight_type": "NET"
        })
        net_weight_ok = net_weight is not None
        all_passed = all_passed and net_weight_ok
        validation_results.append({
            "check": "Net Weight Captured",
            "passed": net_weight_ok,
            "message": f"{net_weight['weight_value']}t" if net_weight else "Not captured"
        })
        
        # Check 6: Gross weight captured
        gross_weight = await db.weights.find_one({
            "work_order_id": step_data.work_order_id,
            "weight_type": "GROSS"
        })
        gross_weight_ok = gross_weight is not None
        all_passed = all_passed and gross_weight_ok
        validation_results.append({
            "check": "Gross Weight Captured",
            "passed": gross_weight_ok,
            "message": f"{gross_weight['weight_value']}t" if gross_weight else "Not captured"
        })
        
        response_data["validation_results"] = validation_results
        response_data["validation_passed"] = all_passed
        
        if not all_passed and not has_override:
            failed_checks = [v["check"] for v in validation_results if not v["passed"]]
            raise HTTPException(
                status_code=400,
                detail=f"🚨 STEP 24 FG VALIDATION FAILED\n\nFailed checks:\n" + "\n".join(f"• {check}" for check in failed_checks) + "\n\n⚠️ This ensures correct labels are pasted on the coil.\n\nSupervisor override required to proceed."
            )
    
    # ===== STEP 25: Final manual operations =====
    elif step_data.step_number == 25:
        pass
    
    # ===== STEP 26: Take Final Photos (Evidence: Complete Package) =====
    elif step_data.step_number == 26:
        # Validate minimum 1 photo uploaded
        photo_count = await db.photos.count_documents({
            "work_order_id": step_data.work_order_id,
            "step_number": 26
        })
        
        if photo_count < 1:
            raise HTTPException(
                status_code=400,
                detail=f"🚨 INSUFFICIENT PHOTOS\n\nMinimum 1 photo required for Step 26.\nCurrent: {photo_count}/1\n\nPlease upload photo of:\n• Complete packaged coil with FG label visible"
            )
        
        response_data["photo_count"] = photo_count
        response_data["message"] = f"✅ {photo_count} photo(s) uploaded"
    
    # ===== STEP 27: Close Session, Unlock Station, Repeat =====
    elif step_data.step_number == 27:
        # Final audit: check all steps 3-26 are completed (Steps 1-2 are pre-packing setup)
        audit_results = []
        
        print(f"[DEBUG] Step 27 - Starting final audit for work_order_id: {step_data.work_order_id}")
        
        # Check that all steps 3-26 have been executed and completed
        for step_num in range(3, 27):
            step_execution = await db.step_executions.find_one({
                "work_order_id": step_data.work_order_id,
                "step_number": step_num,
                "status": "COMPLETED"
            })
            
            passed = step_execution is not None
            audit_results.append({
                "check": f"Step {step_num} Completed",
                "passed": passed,
                "message": "✓ Completed" if passed else "❌ Not completed"
            })
            
            if not passed:
                print(f"[DEBUG] Step 27 - Step {step_num} NOT COMPLETED")
        
        all_passed = all(v["passed"] for v in audit_results)
        
        print(f"[DEBUG] Step 27 - Final audit: {sum(1 for v in audit_results if v['passed'])}/{len(audit_results)} steps completed")
        
        if not all_passed and not has_override:
            failed_steps = [v for v in audit_results if not v["passed"]]
            error_detail = (
                "🚨 FINAL AUDIT FAILED\n\n"
                f"Incomplete Steps ({len(failed_steps)}):\n"
                + "\n".join(f"• {check['check']}" for check in failed_steps) +
                "\n\n⚠️ Please complete all steps (3-26) before closing the work order.\n"
                "Or contact supervisor for override."
            )
            raise HTTPException(status_code=400, detail=error_detail)
        
        response_data["audit_results"] = audit_results
        response_data["audit_summary"] = {
            "total_steps": len(audit_results),
            "completed": sum(1 for v in audit_results if v["passed"]),
            "incomplete": sum(1 for v in audit_results if not v["passed"])
        }
    
    # ===== DEFAULT: Other steps (simple acknowledgments) =====
    else:
        pass  # Other steps pass through
    
    # ===== UPDATE WORK ORDER TO NEXT STEP =====
    next_step = step_data.step_number + 1 if step_data.step_number < 27 else 27
    update_data = {
        "current_step": next_step,
        "updated_at": datetime.now(timezone.utc).isoformat()
    }
    
    # ===== SAVE STEP EXECUTION RECORD (AUDIT TRAIL) =====
    import json
    # Build data dict containing all relevant info for this step
    extended_data = {
        "input": step_data.data,
        "warnings": warnings if warnings else None,
        "validation_results": response_data.get("validation_results"),
        "validation_passed": response_data.get("validation_passed"),
        "operator_name": current_user.get("name", current_user["sub"]),
        "coil_id": wo.get("coil_id"),
        "mpl": wo.get("assigned_mpl"),
        "station": wo.get("assigned_station"),
        "next_step": next_step
    }
    
    step_execution_record = {
        "id": str(uuid.uuid4()),
        "work_order_id": step_data.work_order_id,
        "step_number": step_data.step_number,
        "step_name": PACKING_STEPS.get(step_data.step_number, {}).get("description", f"Step {step_data.step_number}"),
        "executed_by": current_user["sub"],  # Matches MS SQL schema column name
        # Convert to JSON string for MS SQL nvarchar(MAX) column
        "data": json.dumps(extended_data),
        "supervisor_override": json.dumps(step_data.supervisor_override) if has_override and step_data.supervisor_override else None,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "status": "COMPLETED",
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    
    print(f"[DEBUG] Storing step execution - Step {step_data.step_number}, validation_results count: {len(response_data.get('validation_results', []))}")
    
    await db.step_executions.insert_one(step_execution_record)
    
    # If final step, mark as completed and unlock station
    if step_data.step_number == 27:
        update_data["packing_status"] = "COMPLETED"
        update_data["completed_at"] = datetime.now(timezone.utc).isoformat()
        
        # Release station (auto-unlock)
        if STATION_LOCKING["auto_unlock_on_complete"]:
            await db.stations.update_one(
                {"current_work_order_id": step_data.work_order_id},
                {"$set": {
                    "state": "IDLE",
                    "current_work_order_id": None,
                    "current_coil_id": None,
                    "operator_id": None,
                    "updated_at": datetime.now(timezone.utc).isoformat()
                }}
            )
        
        # Broadcast packing completed for real-time dashboard updates
        await manager.broadcast({
            "type": "packing_completed",
            "work_order_id": step_data.work_order_id
        })
    
    await db.work_orders.update_one({"id": step_data.work_order_id}, {"$set": update_data})
    
    # Log audit
    audit_data = {"step_data": step_data.data}
    if has_override:
        audit_data["supervisor_override"] = step_data.supervisor_override
    
    await log_audit(
        current_user["sub"],
        f"STEP_{step_data.step_number}_COMPLETED",
        "WORK_ORDER",
        step_data.work_order_id,
        new_value=audit_data
    )
    
    # Broadcast update
    await manager.broadcast({
        "type": "step_completed",
        "work_order_id": step_data.work_order_id,
        "step": step_data.step_number
    })
    
    # Build response
    response_data.update({
        "message": f"Step {step_data.step_number} completed",
        "next_step": next_step,
        "completed": step_data.step_number == 27,
        "warnings": warnings if warnings else None
    })
    
    return response_data

@api_router.delete("/packing/delete-scan/{work_order_id}/{step_number}/{scan_type}")
async def delete_scan(work_order_id: str, step_number: int, scan_type: str, current_user: Dict = Depends(get_current_user)):
    """Delete a specific scan to allow re-scanning"""
    wo = await db.work_orders.find_one({"id": work_order_id})
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")
    
    # Delete ALL scans of this type (in case of duplicates)
    result = await db.scans.delete_many({
        "work_order_id": work_order_id,
        "step_number": step_number,
        "scan_type": scan_type
    })
    
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Scan not found")
    
    # Log audit
    await log_audit(
        current_user["sub"],
        "DELETE_SCAN",
        "SCAN",
        f"{work_order_id}_step{step_number}_{scan_type}",
        old_value={"work_order_id": work_order_id, "step": step_number, "type": scan_type, "deleted_count": result.deleted_count}
    )
    
    return {"message": f"Deleted {result.deleted_count} scan(s) of type {scan_type}"}


@api_router.get("/packing/step-history/{work_order_id}")
async def get_step_execution_history(work_order_id: str, current_user: Dict = Depends(get_current_user)):
    """Get complete step execution history for a work order with timestamps"""
    wo = await db.work_orders.find_one({"id": work_order_id})
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")
    
    # Get all step executions
    step_executions = await db.step_executions.find(
        {"work_order_id": work_order_id}, 
        {"_id": 0}
    ).sort("step_number", 1).to_list(None)
    
    # Get audit logs for this work order
    audit_logs = await db.audit_logs.find(
        {"entity_id": work_order_id, "action": {"$regex": "^STEP_"}},
        {"_id": 0}
    ).sort("timestamp", 1).to_list(None)
    
    return {
        "work_order_id": work_order_id,
        "coil_id": wo.get("coil_id"),
        "step_executions": step_executions,
        "audit_logs": audit_logs,
        "total_steps_completed": len(step_executions)
    }

@api_router.get("/packing/step-data/{work_order_id}/{step_number}")
async def get_step_data(work_order_id: str, step_number: int, current_user: Dict = Depends(get_current_user)):
    """Get all data for a specific step (scans, weights, photos, etc.)"""
    wo = await db.work_orders.find_one({"id": work_order_id})
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")
    
    step_data = {
        "step_number": step_number,
        "scans": [],
        "weights": [],
        "photos": [],
        "manual_data": None,
        "step_executions": []  # NEW: For showing previous confirmations
    }
    
    # Get scans for this step (exclude superseded)
    scans = await db.scans.find({
        "work_order_id": work_order_id, 
        "step_number": step_number,
        "is_superseded": {"$ne": True}
    }, {"_id": 0}).to_list(None)
    step_data["scans"] = scans
    
    # Get weights for this step (exclude superseded)
    weights = await db.weights.find({
        "work_order_id": work_order_id,
        "is_superseded": {"$ne": True}
    }, {"_id": 0}).to_list(None)
    step_data["weights"] = weights
    
    # Get photos for this step (exclude superseded)
    photos = await db.photos.find({
        "work_order_id": work_order_id, 
        "step_number": step_number,
        "is_superseded": {"$ne": True}
    }, {"_id": 0}).to_list(None)
    step_data["photos"] = photos
    
    # Get step_executions for this step (exclude superseded) - for confirm steps timestamps
    step_executions = await db.step_executions.find({
        "work_order_id": work_order_id,
        "step_number": step_number,
        "is_superseded": {"$ne": True}
    }, {"_id": 0}).sort([("completed_at", -1)]).to_list(None)
    step_data["step_executions"] = step_executions
    
    # Get manual_data from step_executions for Step 14 (exclude superseded)
    if step_number == 14:
        # Query for latest Step 14 execution, regardless of is_superseded to debug
        # Sort by completed_at descending to get the most recent
        all_executions = await db.step_executions.find(
            {
                "work_order_id": work_order_id, 
                "step_number": 14
            }, 
            {"_id": 0}
        ).sort([("completed_at", -1)]).to_list(10)
        
        print(f"[DEBUG] Step 14 - Found {len(all_executions)} total executions")
        
        # Find first non-superseded one
        step_execution = None
        for exec in all_executions:
            is_sup = exec.get("is_superseded")
            print(f"[DEBUG] Execution: is_superseded={is_sup}, completed_at={exec.get('completed_at')}")
            if is_sup is False or is_sup is None or is_sup == 0:
                step_execution = exec
                print(f"[DEBUG] ✅ Using this execution (non-superseded)")
                break
        
        print(f"[DEBUG] Step 14 data load - Found non-superseded execution: {step_execution is not None}")
        
        if step_execution and "data" in step_execution:
            # Parse the JSON data field
            import json
            try:
                data_obj = json.loads(step_execution["data"]) if isinstance(step_execution["data"], str) else step_execution["data"]
                print(f"[DEBUG] Parsed data_obj keys: {list(data_obj.keys())}")
                if "input" in data_obj and "manual_data" in data_obj["input"]:
                    step_data["manual_data"] = data_obj["input"]["manual_data"]
                    print(f"[DEBUG] ✅ Manual data found and set: {step_data['manual_data']}")
                else:
                    print(f"[WARNING] No manual_data in input. Input keys: {list(data_obj.get('input', {}).keys())}")
            except (json.JSONDecodeError, KeyError, TypeError) as e:
                print(f"[ERROR] Failed to parse manual_data from step_execution: {e}")
                import traceback
                traceback.print_exc()
        else:
            print(f"[WARNING] No non-superseded step_execution found for Step 14 or no data field")
    
    # Final debug: show what we're returning
    if step_number == 14:
        print(f"[DEBUG] Step 14 - Returning step_data with keys: {list(step_data.keys())}")
        if 'manual_data' in step_data:
            print(f"[DEBUG] Step 14 - manual_data in response: {step_data['manual_data']}")
        else:
            print(f"[DEBUG] Step 14 - ❌ manual_data NOT in response!")
    
    return step_data

@api_router.post("/packing/go-back/{work_order_id}")
async def go_back_step(work_order_id: str, target_step: int, current_user: Dict = Depends(get_current_user)):
    """Allow operator to go back to a previous step to fix mistakes"""
    wo = await db.work_orders.find_one({"id": work_order_id})
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")
    
    if wo["packing_status"] != "IN_PROGRESS":
        raise HTTPException(status_code=400, detail="Can only go back during active packing")
    
    if target_step < 1 or target_step >= wo["current_step"]:
        raise HTTPException(status_code=400, detail="Invalid target step")
    
    # Update current step to target
    await db.work_orders.update_one(
        {"id": work_order_id},
        {"$set": {
            "current_step": target_step,
            "updated_at": datetime.now(timezone.utc).isoformat()
        }}
    )
    
    await log_audit(current_user["sub"], "GO_BACK_STEP", "WORK_ORDER", work_order_id, 
                   old_value={"step": wo["current_step"]}, 
                   new_value={"step": target_step},
                   reason=f"Operator navigated back from step {wo['current_step']} to step {target_step}")
    
    return {"message": f"Moved back to step {target_step}", "current_step": target_step}

@api_router.post("/packing/validate/{work_order_id}")
async def validate_step(work_order_id: str, step_number: int, current_user: Dict = Depends(get_current_user)):
    """Validate data at validation steps (9 and 24)"""
    wo = await db.work_orders.find_one({"id": work_order_id})
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")
    
    validation_results = {
        "passed": True,
        "checks": []
    }
    
    if step_number == 9:
        # Step 9: Validate coil-station mapping
        
        # Check 1: MPL and Station assigned
        if not wo.get("assigned_mpl") or not wo.get("assigned_station"):
            validation_results["checks"].append({
                "name": "Location Assignment",
                "passed": False,
                "message": "MPL or Station not assigned"
            })
            validation_results["passed"] = False
        else:
            validation_results["checks"].append({
                "name": "Location Assignment",
                "passed": True,
                "message": f"MPL: {wo['assigned_mpl']}, Station: {wo['assigned_station']}"
            })
        
        # Check 2: Coil ID assigned
        if not wo.get("coil_id") or wo["coil_id"] == "PENDING":
            validation_results["checks"].append({
                "name": "Coil Assignment",
                "passed": False,
                "message": "Coil not assigned"
            })
            validation_results["passed"] = False
        else:
            validation_results["checks"].append({
                "name": "Coil Assignment",
                "passed": True,
                "message": f"Coil ID: {wo['coil_id']}"
            })
        
        # Check 3: Station barcode scanned (Step 2)
        station_scan = await db.scans.find_one({
            "work_order_id": work_order_id,
            "step_number": 2,
            "scan_type": "STATION"
        })
        if not station_scan:
            validation_results["checks"].append({
                "name": "Station Barcode Scan",
                "passed": False,
                "message": "Station barcode not scanned"
            })
            validation_results["passed"] = False
        else:
            validation_results["checks"].append({
                "name": "Station Barcode Scan",
                "passed": True,
                "message": "Station barcode verified"
            })
        
        # Check 4: Coil barcode scanned (Step 3)
        coil_scan = await db.scans.find_one({
            "work_order_id": work_order_id,
            "step_number": 3,
            "scan_type": "COIL"
        })
        if not coil_scan:
            validation_results["checks"].append({
                "name": "Coil Barcode Scan",
                "passed": False,
                "message": "Coil barcode not scanned at Step 3"
            })
            validation_results["passed"] = False
        else:
            validation_results["checks"].append({
                "name": "Coil Barcode Scan",
                "passed": True,
                "message": "Coil barcode verified at Step 3"
            })
        
        # Check 5: Net weight recorded
        net_weight = await db.weights.find_one({
            "work_order_id": work_order_id,
            "weight_type": "NET"
        })
        if not net_weight:
            validation_results["checks"].append({
                "name": "Net Weight",
                "passed": False,
                "message": "Net weight not recorded"
            })
            validation_results["passed"] = False
        else:
            validation_results["checks"].append({
                "name": "Net Weight",
                "passed": True,
                "message": f"Net weight: {net_weight['weight_value']}t"
            })
        
        # Check 6: No duplicate coil assignment
        duplicate_check = await db.work_orders.count_documents({
            "coil_id": wo["coil_id"],
            "packing_status": {"$in": ["IN_PROGRESS", "COMPLETED"]},
            "id": {"$ne": work_order_id}
        })
        if duplicate_check > 0:
            validation_results["checks"].append({
                "name": "Duplicate Check",
                "passed": False,
                "message": "Coil already assigned to another work order"
            })
            validation_results["passed"] = False
        else:
            validation_results["checks"].append({
                "name": "Duplicate Check",
                "passed": True,
                "message": "No duplicate assignments"
            })
        
        # Check 7: Coil is from authorized work order list
        # Ensure the coil being packed was properly assigned (not a random coil)
        authorized_coil = await db.work_orders.find_one({
            "coil_id": wo["coil_id"],
            "assigned_mpl": {"$ne": None},
            "id": work_order_id
        })
        
        if not authorized_coil:
            validation_results["checks"].append({
                "name": "Work Order Authorization",
                "passed": False,
                "message": f"Coil {wo['coil_id']} is not properly authorized in work order list"
            })
            validation_results["passed"] = False
        else:
            validation_results["checks"].append({
                "name": "Work Order Authorization",
                "passed": True,
                "message": f"Coil properly assigned to {wo['assigned_mpl']}"
            })
    
    elif step_number == 24:
        # Step 24: Final data integrity check
        
        # Check 1: All required scans completed
        required_scans = [
            {"step": 2, "type": "STATION", "name": "Station Barcode"},
            {"step": 8, "type": "COIL", "name": "Coil OD Barcode"},
            {"step": 16, "type": "METAL_JACKET", "name": "Metal Jacket Barcode"},
            {"step": 23, "type": "FG_STICKER", "name": "FG Sticker Barcode"}
        ]
        
        all_scans_passed = True
        for scan_req in required_scans:
            scan = await db.scans.find_one({
                "work_order_id": work_order_id,
                "step_number": scan_req["step"],
                "scan_type": scan_req["type"]
            })
            if not scan:
                validation_results["checks"].append({
                    "name": scan_req["name"],
                    "passed": False,
                    "message": f"{scan_req['name']} not scanned"
                })
                all_scans_passed = False
        
        if all_scans_passed:
            validation_results["checks"].append({
                "name": "All Barcode Scans",
                "passed": True,
                "message": "All required barcodes scanned"
            })
        else:
            validation_results["passed"] = False
        
        # Check 2: Both weights recorded
        net_weight = await db.weights.find_one({
            "work_order_id": work_order_id,
            "weight_type": "NET"
        })
        gross_weight = await db.weights.find_one({
            "work_order_id": work_order_id,
            "weight_type": "GROSS"
        })
        
        if not net_weight or not gross_weight:
            validation_results["checks"].append({
                "name": "Weight Records",
                "passed": False,
                "message": "Net or Gross weight missing"
            })
            validation_results["passed"] = False
        else:
            validation_results["checks"].append({
                "name": "Weight Records",
                "passed": True,
                "message": f"Net: {net_weight['weight_value']}t, Gross: {gross_weight['weight_value']}t"
            })
        
        # Check 3: All photos uploaded
        required_photos = [10, 17, 26]
        all_photos_passed = True
        
        for photo_step in required_photos:
            if photo_step <= 26:  # Only check completed photo steps
                photos = await db.photos.find({
                    "work_order_id": work_order_id,
                    "step_number": photo_step
                }).to_list(100)
                
                if len(photos) == 0:
                    validation_results["checks"].append({
                        "name": f"Photos Step {photo_step}",
                        "passed": False,
                        "message": f"No photos for step {photo_step}"
                    })
                    all_photos_passed = False
        
        if all_photos_passed:
            validation_results["checks"].append({
                "name": "Photo Documentation",
                "passed": True,
                "message": "All required photos captured"
            })
        else:
            validation_results["passed"] = False
        
        # Check 4: Final work order authorization check
        authorized_coil = await db.work_orders.find_one({
            "coil_id": wo["coil_id"],
            "assigned_mpl": {"$ne": None},
            "id": work_order_id
        })
        
        if not authorized_coil:
            validation_results["checks"].append({
                "name": "Work Order Authorization",
                "passed": False,
                "message": f"Coil {wo['coil_id']} is not properly authorized"
            })
            validation_results["passed"] = False
        else:
            validation_results["checks"].append({
                "name": "Work Order Authorization",
                "passed": True,
                "message": "Coil properly authorized and assigned"
            })
    
    return validation_results

@api_router.post("/packing/pause/{work_order_id}")
async def pause_packing(work_order_id: str, current_user: Dict = Depends(get_current_user)):
    await db.work_orders.update_one(
        {"id": work_order_id},
        {"$set": {"packing_status": "PAUSED", "updated_at": datetime.now(timezone.utc).isoformat()}}
    )
    await log_audit(current_user["sub"], "PAUSE_PACKING", "WORK_ORDER", work_order_id)
    await manager.broadcast({"type": "packing_paused", "work_order_id": work_order_id})
    return {"message": "Packing paused"}

@api_router.post("/packing/resume/{work_order_id}")
async def resume_packing(work_order_id: str, current_user: Dict = Depends(get_current_user)):
    """Resume a paused packing operation"""
    wo = await db.work_orders.find_one({"id": work_order_id})
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")
    
    if wo.get("packing_status") != "PAUSED":
        raise HTTPException(status_code=400, detail="Work order is not paused")
    
    # Resume packing - change status back to IN_PROGRESS
    await db.work_orders.update_one(
        {"id": work_order_id},
        {"$set": {"packing_status": "IN_PROGRESS", "updated_at": datetime.now(timezone.utc).isoformat()}}
    )
    
    await log_audit(current_user["sub"], "RESUME_PACKING", "WORK_ORDER", work_order_id)
    await manager.broadcast({"type": "packing_resumed", "work_order_id": work_order_id})
    
    return {"message": "Packing resumed", "current_step": wo.get("current_step", 1)}

@api_router.post("/packing/abort/{work_order_id}")
async def abort_packing(work_order_id: str, reason: str, current_user: Dict = Depends(get_current_user)):
    wo = await db.work_orders.find_one({"id": work_order_id})
    if wo:
        # Release station
        await db.stations.update_one(
            {"current_work_order_id": work_order_id},
            {"$set": {
                "state": "IDLE",
                "current_work_order_id": None,
                "current_coil_id": None,
                "operator_id": None,
                "updated_at": datetime.now(timezone.utc).isoformat()
            }}
        )
    
    await db.work_orders.update_one(
        {"id": work_order_id},
        {"$set": {
            "packing_status": "ABORTED",
            "current_step": 0,
            "assigned_station": None,
            "updated_at": datetime.now(timezone.utc).isoformat()
        }}
    )
    await log_audit(current_user["sub"], "ABORT_PACKING", "WORK_ORDER", work_order_id, reason=reason)
    await manager.broadcast({"type": "packing_aborted", "work_order_id": work_order_id})
    return {"message": "Packing aborted"}

@api_router.post("/packing/upload-photo/{work_order_id}")
async def upload_photo(work_order_id: str, step_number: int, file: UploadFile = File(...), current_user: Dict = Depends(get_current_user)):
    from PIL import Image
    import io
    
    # Create uploads directory
    upload_dir = Path("/app/uploads")
    upload_dir.mkdir(exist_ok=True)
    
    # Read file contents
    contents = await file.read()
    
    # Compress image using Pillow for near-lossless quality with smaller size
    try:
        # Open image from bytes
        image = Image.open(io.BytesIO(contents))
        
        # Convert to RGB if necessary (handle PNG with transparency, etc.)
        if image.mode in ('RGBA', 'LA', 'P'):
            # Create white background for transparency
            background = Image.new('RGB', image.size, (255, 255, 255))
            if image.mode == 'P':
                image = image.convert('RGBA')
            background.paste(image, mask=image.split()[-1] if image.mode in ('RGBA', 'LA') else None)
            image = background
        elif image.mode != 'RGB':
            image = image.convert('RGB')
        
        # Compress and save to bytes
        compressed_io = io.BytesIO()
        image.save(
            compressed_io,
            format='JPEG',
            quality=90,  # High quality, near-lossless
            optimize=True,  # Enable optimization for smaller size
            progressive=True  # Progressive JPEG for faster loading
        )
        compressed_contents = compressed_io.getvalue()
        
        # Calculate size reduction
        original_size = len(contents)
        compressed_size = len(compressed_contents)
        reduction_percent = ((original_size - compressed_size) / original_size) * 100
        print(f"[INFO] Image compressed: {original_size} bytes → {compressed_size} bytes ({reduction_percent:.1f}% reduction)")
        
        # Use compressed image
        contents = compressed_contents
        
    except Exception as e:
        print(f"[WARNING] Image compression failed: {e}, using original")
        # Fall back to original if compression fails
    
    # Calculate hash of final (compressed) image
    file_hash = hashlib.sha256(contents).hexdigest()
    
    # Save compressed file
    filename = f"{work_order_id}_step{step_number}_{datetime.now(timezone.utc).timestamp()}.jpg"
    file_path = upload_dir / filename
    with open(file_path, "wb") as f:
        f.write(contents)
    
    # Store photo record
    wo = await db.work_orders.find_one({"id": work_order_id})
    photo = PhotoRecord(
        work_order_id=work_order_id,
        step_number=step_number,
        filename=filename,
        file_path=str(file_path),
        file_hash=file_hash,
        operator_id=wo["operator_id"] if wo else current_user["sub"]
    )
    photo_doc = photo.model_dump()
    photo_doc['timestamp'] = photo_doc['timestamp'].isoformat()
    await db.photos.insert_one(photo_doc)
    
    await log_audit(current_user["sub"], "UPLOAD_PHOTO", "PHOTO", photo.id, new_value={"step": step_number, "file": filename})
    
    return {"message": "Photo uploaded", "photo_id": photo.id, "hash": file_hash, "filename": filename}

@api_router.get("/packing/photos/{work_order_id}/{step_number}")
async def get_photos(work_order_id: str, step_number: int, current_user: Dict = Depends(get_current_user)):
    """Get all photos for a specific step (excluding superseded)"""
    photos = await db.photos.find({
        "work_order_id": work_order_id,
        "step_number": step_number,
        "is_superseded": {"$ne": True}  # Only return active photos
    }, {"_id": 0}).to_list(100)
    return photos

@api_router.delete("/packing/photo/{photo_id}")
async def delete_photo(photo_id: str, current_user: Dict = Depends(get_current_user)):
    """
    Permanently delete a photo to save disk space.
    Note: Photos are NOT marked as superseded - they are completely removed from disk and database.
    This helps conserve storage space as photos can be large files.
    """
    photo = await db.photos.find_one({"id": photo_id})
    if not photo:
        raise HTTPException(status_code=404, detail="Photo not found")
    
    # Permanently delete file from disk (saves disk space)
    file_path = Path(photo["file_path"])
    if file_path.exists():
        file_path.unlink()
        print(f"[INFO] Permanently deleted photo file: {file_path}")
    else:
        print(f"[WARNING] Photo file not found on disk: {file_path}")
    
    # Permanently delete from database (no superseding for photos)
    await db.photos.delete_one({"id": photo_id})
    
    await log_audit(current_user["sub"], "DELETE_PHOTO", "PHOTO", photo_id, 
                   old_value={"filename": photo.get("filename"), "step": photo.get("step_number")})
    
    return {"message": "Photo permanently deleted"}

@api_router.get("/packing/photo-file/{photo_id}")
async def get_photo_file(photo_id: str):
    """Serve a photo file (public endpoint for image display)"""
    from fastapi.responses import FileResponse
    
    photo = await db.photos.find_one({"id": photo_id})
    if not photo:
        raise HTTPException(status_code=404, detail="Photo not found")
    
    file_path = Path(photo["file_path"])
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Photo file not found on disk")
    
    return FileResponse(
        file_path,
        media_type="image/jpeg",
        headers={"Content-Disposition": f"inline; filename={photo['filename']}"}
    )

# Dashboard Routes
@api_router.get("/dashboard/stats", response_model=DashboardStats)
async def get_dashboard_stats(current_user: Dict = Depends(get_current_user)):
    total_coils = await db.coils.count_documents({})
    
    # Completed today
    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    completed_today = await db.work_orders.count_documents({
        "packing_status": "COMPLETED",
        "completed_at": {"$gte": today_start.isoformat()}
    })
    
    in_progress = await db.work_orders.count_documents({"packing_status": "IN_PROGRESS"})
    
    # Average pack time (mock calculation)
    completed_orders = await db.work_orders.find({
        "packing_status": "COMPLETED",
        "started_at": {"$exists": True},
        "completed_at": {"$exists": True}
    }, {"_id": 0}).to_list(100)
    
    avg_pack_time = 0
    if completed_orders:
        times = []
        for order in completed_orders:
            if isinstance(order.get("started_at"), str) and isinstance(order.get("completed_at"), str):
                start = datetime.fromisoformat(order["started_at"])
                end = datetime.fromisoformat(order["completed_at"])
                times.append((end - start).total_seconds() / 60)
        if times:
            avg_pack_time = sum(times) / len(times)
    
    # Utilization
    total_stations = 60  # 3 MPLs * 20 stations
    occupied_stations = await db.stations.count_documents({"state": "OCCUPIED"})
    utilization = (occupied_stations / total_stations) * 100 if total_stations > 0 else 0
    
    # Per-MPL stats
    mpl_stats = {}
    for mpl in ["MPL1", "MPL2", "MPL3"]:
        mpl_in_progress = await db.work_orders.count_documents({
            "assigned_mpl": mpl,
            "packing_status": "IN_PROGRESS"
        })
        mpl_completed = await db.work_orders.count_documents({
            "assigned_mpl": mpl,
            "packing_status": "COMPLETED"
        })
        mpl_stats[mpl] = {
            "in_progress": mpl_in_progress,
            "completed": mpl_completed
        }
    
    return DashboardStats(
        total_coils=total_coils,
        completed_today=completed_today,
        in_progress=in_progress,
        avg_pack_time_minutes=round(avg_pack_time, 2),
        utilization_percentage=round(utilization, 2),
        mpl_stats=mpl_stats
    )


@api_router.get("/dashboard/stats/shift")
async def get_dashboard_stats_with_shift(
    shift_name: str = None,
    comparison_mode: str = "none",  # "none", "shift", "day"
    current_user: Dict = Depends(get_current_user)
):
    """
    Get dashboard statistics with shift filtering and comparison
    
    Parameters:
    - shift_name: Filter by specific shift (e.g., "Shift-A"), None for all shifts
    - comparison_mode: "none", "shift" (current vs previous shift), "day" (current day vs previous day)
    """
    
    # Get current shift if not specified
    if not shift_name:
        current_shift = await get_shift_for_timestamp(datetime.now(timezone.utc))
        if current_shift:
            shift_name = current_shift["name"]
    
    # Build base query for shift filtering
    shift_filter = {}
    if shift_name:
        shift_filter["shift_name"] = shift_name
    
    # === CURRENT PERIOD STATS ===
    
    # For "shift" comparison: get current shift's start/end times today
    # For "day" comparison: get today 00:00 to 23:59
    now = datetime.now(timezone.utc)
    
    if comparison_mode == "shift" and shift_name:
        # Get shift boundaries for today
        current_start, current_end = await get_shift_boundaries(shift_name, now)
        
        # If shift crosses midnight and we're past midnight, use yesterday's shift
        if current_end < now and now.hour < 12:
            current_start = current_start - timedelta(days=1)
            current_end = current_end - timedelta(days=1)
    elif comparison_mode == "day":
        current_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        current_end = now.replace(hour=23, minute=59, second=59, microsecond=999999)
    else:
        # No time filtering, just shift filtering
        current_start = None
        current_end = None
    
    # Build time filter
    time_filter = {}
    if current_start and current_end:
        time_filter["completed_at"] = {
            "$gte": current_start.isoformat(),
            "$lte": current_end.isoformat()
        }
    
    # Current stats
    current_query = {**shift_filter, **time_filter, "packing_status": "COMPLETED"}
    completed_current = await db.work_orders.count_documents(current_query)
    
    in_progress_query = {**shift_filter, "packing_status": "IN_PROGRESS"}
    in_progress = await db.work_orders.count_documents(in_progress_query)
    
    # Average pack time for current period
    completed_orders_current = await db.work_orders.find(
        {**current_query, "started_at": {"$exists": True}},
        {"_id": 0}
    ).to_list(100)
    
    avg_pack_time_current = 0
    if completed_orders_current:
        times = []
        for order in completed_orders_current:
            if isinstance(order.get("started_at"), str) and isinstance(order.get("completed_at"), str):
                start = datetime.fromisoformat(order["started_at"])
                end = datetime.fromisoformat(order["completed_at"])
                times.append((end - start).total_seconds() / 60)
        if times:
            avg_pack_time_current = sum(times) / len(times)
    
    # === COMPARISON PERIOD STATS ===
    comparison_stats = None
    
    if comparison_mode == "shift" and shift_name:
        # Get previous shift occurrence (yesterday same shift)
        prev_start = current_start - timedelta(days=1)
        prev_end = current_end - timedelta(days=1)
        
        prev_time_filter = {
            "completed_at": {
                "$gte": prev_start.isoformat(),
                "$lte": prev_end.isoformat()
            }
        }
        
        prev_query = {**shift_filter, **prev_time_filter, "packing_status": "COMPLETED"}
        completed_prev = await db.work_orders.count_documents(prev_query)
        
        completed_orders_prev = await db.work_orders.find(
            {**prev_query, "started_at": {"$exists": True}},
            {"_id": 0}
        ).to_list(100)
        
        avg_pack_time_prev = 0
        if completed_orders_prev:
            times_prev = []
            for order in completed_orders_prev:
                if isinstance(order.get("started_at"), str) and isinstance(order.get("completed_at"), str):
                    start = datetime.fromisoformat(order["started_at"])
                    end = datetime.fromisoformat(order["completed_at"])
                    times_prev.append((end - start).total_seconds() / 60)
            if times_prev:
                avg_pack_time_prev = sum(times_prev) / len(times_prev)
        
        comparison_stats = {
            "period": "previous_shift",
            "completed": completed_prev,
            "avg_pack_time_minutes": round(avg_pack_time_prev, 2),
            "change_completed": completed_current - completed_prev,
            "change_avg_time": round(avg_pack_time_current - avg_pack_time_prev, 2)
        }
    
    elif comparison_mode == "day":
        # Get previous day stats
        prev_day_start = current_start - timedelta(days=1)
        prev_day_end = current_end - timedelta(days=1)
        
        prev_day_filter = {
            "completed_at": {
                "$gte": prev_day_start.isoformat(),
                "$lte": prev_day_end.isoformat()
            },
            "packing_status": "COMPLETED"
        }
        
        if shift_name:
            prev_day_filter["shift_name"] = shift_name
        
        completed_prev_day = await db.work_orders.count_documents(prev_day_filter)
        
        completed_orders_prev_day = await db.work_orders.find(
            {**prev_day_filter, "started_at": {"$exists": True}},
            {"_id": 0}
        ).to_list(100)
        
        avg_pack_time_prev_day = 0
        if completed_orders_prev_day:
            times_prev_day = []
            for order in completed_orders_prev_day:
                if isinstance(order.get("started_at"), str) and isinstance(order.get("completed_at"), str):
                    start = datetime.fromisoformat(order["started_at"])
                    end = datetime.fromisoformat(order["completed_at"])
                    times_prev_day.append((end - start).total_seconds() / 60)
            if times_prev_day:
                avg_pack_time_prev_day = sum(times_prev_day) / len(times_prev_day)
        
        comparison_stats = {
            "period": "previous_day",
            "completed": completed_prev_day,
            "avg_pack_time_minutes": round(avg_pack_time_prev_day, 2),
            "change_completed": completed_current - completed_prev_day,
            "change_avg_time": round(avg_pack_time_current - avg_pack_time_prev_day, 2)
        }
    
    # Utilization (current moment)
    total_stations = 60
    occupied_stations = await db.stations.count_documents({"state": "OCCUPIED"})
    utilization = (occupied_stations / total_stations) * 100 if total_stations > 0 else 0
    
    # Per-MPL stats (with shift filter)
    mpl_stats = {}
    for mpl in ["MPL1", "MPL2", "MPL3"]:
        mpl_in_progress = await db.work_orders.count_documents({
            **shift_filter,
            "assigned_mpl": mpl,
            "packing_status": "IN_PROGRESS"
        })
        mpl_completed_query = {
            **shift_filter,
            **time_filter,
            "assigned_mpl": mpl,
            "packing_status": "COMPLETED"
        }
        mpl_completed = await db.work_orders.count_documents(mpl_completed_query)
        mpl_stats[mpl] = {
            "in_progress": mpl_in_progress,
            "completed": mpl_completed
        }
    
    # Get all active shifts for dropdown
    all_shifts = await db.shifts.find({"is_active": True}, {"_id": 0}).sort("start_time", 1).to_list(None)
    
    return {
        "shift_name": shift_name,
        "comparison_mode": comparison_mode,
        "current": {
            "completed": completed_current,
            "in_progress": in_progress,
            "avg_pack_time_minutes": round(avg_pack_time_current, 2),
            "utilization_percentage": round(utilization, 2),
            "mpl_stats": mpl_stats
        },
        "comparison": comparison_stats,
        "available_shifts": [s["name"] for s in all_shifts],
        "period_start": current_start.isoformat() if current_start else None,
        "period_end": current_end.isoformat() if current_end else None
    }


# Reports
@api_router.get("/reports/coil/{coil_id}")
async def get_coil_report(coil_id: str, current_user: Dict = Depends(get_current_user)):
    coil = await db.coils.find_one({"coil_id": coil_id}, {"_id": 0})
    if not coil:
        raise HTTPException(status_code=404, detail="Coil not found")
    
    work_orders = await db.work_orders.find({"coil_id": coil_id}, {"_id": 0}).to_list(100)
    
    report_data = {"coil": coil, "work_orders": []}
    
    for wo in work_orders:
        scans = await db.scans.find({"work_order_id": wo["id"]}, {"_id": 0}).to_list(100)
        photos = await db.photos.find({"work_order_id": wo["id"]}, {"_id": 0}).to_list(100)
        weights = await db.weights.find({"work_order_id": wo["id"]}, {"_id": 0}).to_list(100)
        audit = await db.audit_logs.find({"entity_id": wo["id"]}, {"_id": 0}).to_list(100)
        
        report_data["work_orders"].append({
            "work_order": wo,
            "scans": scans,
            "photos": photos,
            "weights": weights,
            "audit_trail": audit
        })
    
    return report_data

# Shift Report Endpoint
@api_router.get("/reports/shift")
async def get_shift_report(date: str, shift_id: str, current_user: Dict = Depends(get_current_user)):
    """
    Generate Shift Report for monitoring shift performance and production progress.
    
    Parameters:
    - date: Date in YYYY-MM-DD format
    - shift_id: Shift ID (string/UUID)
    
    Returns:
    - Shift summary (coils planned, completed, pending, performance %)
    - Coil details (timestamps, operator, status/last completed step)
    - Incomplete coil tracking
    """
    try:
        # Parse date
        from datetime import datetime, timedelta
        report_date = datetime.strptime(date, "%Y-%m-%d")
        
        # Get shift details
        shift = await db.shifts.find_one({"id": shift_id}, {"_id": 0})
        if not shift:
            raise HTTPException(status_code=404, detail=f"Shift ID {shift_id} not found")
        
        shift_name = shift.get("name", f"Shift {shift_id}")
        start_time_str = shift.get("start_time", "00:00:00")
        end_time_str = shift.get("end_time", "23:59:59")
        
        # Parse time strings (format: "HH:MM:SS" from database)
        start_hour, start_min, start_sec = map(int, start_time_str.split(':'))
        end_hour, end_min, end_sec = map(int, end_time_str.split(':'))
        
        # Calculate shift start and end datetime
        shift_start = report_date.replace(hour=start_hour, minute=start_min, second=start_sec)
        shift_end = report_date.replace(hour=end_hour, minute=end_min, second=end_sec)
        
        # Handle overnight shifts (e.g., 22:00 - 06:00)
        if shift_end <= shift_start:
            shift_end += timedelta(days=1)
        
        # Find work orders that started during this shift
        # A work order belongs to shift if started_at falls within shift time range
        work_orders = await db.work_orders.find(
            {
                "started_at": {
                    "$gte": shift_start.isoformat(),
                    "$lt": shift_end.isoformat()
                }
            },
            {"_id": 0}
        ).to_list(None)
        
        # Get unique coils
        unique_coils = set()
        coil_details = []
        
        for wo in work_orders:
            coil_id = wo.get("coil_id")
            if coil_id and coil_id != "PENDING":
                unique_coils.add(coil_id)
        
        # Calculate metrics
        coils_planned = len(unique_coils)
        coils_completed = 0
        coils_pending = 0
        coils_in_progress = 0
        coils_paused = 0
        coils_aborted = 0
        
        # Process each work order for detailed coil information
        for wo in work_orders:
            coil_id = wo.get("coil_id")
            if not coil_id or coil_id == "PENDING":
                continue
            
            work_order_id = wo["id"]
            packing_status = wo.get("packing_status", "UNKNOWN")
            current_step = wo.get("current_step", 0)
            
            # Update counters
            if packing_status == "COMPLETED":
                coils_completed += 1
            elif packing_status == "IN_PROGRESS":
                coils_in_progress += 1
            elif packing_status == "PAUSED":
                coils_paused += 1
            elif packing_status == "ABORTED":
                coils_aborted += 1
            else:
                coils_pending += 1
            
            # Get operator name
            operator_id = wo.get("started_by")
            operator_name = "Unknown"
            if operator_id:
                user = await db.users.find_one({"id": operator_id}, {"_id": 0})
                if user:
                    operator_name = user.get("full_name", user.get("username", "Unknown"))
            
            # Get last completed step
            last_step_exec = await db.step_executions.find(
                {
                    "work_order_id": work_order_id,
                    "is_superseded": {"$ne": True}
                },
                {"_id": 0}
            ).sort("step_number", -1).limit(1).to_list(1)
            
            last_step = last_step_exec[0].get("step_number") if last_step_exec else 0
            last_step_name = f"Step {last_step}" if last_step > 0 else "Not Started"
            
            # Build coil detail entry
            coil_detail = {
                "coil_id": coil_id,
                "work_order_id": work_order_id,
                "status": packing_status,
                "current_step": current_step,
                "last_completed_step": last_step,
                "last_step_name": last_step_name,
                "operator_name": operator_name,
                "operator_id": operator_id,
                "started_at": wo.get("started_at"),
                "completed_at": wo.get("completed_at"),
                "assigned_mpl": wo.get("assigned_mpl"),
                "assigned_station": wo.get("assigned_station")
            }
            
            coil_details.append(coil_detail)
        
        # Calculate pending (includes PENDING + IN_PROGRESS + PAUSED, but not ABORTED)
        coils_pending_total = coils_in_progress + coils_paused + coils_pending
        
        # Calculate performance percentage
        performance_pct = 0.0
        if coils_planned > 0:
            performance_pct = round((coils_completed / coils_planned) * 100, 2)
        
        # Identify incomplete coils (IN_PROGRESS or PAUSED)
        incomplete_coils = [
            c for c in coil_details 
            if c["status"] in ["IN_PROGRESS", "PAUSED"]
        ]
        
        # Build response
        report = {
            "report_metadata": {
                "report_id": f"SHIFT-REPORT-{date}-{shift_id}",
                "date": date,
                "shift_id": shift_id,
                "shift_name": shift_name,
                "shift_start": shift_start.isoformat(),
                "shift_end": shift_end.isoformat(),
                "generated_at": datetime.utcnow().isoformat()
            },
            "shift_summary": {
                "coils_planned": coils_planned,
                "coils_completed": coils_completed,
                "coils_pending": coils_pending_total,
                "coils_in_progress": coils_in_progress,
                "coils_paused": coils_paused,
                "coils_aborted": coils_aborted,
                "performance_percentage": performance_pct
            },
            "coil_details": coil_details,
            "incomplete_coils": incomplete_coils
        }
        
        return report
        
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Invalid date format. Use YYYY-MM-DD. Error: {str(e)}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to generate shift report: {str(e)}")

# Packing Styles Management
@api_router.get("/packing-styles", response_model=List[PackingStyleConfig])
async def get_packing_styles(current_user: Dict = Depends(get_current_user)):
    styles = await db.packing_styles.find({}, {"_id": 0}).to_list(100)
    
    # Handle materials field - can be NULL, empty string, or JSON string
    for style in styles:
        materials_value = style.get('materials')
        
        # Handle NULL, None, or missing
        if materials_value is None or 'materials' not in style:
            style['materials'] = []
        # Handle JSON string
        elif isinstance(materials_value, str) and materials_value.strip():
            try:
                style['materials'] = json.loads(materials_value)
            except:
                style['materials'] = []
        # Handle empty string or any other value
        else:
            style['materials'] = []
    
    return styles

@api_router.post("/packing-styles", response_model=PackingStyleConfig)
async def create_packing_style(style_data: PackingStyleCreate, current_user: Dict = Depends(require_role([UserRole.ADMIN]))):
    # Check if code already exists
    existing = await db.packing_styles.find_one({"code": style_data.code})
    if existing:
        raise HTTPException(status_code=400, detail="Packing style code already exists")
    
    style = PackingStyleConfig(**style_data.model_dump())
    doc = style.model_dump()
    doc['created_at'] = doc['created_at'].isoformat()
    doc['updated_at'] = doc['updated_at'].isoformat()
    
    # Convert materials list to JSON string for MS SQL NVARCHAR(MAX) column
    if 'materials' in doc and isinstance(doc['materials'], list):
        doc['materials'] = json.dumps(doc['materials']) if len(doc['materials']) > 0 else None
    
    await db.packing_styles.insert_one(doc)
    
    await log_audit(current_user["sub"], "CREATE", "PACKING_STYLE", style.id, new_value=doc)
    return style

@api_router.put("/packing-styles/{style_id}", response_model=PackingStyleConfig)
async def update_packing_style(style_id: str, style_data: PackingStyleCreate, current_user: Dict = Depends(require_role([UserRole.ADMIN]))):
    existing = await db.packing_styles.find_one({"id": style_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Packing style not found")
    
    update_data = style_data.model_dump()
    update_data['updated_at'] = datetime.now(timezone.utc).isoformat()
    
    # Convert materials list to JSON string for MS SQL NVARCHAR(MAX) column
    if 'materials' in update_data and isinstance(update_data['materials'], list):
        update_data['materials'] = json.dumps(update_data['materials']) if len(update_data['materials']) > 0 else None
    
    await db.packing_styles.update_one({"id": style_id}, {"$set": update_data})
    await log_audit(current_user["sub"], "UPDATE", "PACKING_STYLE", style_id, old_value=existing, new_value=update_data)
    
    updated = await db.packing_styles.find_one({"id": style_id}, {"_id": 0})
    
    # Decode materials JSON string to list for MS SQL (if exists)
    if 'materials' not in updated:
        updated['materials'] = []
    elif isinstance(updated.get('materials'), str):
        try:
            updated['materials'] = json.loads(updated['materials'])
        except:
            updated['materials'] = []
    
    return PackingStyleConfig(**updated)

@api_router.delete("/packing-styles/{style_id}")
async def delete_packing_style(style_id: str, current_user: Dict = Depends(require_role([UserRole.ADMIN]))):
    existing = await db.packing_styles.find_one({"id": style_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Packing style not found")
    
    await db.packing_styles.delete_one({"id": style_id})
    await log_audit(current_user["sub"], "DELETE", "PACKING_STYLE", style_id, old_value=existing)
    return {"message": "Packing style deleted"}


# ===== AUDIT LOG ENDPOINTS (ISO 27001:2022 - A.8.15) =====

@api_router.get("/audit-logs")
async def get_audit_logs(
    page: int = 1,
    limit: int = 50,
    user_id: str = None,
    action: str = None,
    entity_type: str = None,
    start_date: str = None,
    end_date: str = None,
    current_user: Dict = Depends(require_role([UserRole.ADMIN, UserRole.MANAGER]))
):
    """
    Get audit logs with pagination and filters (Admin/Manager only)
    ISO 27001:2022 - A.8.15 (Logging)
    2-year retention as per compliance requirements
    """
    # Build filter query
    query = {}
    
    if user_id:
        query["user_id"] = user_id
    
    if action:
        query["action"] = action
    
    if entity_type:
        query["entity_type"] = entity_type
    
    if start_date and end_date:
        query["timestamp"] = {
            "$gte": start_date,
            "$lte": end_date
        }
    elif start_date:
        query["timestamp"] = {"$gte": start_date}
    elif end_date:
        query["timestamp"] = {"$lte": end_date}
    
    # Get total count
    total = await db.audit_logs.count_documents(query)
    
    # Get paginated logs
    skip = (page - 1) * limit
    logs = await db.audit_logs.find(query, {"_id": 0}).sort("timestamp", -1).skip(skip).limit(limit).to_list(None)
    
    # Get user details for display
    user_ids = list(set([log["user_id"] for log in logs]))
    users = await db.users.find({"id": {"$in": user_ids}}, {"_id": 0, "id": 1, "username": 1, "full_name": 1}).to_list(None)
    user_map = {u["id"]: u for u in users}
    
    # Enrich logs with user details
    for log in logs:
        user = user_map.get(log["user_id"])
        if user:
            log["username"] = user["username"]
            log["user_full_name"] = user["full_name"]
    
    return {
        "logs": logs,
        "total": total,
        "page": page,
        "limit": limit,
        "pages": (total + limit - 1) // limit
    }

@api_router.get("/audit-logs/actions")
async def get_audit_actions(current_user: Dict = Depends(require_role([UserRole.ADMIN, UserRole.MANAGER]))):
    """Get distinct audit actions for filter dropdown"""
    actions = await db.audit_logs.distinct("action")
    return {"actions": sorted(actions)}

@api_router.get("/audit-logs/entity-types")
async def get_audit_entity_types(current_user: Dict = Depends(require_role([UserRole.ADMIN, UserRole.MANAGER]))):
    """Get distinct entity types for filter dropdown"""
    entity_types = await db.audit_logs.distinct("entity_type")
    return {"entity_types": sorted(entity_types)}

@api_router.get("/audit-logs/stats")
async def get_audit_stats(current_user: Dict = Depends(require_role([UserRole.ADMIN, UserRole.MANAGER]))):
    """Get audit log statistics"""
    total_logs = await db.audit_logs.count_documents({})
    
    # Logs by action
    actions_pipeline = [
        {"$group": {"_id": "$action", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}},
        {"$limit": 10}
    ]
    top_actions = await db.audit_logs.aggregate(actions_pipeline).to_list(None)
    
    # Logs by user
    users_pipeline = [
        {"$group": {"_id": "$user_id", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}},
        {"$limit": 10}
    ]
    top_users_data = await db.audit_logs.aggregate(users_pipeline).to_list(None)
    
    # Get user details
    user_ids = [u["_id"] for u in top_users_data]
    users = await db.users.find({"id": {"$in": user_ids}}, {"_id": 0, "id": 1, "username": 1, "full_name": 1}).to_list(None)
    user_map = {u["id"]: u for u in users}
    
    top_users = []
    for item in top_users_data:
        user = user_map.get(item["_id"])
        top_users.append({
            "user_id": item["_id"],
            "username": user["username"] if user else "Unknown",
            "full_name": user["full_name"] if user else "Unknown",
            "count": item["count"]
        })
    
    # Recent logs
    recent_logs = await db.audit_logs.find({}, {"_id": 0}).sort("timestamp", -1).limit(10).to_list(None)
    
    return {
        "total_logs": total_logs,
        "top_actions": top_actions,
        "top_users": top_users,
        "recent_logs": recent_logs
    }

@api_router.get("/packing-styles/{code}/materials")
async def get_packing_materials(code: str, current_user: Dict = Depends(get_current_user)):
    """Get materials requirement for a packing style"""
    style = await db.packing_styles.find_one({"code": code}, {"_id": 0})
    
    if not style:
        # Return default materials if style not configured
        return {
            "code": code,
            "materials": [
                {"item": "Wrapping Paper", "uom": "sheets", "quantity": 2},
                {"item": "Metal Jacket", "uom": "pcs", "quantity": 1},
                {"item": "Plastic Cap", "uom": "pcs", "quantity": 2},
                {"item": "Steel Strap", "uom": "meters", "quantity": 5}
            ]
        }
    
    # Handle materials field - can be NULL, empty string, or JSON string
    materials_value = style.get('materials')
    if materials_value is None or materials_value == '':
        materials = []
    elif isinstance(materials_value, str):
        try:
            materials = json.loads(materials_value)
        except:
            materials = []
    else:
        materials = []
    
    return {"code": code, "name": style.get("name"), "materials": materials}

# Get step data for resume/back navigation
@api_router.get("/packing/step-data/{work_order_id}")
async def get_step_data(work_order_id: str, current_user: Dict = Depends(get_current_user)):
    """Get all captured data for a work order to enable back navigation"""
    # Exclude superseded records
    scans = await db.scans.find({
        "work_order_id": work_order_id,
        "is_superseded": {"$ne": True}
    }, {"_id": 0}).to_list(100)
    
    photos = await db.photos.find({
        "work_order_id": work_order_id,
        "is_superseded": {"$ne": True}
    }, {"_id": 0}).to_list(100)
    
    weights = await db.weights.find({
        "work_order_id": work_order_id,
        "is_superseded": {"$ne": True}
    }, {"_id": 0}).to_list(100)
    
    # Get manual_data from step_executions for Step 14 (exclude superseded)
    manual_data = None
    # Use find() with sort, then get first result (find_one doesn't support sort in MS SQL)
    step_executions_list = await db.step_executions.find(
        {
            "work_order_id": work_order_id, 
            "step_number": 14,
            "$or": [
                {"is_superseded": False},
                {"is_superseded": None}
            ]
        }, 
        {"_id": 0}
    ).sort([("completed_at", -1)]).to_list(1)
    
    step_execution = step_executions_list[0] if step_executions_list else None
    if step_execution and "data" in step_execution:
        # Parse the JSON data field
        import json
        try:
            data_obj = json.loads(step_execution["data"]) if isinstance(step_execution["data"], str) else step_execution["data"]
            if "input" in data_obj and "manual_data" in data_obj["input"]:
                manual_data = data_obj["input"]["manual_data"]
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            print(f"[ERROR] Failed to parse manual_data from step_execution: {e}")
            # Fallback: try old structure for backward compatibility
            if "step_data" in step_execution and "manual_data" in step_execution["step_data"]:
                manual_data = step_execution["step_data"]["manual_data"]
    
    # ✅ NEW: Get all step_executions (exclude superseded) for timestamp tracking
    step_executions = await db.step_executions.find({
        "work_order_id": work_order_id,
        "is_superseded": {"$ne": True}
    }, {"_id": 0}).sort([("step_number", 1), ("completed_at", -1)]).to_list(100)
    
    return {
        "scans": scans,
        "photos": photos,
        "weights": weights,
        "manual_data": manual_data,
        "step_executions": step_executions  # NEW: For timestamp tracking
    }

# WebSocket
@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)

# Include router
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

@app.on_event("startup")
async def startup_db():
    """Initialize database connection on startup."""
    global db
    db = await get_database()
    logger.info(f"Database initialized: {os.environ.get('DATABASE_TYPE', 'mongodb')}")

@app.on_event("shutdown")
async def shutdown_db():
    """Close database connection on shutdown."""
    await close_database()
    logger.info("Database connection closed")