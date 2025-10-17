#!/usr/bin/env python3
"""
Cleanup script to remove duplicate work orders for the same coil
Keeps the most recent work order for each coil
"""

import asyncio
from motor.motor_asyncio import AsyncIOMotorClient
import os
from dotenv import load_dotenv
from pathlib import Path

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

async def cleanup_duplicates():
    mongo_url = os.environ['MONGO_URL']
    client = AsyncIOMotorClient(mongo_url)
    db = client[os.environ['DB_NAME']]
    
    print("🔍 Finding duplicate work orders...")
    
    # Find all work orders grouped by coil_id
    pipeline = [
        {
            "$match": {
                "packing_status": {"$in": ["NOT_STARTED", "IN_PROGRESS", "PAUSED"]}
            }
        },
        {
            "$group": {
                "_id": "$coil_id",
                "count": {"$sum": 1},
                "work_orders": {"$push": "$$ROOT"}
            }
        },
        {
            "$match": {
                "count": {"$gt": 1}
            }
        }
    ]
    
    duplicates = await db.work_orders.aggregate(pipeline).to_list(None)
    
    if not duplicates:
        print("✅ No duplicate work orders found!")
        return
    
    print(f"⚠️  Found {len(duplicates)} coils with duplicate work orders:\n")
    
    for dup in duplicates:
        coil_id = dup["_id"]
        work_orders = dup["work_orders"]
        print(f"Coil {coil_id}: {len(work_orders)} work orders")
        
        # Sort by created_at to keep the oldest one (first assigned)
        # Or by updated_at to keep the most recently modified
        work_orders.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        
        # Keep the first one (most recent), delete the rest
        keep_wo = work_orders[0]
        delete_wos = work_orders[1:]
        
        print(f"  ✓ Keeping: {keep_wo['id']} (Status: {keep_wo['packing_status']}, Created: {keep_wo.get('created_at', 'N/A')})")
        
        for wo in delete_wos:
            print(f"  ✗ Deleting: {wo['id']} (Status: {wo['packing_status']}, Created: {wo.get('created_at', 'N/A')})")
            
            # Delete the work order
            await db.work_orders.delete_one({"id": wo["id"]})
            
            # If this work order was IN_PROGRESS, release the station
            if wo["packing_status"] == "IN_PROGRESS" and wo.get("assigned_station"):
                await db.stations.update_one(
                    {
                        "mpl": wo.get("assigned_mpl"),
                        "station_code": wo.get("assigned_station"),
                        "current_work_order_id": wo["id"]
                    },
                    {
                        "$set": {
                            "state": "IDLE",
                            "current_work_order_id": None,
                            "current_coil_id": None,
                            "operator_id": None
                        }
                    }
                )
                print(f"    → Released station {wo.get('assigned_mpl')}-{wo.get('assigned_station')}")
        
        print()
    
    print(f"✅ Cleanup complete! Removed {sum(len(d['work_orders']) - 1 for d in duplicates)} duplicate work orders.")

if __name__ == "__main__":
    asyncio.run(cleanup_duplicates())
