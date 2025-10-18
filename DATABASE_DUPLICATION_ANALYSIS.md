# Database Data Flow Analysis - 27-Step Packing Process

## Current Problem: Data Duplication on Step Re-execution

### Root Cause
When a user **re-executes the same step** (e.g., goes back from Step 4 to Step 3 and scans again), the system **ALWAYS INSERTS NEW RECORDS** instead of updating/replacing existing ones. This causes:

1. **Multiple `step_executions` records** for the same step_number
2. **Multiple `scans` records** for the same step_number  
3. **Multiple `photos` records** for the same step_number
4. **Multiple `weights` records** for the same step_number
5. **Customer/Internal reports show ALL duplicates**

---

## How Data is Stored Per Step (Steps 1-27)

### Collections Used
1. **step_executions** - Metadata about step completion
2. **scans** - Barcode scans
3. **photos** - Photo captures
4. **weights** - Weight measurements

### Step-by-Step Data Flow

#### **Step 3: Identify Coil**
- **Action**: Scan coil barcode
- **Inserts**: 
  - 1x `scans` record (scan_type: "COIL", barcode, timestamp)
  - 1x `step_executions` record
- **Re-execution**: Creates **NEW scan** + **NEW step_execution** ❌

#### **Step 4: Net Weight**
- **Action**: Record net weight
- **Inserts**:
  - 1x `weights` record (weight_type: "NET", weight_value, scale_device, timestamp)
  - 1x `step_executions` record
- **Re-execution**: Creates **NEW weight** + **NEW step_execution** ❌

#### **Step 8: Multi-Scan (OD+ID+STATION)**
- **Action**: Scan 3 barcodes (OD, ID, STATION)
- **Inserts**:
  - 3x `scans` records (one per scan type)
  - 1x `step_executions` record
- **Re-execution**: Creates **3 NEW scans** + **NEW step_execution** ❌

#### **Step 10: Photo Capture**
- **Action**: Capture 2+ photos
- **Inserts**:
  - 2+ `photos` records (photo file path, timestamp)
  - 1x `step_executions` record
- **Re-execution**: Creates **NEW photos** + **NEW step_execution** ❌

#### **Step 14: Manual Data Entry**
- **Action**: Enter coil details (coilNo, thickness, width)
- **Inserts**:
  - 1x `step_executions` record (with manual_data field)
- **Re-execution**: Creates **NEW step_execution** with **NEW manual_data** ❌

#### **Step 15: Multi-Scan (JACKET+OD)**
- **Action**: Scan 2 barcodes (JACKET, OD)
- **Inserts**:
  - 2x `scans` records
  - 1x `step_executions` record
- **Re-execution**: Creates **2 NEW scans** + **NEW step_execution** ❌

#### **Step 17: Photo Capture**
- **Action**: Capture 2+ photos
- **Inserts**:
  - 2+ `photos` records
  - 1x `step_executions` record
- **Re-execution**: Creates **NEW photos** + **NEW step_execution** ❌

#### **Step 20: Multi-Scan+Weight (JACKET+GROSS)**
- **Action**: Scan 2 barcodes + record gross weight
- **Inserts**:
  - 2x `scans` records
  - 1x `weights` record (weight_type: "GROSS")
  - 1x `step_executions` record
- **Re-execution**: Creates **2 NEW scans** + **NEW weight** + **NEW step_execution** ❌

#### **Step 22: FG Label Generation**
- **Action**: Generate FG label
- **Inserts**:
  - 1x `fg_labels` record (fg_code, print_count)
  - 1x `step_executions` record
- **Re-execution**: Creates **NEW step_execution** (but uses EXISTING fg_label) ⚠️

#### **Step 23: Multi-Scan (FG+JACKET)**
- **Action**: Scan 2 barcodes (FG, JACKET)
- **Inserts**:
  - 2x `scans` records
  - 1x `step_executions` record
- **Re-execution**: Creates **2 NEW scans** + **NEW step_execution** ❌

#### **Step 26: Photo Capture**
- **Action**: Capture 2+ photos
- **Inserts**:
  - 2+ `photos` records
  - 1x `step_executions` record
- **Re-execution**: Creates **NEW photos** + **NEW step_execution** ❌

#### **Step 27: Final Audit**
- **Action**: System validation
- **Inserts**:
  - 1x `step_executions` record (with validation_results)
- **Re-execution**: Creates **NEW step_execution** with **NEW validation_results** ❌

---

## Example Scenario: User Re-executes Step 3

### Initial Execution (Step 3)
```
User scans: "24AC40001 3.6X1250X1500 23.6"

Database inserts:
1. scans collection:
   {
     "id": "scan-uuid-1",
     "work_order_id": "WO123",
     "step_number": 3,
     "scan_type": "COIL",
     "barcode": "24AC40001 3.6X1250X1500 23.6",
     "timestamp": "2025-01-15T10:00:00Z"
   }

2. step_executions collection:
   {
     "id": "step-exec-uuid-1",
     "work_order_id": "WO123",
     "step_number": 3,
     "status": "COMPLETED",
     "completed_at": "2025-01-15T10:00:00Z"
   }
```

### User Goes Back and Re-scans (Step 3 again)
```
User scans SAME barcode: "24AC40001 3.6X1250X1500 23.6"

Database inserts AGAIN:
1. scans collection:
   {
     "id": "scan-uuid-2",  ← NEW ID
     "work_order_id": "WO123",
     "step_number": 3,
     "scan_type": "COIL",
     "barcode": "24AC40001 3.6X1250X1500 23.6",
     "timestamp": "2025-01-15T10:05:00Z"  ← NEW TIMESTAMP
   }

2. step_executions collection:
   {
     "id": "step-exec-uuid-2",  ← NEW ID
     "work_order_id": "WO123",
     "step_number": 3,
     "status": "COMPLETED",
     "completed_at": "2025-01-15T10:05:00Z"  ← NEW TIMESTAMP
   }
```

### Result in Customer Report
```
Step 3: Identify Coil - Operator: John
  Last Action: 2025-01-15 10:00:00
  Barcodes: 24AC40001 3.6X1250X1500 23.6

Step 3: Identify Coil - Operator: John  ← DUPLICATE!
  Last Action: 2025-01-15 10:05:00
  Barcodes: 24AC40001 3.6X1250X1500 23.6  ← DUPLICATE!
```

---

## Current Code Pattern (All Steps)

```python
# Step 3 example (Line 2200-2209 in server.py)
scan_doc = {
    "id": str(uuid.uuid4()),  # ← Always NEW ID
    "work_order_id": step_data.work_order_id,
    "step_number": 3,
    "scan_type": "COIL",
    "barcode": barcode,
    "timestamp": datetime.now(timezone.utc).isoformat()  # ← Always NEW timestamp
}
await db.scans.insert_one(scan_doc)  # ← Always INSERT, never UPDATE

# Step Execution (Line 3343)
await db.step_executions.insert_one(step_execution_record)  # ← Always INSERT
```

---

## Solutions

### **Option 1: Replace on Re-execution (UPSERT Pattern)**
**Approach**: Delete old records before inserting new ones

```python
# Delete old scans for this step
await db.scans.delete_many({
    "work_order_id": step_data.work_order_id,
    "step_number": step_data.step_number
})

# Delete old step execution
await db.step_executions.delete_many({
    "work_order_id": step_data.work_order_id,
    "step_number": step_data.step_number
})

# Insert new data
await db.scans.insert_one(scan_doc)
await db.step_executions.insert_one(step_execution_record)
```

**Pros**: Clean data, one record per step
**Cons**: Loses audit trail of re-executions

---

### **Option 2: Keep All Records, Filter in Reports**
**Approach**: Keep duplicate records but show only LATEST in reports

```python
# In customer report endpoint
# Group by step_number and get latest
step_summary = []
for step_num in range(1, 28):
    # Get LATEST step_execution for this step
    latest_step_exec = await db.step_executions.find_one(
        {"work_order_id": work_order_id, "step_number": step_num},
        {"_id": 0},
        sort=[("completed_at", -1)]  # ← Sort by latest
    )
    
    if not latest_step_exec:
        continue
    
    latest_timestamp = latest_step_exec["completed_at"]
    
    # Get scans from SAME execution (using timestamp proximity)
    step_scans = await db.scans.find({
        "work_order_id": work_order_id,
        "step_number": step_num,
        "timestamp": {"$gte": subtract_minutes(latest_timestamp, 5)}  # Within 5 min
    }).to_list(None)
    
    # Similar for photos, weights...
```

**Pros**: Keeps audit trail, maintains history
**Cons**: More complex query logic, larger database

---

### **Option 3: Add `is_superseded` Flag**
**Approach**: Mark old records as superseded when step re-executed

```python
# Mark old step executions as superseded
await db.step_executions.update_many(
    {
        "work_order_id": step_data.work_order_id,
        "step_number": step_data.step_number,
        "is_superseded": {"$exists": False}
    },
    {"$set": {"is_superseded": True}}
)

# Mark old scans as superseded
await db.scans.update_many(
    {
        "work_order_id": step_data.work_order_id,
        "step_number": step_data.step_number,
        "is_superseded": {"$exists": False}
    },
    {"$set": {"is_superseded": True}}
)

# Insert new records (without is_superseded flag)
await db.scans.insert_one(scan_doc)
await db.step_executions.insert_one(step_execution_record)

# In reports, filter out superseded records
step_executions = await db.step_executions.find(
    {
        "work_order_id": work_order_id,
        "is_superseded": {"$ne": True}  # ← Only active records
    }
).to_list(None)
```

**Pros**: Keeps audit trail, clean reports, flexible
**Cons**: Requires schema update

---

## Recommendation

**Option 3 (is_superseded flag)** is the best approach because:

1. ✅ Maintains complete audit trail (compliance requirement)
2. ✅ Reports show clean, non-duplicate data
3. ✅ Allows reconstruction of step history if needed
4. ✅ Minimal performance impact
5. ✅ Easy to implement across all step types

---

## Impact on Steps

All steps that create records need this fix:
- ✅ Step 3, 8, 15, 20, 23 (scans)
- ✅ Step 4, 20 (weights)
- ✅ Step 10, 17, 26 (photos)
- ✅ Step 14 (manual data in step_executions)
- ✅ ALL steps (step_executions)

Total: **~27 steps affected**
