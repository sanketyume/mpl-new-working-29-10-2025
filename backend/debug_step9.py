#!/usr/bin/env python3
"""Debug script to check Step 9 validation issues"""

import asyncio
from motor.motor_asyncio import AsyncIOMotorClient
import os
from dotenv import load_dotenv
from pathlib import Path

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

async def debug_step9():
    mongo_url = os.environ['MONGO_URL']
    client = AsyncIOMotorClient(mongo_url)
    db = client[os.environ['DB_NAME']]
    
    print("🔍 Debugging Step 9 Validation Issues\n")
    
    # Find a work order at Step 9 or near it
    wo = await db.work_orders.find_one({
        "packing_status": "IN_PROGRESS",
        "current_step": {"$gte": 8, "$lte": 10}
    })
    
    if not wo:
        print("❌ No work order found near Step 9")
        wo = await db.work_orders.find_one({"packing_status": "IN_PROGRESS"})
        if wo:
            print(f"Found work order at step {wo.get('current_step')}")
        else:
            print("No IN_PROGRESS work orders found")
            return
    
    work_order_id = wo["id"]
    print(f"📋 Work Order: {work_order_id}")
    print(f"   Coil ID: {wo.get('coil_id')}")
    print(f"   Current Step: {wo.get('current_step')}")
    print(f"   MPL-Station: {wo.get('assigned_mpl')}-{wo.get('assigned_station')}")
    print(f"   FG Code: {wo.get('fg_code', 'None')}\n")
    
    # Check Step 2 scan
    step2_scan = await db.scans.find_one({"work_order_id": work_order_id, "step_number": 2})
    print(f"✓ Step 2 scan: {step2_scan['barcode'] if step2_scan else '❌ NOT FOUND'}")
    
    # Check Step 3 scan
    step3_scan = await db.scans.find_one({"work_order_id": work_order_id, "step_number": 3})
    print(f"✓ Step 3 scan: {step3_scan['barcode'][:30] if step3_scan else '❌ NOT FOUND'}...")
    
    # Check Step 4 weight
    net_weight = await db.weights.find_one({"work_order_id": work_order_id, "weight_type": "NET"})
    print(f"✓ Step 4 weight: {net_weight['weight_value']}t" if net_weight else "❌ NOT FOUND")
    
    # Check Step 8 scans
    step8_scans = await db.scans.find({"work_order_id": work_order_id, "step_number": 8}, {"_id": 0}).to_list(None)
    print(f"\n📊 Step 8 Scans: {len(step8_scans)}/3")
    for scan in step8_scans:
        print(f"   - {scan['scan_type']}: {scan['barcode'][:30]}...")
    
    if len(step8_scans) == 3:
        scan_types = sorted([s["scan_type"] for s in step8_scans])
        expected = sorted(["ID", "STATION", "OD"])
        print(f"   Label types: {scan_types}")
        print(f"   Expected: {expected}")
        print(f"   Match: {'✓' if scan_types == expected else '❌'}")
        
        # Check ID == OD
        id_scan = next((s for s in step8_scans if s["scan_type"] == "ID"), None)
        od_scan = next((s for s in step8_scans if s["scan_type"] == "OD"), None)
        
        if id_scan and od_scan:
            import re
            pattern = r'^(\S+)\s+'
            id_match = re.match(pattern, id_scan["barcode"])
            od_match = re.match(pattern, od_scan["barcode"])
            
            if id_match and od_match:
                id_coil = id_match.group(1)
                od_coil = od_match.group(1)
                print(f"\n   ID coil_id: {id_coil}")
                print(f"   OD coil_id: {od_coil}")
                print(f"   ID == OD: {'✓' if id_coil == od_coil else '❌'}")
    
    # Check barcode uniqueness
    print(f"\n🔍 Barcode Uniqueness Check:")
    from datetime import datetime, timedelta, timezone
    cutoff_date = datetime.now(timezone.utc) - timedelta(days=2)
    
    for scan in step8_scans + ([step3_scan] if step3_scan else []):
        duplicates = await db.scans.find({
            "barcode": scan["barcode"],
            "timestamp": {"$gte": cutoff_date.isoformat()},
            "work_order_id": {"$ne": work_order_id}
        }).to_list(None)
        
        if duplicates:
            print(f"   ❌ {scan['scan_type']}: {scan['barcode'][:30]}... has {len(duplicates)} duplicate(s)")
            for dup in duplicates:
                print(f"      → WO: {dup['work_order_id']}, Step: {dup['step_number']}")
        else:
            print(f"   ✓ {scan['scan_type']}: Unique")
    
    # Check FG history
    print(f"\n🏷️  FG Labeling History:")
    existing_fg = await db.work_orders.find_one({
        "coil_id": wo.get("coil_id"),
        "fg_code": {"$exists": True, "$ne": None},
        "packing_status": "COMPLETED",
        "id": {"$ne": work_order_id}
    })
    
    if existing_fg:
        print(f"   ❌ Coil {wo.get('coil_id')} already has FG: {existing_fg.get('fg_code')}")
        print(f"      WO: {existing_fg['id']}, Status: {existing_fg['packing_status']}")
    else:
        print(f"   ✓ Coil {wo.get('coil_id')} is fresh (no prior FG)")
    
    # Check station lock
    print(f"\n🔒 Station Lock:")
    station = await db.stations.find_one({
        "mpl": wo.get("assigned_mpl"),
        "station_code": wo.get("assigned_station")
    })
    
    if station:
        print(f"   Station: {station['mpl']}-{station['station_code']}")
        print(f"   State: {station['state']}")
        print(f"   Current WO: {station.get('current_work_order_id')}")
        print(f"   Current Coil: {station.get('current_coil_id')}")
        print(f"   Match: {'✓' if station.get('current_work_order_id') == work_order_id else '❌'}")
    else:
        print(f"   ❌ Station not found")

if __name__ == "__main__":
    asyncio.run(debug_step9())
