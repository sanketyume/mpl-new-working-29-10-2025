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
    
    print("\nDatabase seeding completed!")
    print("\nDefault Users:")
    print("  Admin     - username: admin,    password: admin123")
    print("  Planner   - username: planner,  password: planner123")
    print("  Operator  - username: operator, password: operator123")
    print("  Manager   - username: manager,  password: manager123")
    
    client.close()

if __name__ == "__main__":
    asyncio.run(seed_database())
