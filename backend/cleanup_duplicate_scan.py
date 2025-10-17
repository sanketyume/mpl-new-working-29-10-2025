#!/usr/bin/env python3
"""Clean up duplicate Step 3 scan"""

import asyncio
from motor.motor_asyncio import AsyncIOMotorClient
import os
from dotenv import load_dotenv
from pathlib import Path

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

async def cleanup():
    mongo_url = os.environ['MONGO_URL']
    client = AsyncIOMotorClient(mongo_url)
    db = client[os.environ['DB_NAME']]
    
    # Delete the duplicate scan from the other work order
    result = await db.scans.delete_many({
        "work_order_id": "f8038f22-9696-416a-9454-5411cfccdbef",
        "step_number": 3
    })
    
    print(f"✅ Deleted {result.deleted_count} duplicate scan(s)")

if __name__ == "__main__":
    asyncio.run(cleanup())
