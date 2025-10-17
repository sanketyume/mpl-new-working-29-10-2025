# Configuration for MPL Packing System

# Weight Tolerance Configuration
WEIGHT_TOLERANCE = {
    "floor_rules": {
        "gross_must_exceed_net": True,  # Hard block: gross ≥ net
        "minimum_delta_kg": 2.0,  # Minimum packaging weight
    },
    "tolerance_bands": [
        {
            "net_weight_max_kg": 2000,
            "delta_min_kg": 2.0,
            "delta_max_kg": 40.0,
            "description": "Light coils (≤2t)"
        },
        {
            "net_weight_max_kg": 5000,
            "delta_min_kg": 2.0,
            "delta_max_kg": 60.0,
            "description": "Medium coils (2-5t)"
        },
        {
            "net_weight_max_kg": 999999,  # Effectively unlimited
            "delta_min_kg": 2.0,
            "delta_max_kg": 80.0,
            "description": "Heavy coils (>5t)"
        }
    ],
    "percentage_guard": {
        "enabled": True,
        "max_delta_percent": 2.0,  # Δ ≤ 2% of net
    }
}

# Barcode Uniqueness Configuration
BARCODE_UNIQUENESS = {
    "retention_days": 2,  # 2 days as per Phase 1 requirements
    "scope": "PLANT_WIDE",  # Check across all MPLs
    "check_types": ["COIL", "FG"],  # Which barcode types to enforce uniqueness
}

# Station Locking Configuration
STATION_LOCKING = {
    "hard_block": True,  # Prevent new sessions on occupied stations
    "allow_takeover": True,  # Supervisor can force takeover
    "auto_unlock_on_complete": True,  # Auto-unlock at Step 27
}

# Supervisor PIN Configuration
SUPERVISOR_PIN = {
    "default_pin": "0000",
    "required_for_override": True,
    "required_for_takeover": True,
}

# Multi-Scan Configuration
MULTI_SCAN_STEPS = {
    8: {
        "required_scans": 3,
        "scan_types": ["OD", "ID", "STATION"],
        "description": "OD on coil + ID on board + Station board",
        "order_enforced": False,
    },
    15: {
        "required_scans": 2,
        "scan_types": ["JACKET", "OD"],
        "description": "Metal Jacket + OD on coil",
        "order_enforced": False,
    },
    20: {
        "required_scans": 2,
        "scan_types": ["JACKET", "WEIGHT"],
        "description": "Jacket + Gross Weight",
        "order_enforced": False,
    },
    23: {
        "required_scans": 2,
        "scan_types": ["FG", "JACKET"],
        "description": "FG Sticker + Jacket",
        "order_enforced": False,
    }
}
