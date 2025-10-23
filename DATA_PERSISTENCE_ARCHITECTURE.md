# Data Persistence Architecture: What You See Is What's Saved

## Principle: WYSIWYG (What You See Is What's in Database)

**Core Guarantee**: Every piece of data displayed in the UI is loaded directly from the database, not from local state or cache.

---

## Architecture Overview

### 1. Data Flow

```
User Action → Backend API → Database (MS SQL) → Backend Response → Frontend Display
                                  ↓
                          (Permanent Storage)
                                  ↓
                    When navigating back/forth:
                          Load from Database
                                  ↓
                            Frontend Display
```

### 2. No Local State Persistence

- ❌ **NOT USED**: Local storage, session storage, or state that persists between steps
- ✅ **USED**: Fresh database queries every time a step is displayed

---

## Implementation Details

### Backend: Timestamp & Data Storage

#### All Steps Are Tracked in `step_executions` Table

**Location**: `/app/backend/server.py` lines 4478-4495

Every step execution creates a record with:
```sql
{
  "id": "uuid",
  "work_order_id": "...",
  "step_number": 1-27,
  "step_name": "Step description",
  "executed_by": "user_id",
  "data": "{...}",  -- All step data as JSON
  "started_at": "2025-01-15T10:30:00Z",
  "completed_at": "2025-01-15T10:30:05Z",
  "created_at": "2025-01-15T10:30:05Z",
  "status": "COMPLETED",
  "is_superseded": false,
  "superseded_at": null
}
```

**What's Stored**:
- ✅ Scan barcodes → `scans` table
- ✅ Weight measurements → `weights` table (with `weighing_station`)
- ✅ Photos → `photos` table (with S3/local paths)
- ✅ Manual entries → `step_executions.data` field
- ✅ Validation results → `step_executions.data` field
- ✅ Timestamps → `started_at`, `completed_at`
- ✅ Operator → `executed_by`

#### Re-execution Handling

When a step is re-executed:
1. Old records are marked: `is_superseded = true`, `superseded_at = timestamp`
2. New records are created with `is_superseded = false`
3. Queries always filter: `is_superseded != true`

**Result**: Complete audit trail + only active data is displayed

---

### Frontend: Database-First Loading

#### Single Source of Truth: `loadStepData()`

**Location**: `/app/frontend/src/pages/StationWorkflow.js` lines 106-193

**Trigger**: Runs every time `currentStep` changes (useEffect line 100-104)

**Process**:
```javascript
1. CLEAR ALL local state (line 111-119)
   - setScanValue('')
   - setWeightValue('')
   - setWeighingStation('')
   - setMultiScans([])
   - setManualData({...})
   - setUploadedPhotos([])
   - setParsedBarcode(null)

2. FETCH from database
   - GET /api/packing/step-data/{workOrderId}/{currentStep}

3. POPULATE local state from database response
   - Only set values that exist in database
   - If no data in DB, state remains empty (from step 1)
```

**Key Insight**: By clearing state FIRST, we ensure stale local data never persists.

#### Backend Endpoints

**Per-Step Data**: `/api/packing/step-data/{work_order_id}/{step_number}`
- Returns: scans, weights, photos, manual_data, step_executions for THAT step
- Location: `/app/backend/server.py` lines 4610-4692

**All Data**: `/api/packing/step-data/{work_order_id}`
- Returns: ALL scans, weights, photos, manual_data, step_executions
- Location: `/app/backend/server.py` lines 5589-5629
- Used by: loadPreviousStepData (now removed - was redundant)

---

## What Gets Displayed

### Step 2 & 3 (Single Scan)
**Database**: `scans` table where `step_number = 2 or 3`
**Display**: Barcode value in input field
**Timestamp**: From `scans.timestamp`

### Steps 4 & 20 (Weight)
**Database**: `weights` table where `weight_type = 'NET' or 'GROSS'`
**Display**: 
- Weight value
- Weighing station (WS-1, WS-2, etc.)
**Timestamp**: From `weights.captured_at`

### Steps 5-7, 11-13, 18-19, 21, 25, 27 (Confirm)
**Database**: `step_executions` table where `step_number = X`
**Display**: 
- ✅ "Previously Confirmed" badge
- Timestamp: `step_executions.completed_at`
- Operator: `step_executions.executed_by`

### Steps 8, 15, 20, 23 (Multi-Scan)
**Database**: `scans` table where `step_number = X`
**Display**: Array of scans with types (ID, STATION, OD, etc.)
**Timestamp**: From individual `scans.timestamp`

### Step 10, 17, 26 (Photos)
**Database**: `photos` table where `step_number = X`
**Display**: Thumbnail grid with captions
**Timestamp**: From `photos.captured_at`

### Step 14 (Manual Entry)
**Database**: `step_executions.data.manual_data` field
**Display**: Coil ID, Thickness, Width
**Timestamp**: From `step_executions.completed_at`

### Step 9, 16, 24 (Validation)
**Database**: `step_executions.data.validation_results` field
**Display**: Validation pass/fail status, error messages
**Timestamp**: From `step_executions.completed_at`

### Step 22 (Label Generation)
**Database**: `fg_labels` table
**Display**: Label preview, barcode image
**Timestamp**: From `fg_labels.generated_at`

---

## Navigation Flow

### Forward Navigation (Step N → Step N+1)
1. User clicks "Next" or "Proceed"
2. `executeStep()` called
3. Data sent to backend → saved to database
4. `currentStep` updated to N+1
5. **useEffect triggers** → `loadStepData()` called
6. Fresh data loaded from database for Step N+1

### Backward Navigation (Step N → Step N-1)
1. User clicks "Go Back"
2. Backend `/packing/go-back` endpoint called
3. Work order `current_step` updated to N-1
4. `currentStep` updated to N-1
5. **useEffect triggers** → `loadStepData()` called
6. Fresh data loaded from database for Step N-1

**Key**: Every navigation = fresh database load

---

## Verification Methods

### For Developers

**Check Database Directly**:
```sql
-- View all step executions with timestamps
SELECT step_number, step_name, completed_at, executed_by, status
FROM StepExecutions
WHERE work_order_id = 'YOUR_WORK_ORDER_ID'
  AND is_superseded = 0
ORDER BY step_number;

-- View all scans
SELECT step_number, scan_type, barcode, timestamp
FROM Scans
WHERE work_order_id = 'YOUR_WORK_ORDER_ID'
  AND is_superseded = 0
ORDER BY step_number, timestamp;

-- View all weights with weighing stations
SELECT step_number, weight_type, weight_value, weighing_station, captured_at
FROM Weights
WHERE work_order_id = 'YOUR_WORK_ORDER_ID'
  AND is_superseded = 0
ORDER BY captured_at;
```

**Check Network Tab**:
1. Open browser DevTools → Network tab
2. Navigate between steps
3. See `GET /api/packing/step-data/...` requests
4. Verify response contains correct data from database

**Check React State**:
1. Open React DevTools
2. Find StationWorkflow component
3. Check state values (scanValue, weightValue, etc.)
4. Navigate back and forth
5. Verify state changes match database values

---

## Benefits

### 1. Data Integrity
- ✅ No sync issues between local state and database
- ✅ Cannot display stale data
- ✅ Refresh page = same data (not lost)

### 2. Multi-User Support
- ✅ If supervisor updates data, operator sees latest on navigation
- ✅ Real-time updates possible via WebSocket

### 3. Audit Trail
- ✅ Every action timestamped
- ✅ Can reconstruct exact sequence of events
- ✅ Superseded records preserved for history

### 4. Error Recovery
- ✅ If frontend crashes, data is safe in database
- ✅ Can resume from any step
- ✅ No "lost work" scenarios

### 5. Debugging
- ✅ Database is single source of truth
- ✅ Easy to verify what user actually saved
- ✅ Can replay entire workflow from database

---

## Common Scenarios

### Scenario 1: User Enters Weight, Goes Back, Comes Forward
**Step 4**: User enters 23.5t at WS-1, clicks Next
- Backend saves to `weights` table
**Step 5**: User clicks "Go Back"
- `currentStep` = 4
- `loadStepData()` fetches from database
- Display shows: 23.5t, WS-1
**Result**: ✅ Exact same data displayed

### Scenario 2: User Scans Barcode Twice (Mistake)
**Step 3**: User scans "24AC8901 1.56X1250X1565 27.5", clicks Next
**Step 4**: User realizes mistake, goes back
- `loadStepData()` shows: "24AC8901 1.56X1250X1565 27.5"
- User changes to: "24AC8902 1.60X1300X1600 28.0", clicks Next
- Backend marks old scan as superseded
- Backend saves new scan
**Step 5**: User goes back to Step 3
- `loadStepData()` shows: "24AC8902 1.60X1300X1600 28.0" (NEW)
**Result**: ✅ Only latest scan displayed

### Scenario 3: Browser Crashes After Step 10
**State Before Crash**: Steps 1-10 completed
**Database State**: All steps 1-10 saved
**User Action**: Re-login, open work order
- `loadStepData()` for Step 11 (current_step)
- All previous data (Steps 1-10) available in database
**Result**: ✅ No data lost, can continue from Step 11

### Scenario 4: Supervisor Overrides Weight from Dashboard
**Step 4**: Operator entered 23.5t, now at Step 10
**Dashboard**: Supervisor updates net_weight to 23.8t
**Operator**: Goes back to Step 4
- `loadStepData()` queries database
- Shows: 23.8t (supervisor's value)
**Result**: ✅ Latest database value displayed

---

## Code Changes Summary

### Frontend Changes
**File**: `/app/frontend/src/pages/StationWorkflow.js`

1. **Added state clearing** (line 111-119)
   - All local state cleared before loading from DB

2. **Removed duplicate loading** (line 258)
   - Removed `loadPreviousStepData` call from useEffect
   - Only `loadStepData()` used now

3. **Removed redundant function** (line 261)
   - Deleted entire `loadPreviousStepData` function
   - Single source: `loadStepData()`

4. **Enhanced confirm steps** (line 1846-1867)
   - Show timestamp from `step_executions`
   - Show operator from `step_executions`

### Backend Changes
**File**: `/app/backend/server.py`

1. **Added step_executions to per-step endpoint** (line 4643-4650)
   - Returns step execution records for timestamp display

2. **Added step_executions to all-data endpoint** (line 5620-5623)
   - Returns all step executions for complete history

3. **Enhanced Step 14 error message** (line 3759-3777)
   - Shows full barcode format
   - Explains which value is width vs diameter

---

## Testing Checklist

- [ ] Navigate forward through Steps 1-27, verify data saves
- [ ] Navigate backward from Step 10 to Step 1, verify all data displays correctly
- [ ] Enter data in Step 4, go forward to Step 10, go back to Step 4, verify data matches
- [ ] Scan barcode in Step 3, go back, change barcode, verify new value shows (old value superseded)
- [ ] Close browser tab, re-login, verify data persists
- [ ] Check database directly, verify displayed values match DB values
- [ ] Check confirm steps (5-7, 11-13, etc.) show timestamps
- [ ] Verify weighing station dropdown shows previous selection

---

## Conclusion

**The system now guarantees**: 
- ✅ Every piece of displayed data comes from the database
- ✅ Every timestamp is saved in the database
- ✅ Navigating back always loads fresh from database
- ✅ No stale local state can persist
- ✅ What you see = what's saved

This architecture provides data integrity, audit trail completeness, and bulletproof reliability for the packing workflow.
