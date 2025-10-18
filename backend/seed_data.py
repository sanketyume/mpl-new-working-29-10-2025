import asyncio
import os
from motor.motor_asyncio import AsyncIOMotorClient
from dotenv import load_dotenv
from pathlib import Path
import bcrypt
from datetime import datetime, timezone

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

mongo_url = os.environ['MONGO_URL']
db_name = os.environ['DB_NAME']

async def seed_database():
    client = AsyncIOMotorClient(mongo_url)
    db = client[db_name]
    
    print("Seeding database...")
    
    # Create default admin user
    existing_admin = await db.users.find_one({"username": "admin"})
    if not existing_admin:
        hashed_password = bcrypt.hashpw("admin123".encode('utf-8'), bcrypt.gensalt())
        admin_user = {
            "id": "admin-001",
            "username": "admin",
            "password_hash": hashed_password.decode('utf-8'),
            "role": "ADMIN",
            "full_name": "System Administrator",
            "status": "ACTIVE",
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        await db.users.insert_one(admin_user)
        print("✓ Created admin user (username: admin, password: admin123)")
    
    # Create planner user
    existing_planner = await db.users.find_one({"username": "planner"})
    if not existing_planner:
        hashed_password = bcrypt.hashpw("planner123".encode('utf-8'), bcrypt.gensalt())
        planner_user = {
            "id": "planner-001",
            "username": "planner",
            "password_hash": hashed_password.decode('utf-8'),
            "role": "PLANNER",
            "full_name": "Production Planner",
            "status": "ACTIVE",
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        await db.users.insert_one(planner_user)
        print("✓ Created planner user (username: planner, password: planner123)")
    
    # Create operator user
    existing_operator = await db.users.find_one({"username": "operator"})
    if not existing_operator:
        hashed_password = bcrypt.hashpw("operator123".encode('utf-8'), bcrypt.gensalt())
        operator_user = {
            "id": "operator-001",
            "username": "operator",
            "password_hash": hashed_password.decode('utf-8'),
            "role": "OPERATOR",
            "full_name": "Line Operator",
            "status": "ACTIVE",
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        await db.users.insert_one(operator_user)
        print("✓ Created operator user (username: operator, password: operator123)")
    
    # Create manager user
    existing_manager = await db.users.find_one({"username": "manager"})
    if not existing_manager:
        hashed_password = bcrypt.hashpw("manager123".encode('utf-8'), bcrypt.gensalt())
        manager_user = {
            "id": "manager-001",
            "username": "manager",
            "password_hash": hashed_password.decode('utf-8'),
            "role": "MANAGER",
            "full_name": "Production Manager",
            "status": "ACTIVE",
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        await db.users.insert_one(manager_user)
        print("✓ Created manager user (username: manager, password: manager123)")
    
    # Create default packing styles
    default_styles = [
        {
            "id": "style-dom1",
            "code": "DOM1",
            "name": "Domestic Standard",
            "description": "Standard domestic packing with basic materials",
            "materials": [
                {"item": "Wrapping Paper", "uom": "sheets", "quantity": 2},
                {"item": "Metal Jacket", "uom": "pcs", "quantity": 1},
                {"item": "Plastic Cap", "uom": "pcs", "quantity": 2},
                {"item": "Steel Strap", "uom": "meters", "quantity": 5}
            ],
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        },
        {
            "id": "style-dom2",
            "code": "DOM2",
            "name": "Domestic Premium",
            "description": "Premium domestic packing with additional protection",
            "materials": [
                {"item": "Wrapping Paper", "uom": "sheets", "quantity": 3},
                {"item": "Metal Jacket", "uom": "pcs", "quantity": 1},
                {"item": "Plastic Cap", "uom": "pcs", "quantity": 2},
                {"item": "Steel Strap", "uom": "meters", "quantity": 8},
                {"item": "VCI Paper", "uom": "sheets", "quantity": 2}
            ],
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        },
        {
            "id": "style-exp1",
            "code": "EXP1",
            "name": "Export Standard",
            "description": "Export packing with weather protection",
            "materials": [
                {"item": "Wrapping Paper", "uom": "sheets", "quantity": 4},
                {"item": "Metal Jacket", "uom": "pcs", "quantity": 1},
                {"item": "Plastic Cap", "uom": "pcs", "quantity": 4},
                {"item": "Steel Strap", "uom": "meters", "quantity": 10},
                {"item": "VCI Paper", "uom": "sheets", "quantity": 3},
                {"item": "Waterproof Cover", "uom": "pcs", "quantity": 1}
            ],
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        }
    ]
    
    for style in default_styles:
        existing_style = await db.packing_styles.find_one({"code": style["code"]})
        if not existing_style:
            await db.packing_styles.insert_one(style)
            print(f"✓ Created packing style: {style['code']} - {style['name']}")
    
    # Create default shifts
    default_shifts = [
        {
            "id": "shift-a",
            "name": "Shift-A",
            "start_time": "06:00",
            "end_time": "14:00",
            "is_active": True,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        },
        {
            "id": "shift-b",
            "name": "Shift-B",
            "start_time": "14:00",
            "end_time": "22:00",
            "is_active": True,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        },
        {
            "id": "shift-c",
            "name": "Shift-C",
            "start_time": "22:00",
            "end_time": "06:00",
            "is_active": True,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        }
    ]
    
    for shift in default_shifts:
        existing_shift = await db.shifts.find_one({"name": shift["name"]})
        if not existing_shift:
            await db.shifts.insert_one(shift)
            print(f"✓ Created shift: {shift['name']} ({shift['start_time']} - {shift['end_time']})")
    
    # Create default shift settings
    existing_settings = await db.shift_settings.find_one({"id": "shift_settings"})
    if not existing_settings:
        shift_settings = {
            "id": "shift_settings",
            "allow_overlap": False,
            "updated_at": datetime.now(timezone.utc).isoformat()
        }
        await db.shift_settings.insert_one(shift_settings)
        print("✓ Created default shift settings (overlap disabled)")
    
    print("\nDatabase seeding completed!")
    print("\nDefault Users:")
    print("  Admin     - username: admin,    password: admin123")
    print("  Planner   - username: planner,  password: planner123")
    print("  Operator  - username: operator, password: operator123")
    print("  Manager   - username: manager,  password: manager123")
    
    client.close()

if __name__ == "__main__":
    asyncio.run(seed_database())
