# Implementation Plan: Enhanced Navigation, Station Release & Weighing Station

## User Requirements Summary

### 1. Enhanced Navigation with Data Persistence ✓ (Mostly Complete)
- Each step allows going back to previous step
- Display last actions (barcodes scanned, images taken, manual entries) when user returns
- User can edit/change and proceed further
- **Status**: Already implemented via `loadPreviousStepData()` in frontend and step-data endpoints in backend

### 2. Station Release Logic (NEW) 🆕
**Requirement**: "If MPL MPS barcode is being changed either in step 2 or step 9 (after validation), the earlier occupied placeholders of MPS shall be released to other coils."

**Analysis**: 
- "MPS" likely refers to **Station** (MPL-Station combination)
- Step 2: Station barcode is initially scanned
- Step 8: User can scan a different STATION barcode (tri-scan: ID + STATION + OD)
- Step 9: Validation step - if station changed in Step 8, need to release old station and lock new station

**Current Implementation**:
- Step 8 already detects station changes and shows warning message
- Step 9 partially handles this but needs enhancement for explicit station release

**Implementation Needed**:
- ✅ Step 8: Already detects station change (comparing Step 2 vs Step 8 station barcodes)
- 🆕 Step 9: Add explicit logic to:
  - Release old station (set to IDLE, clear work_order_id)
  - Lock new station (set to OCCUPIED, assign work_order_id)
  - Update work order with new station assignment

### 3. Weighing Station Selection (NEW) 🆕
**Requirement**: "Likewise for weight in step 4 and step 20, add a field to select the weighing station at which the weight is being taken in frontend and integrate in the backend as well and save in SQL Database as well. This will be required later for FG Label printing in step 22 and reporting also."

**Implementation Needed**:
- 🆕 SQL Schema: Add `weighing_station` field to `Weights` table
- 🆕 Backend Step 4: Accept and validate `weighing_station` parameter
- 🆕 Backend Step 20: Accept and validate `weighing_station` parameter  
- 🆕 Frontend Step 4: Add weighing station dropdown/selector UI
- 🆕 Frontend Step 20: Add weighing station dropdown/selector UI
- 🆕 Data Model: Update Pydantic models to include `weighing_station`

---

## Implementation Phases

### Phase 1: Database Schema Updates
**Goal**: Add weighing_station field to Weights table

**Tasks**:
1. Create SQL migration script to add `weighing_station` column
   - Column: `weighing_station VARCHAR(50)`
   - Nullable initially (for backward compatibility)
2. Update `MSSQL_SCHEMA.sql` documentation
3. Run migration on database

**Files**:
- `/app/ALTER_WEIGHTS_TABLE.sql` (NEW)
- `/app/MSSQL_SCHEMA.sql` (UPDATE)

---

### Phase 2: Backend Implementation

#### 2.1 Station Release Logic (Step 9)
**Goal**: Implement explicit station release when station changes between Step 2 and Step 8

**Tasks**:
1. Enhance Step 9 validation logic:
   - Compare Step 2 station barcode vs Step 8 station barcode
   - If different:
     - Release old station (MPL + station_code from Step 2)
     - Lock new station (MPL + station_code from Step 8)
     - Update work order `assigned_station` field
     - Log station reassignment in audit trail
   - If same: no action needed (station already locked)

**Files**:
- `/app/backend/server.py` - Step 9 logic (around line 3303)

**Implementation Details**:
```python
# In Step 9 validation
step2_scan = await db.scans.find_one({"work_order_id": ..., "step_number": 2})
step8_station_scan = await db.scans.find_one({
    "work_order_id": ..., 
    "step_number": 8,
    "scan_type": "STATION"
})

if step2_scan and step8_station_scan:
    if step2_scan["barcode"] != step8_station_scan["barcode"]:
        # Station changed - need to release old and lock new
        old_station_barcode = step2_scan["barcode"]
        new_station_barcode = step8_station_scan["barcode"]
        
        # Release old station
        # Lock new station
        # Update work order
        # Log audit
```

#### 2.2 Weighing Station Field (Steps 4 & 20)
**Goal**: Accept and store weighing_station for weight measurements

**Tasks**:
1. Update Pydantic model `StepExecution`:
   - No changes needed (uses flexible `data: Dict`)
2. Step 4 logic:
   - Accept `data.weighing_station` parameter
   - Validate weighing_station is not empty
   - Store in weights record
3. Step 20 logic:
   - Accept `data.weighing_station` parameter  
   - Validate weighing_station is not empty
   - Store in weights record
4. Update weight insertion code to include `weighing_station` field

**Files**:
- `/app/backend/server.py` - Step 4 logic (around line 3105)
- `/app/backend/server.py` - Step 20 logic (around line 3979)

**Implementation Details**:
```python
# Step 4
if step_data.step_number == 4:
    weighing_station = step_data.data.get("weighing_station")
    if not weighing_station:
        raise HTTPException(status_code=400, detail="Weighing station is required")
    
    weight_value = step_data.data.get("weight")
    # ... existing validation ...
    
    weight_doc = {
        "id": str(uuid.uuid4()),
        "work_order_id": step_data.work_order_id,
        "step_number": 4,
        "weight_type": "NET",
        "weight_value": float(weight_value),
        "weighing_station": weighing_station,  # NEW
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "recorded_by": wo["operator_id"]
    }
    await db.weights.insert_one(weight_doc)
```

---

### Phase 3: Frontend Implementation

#### 3.1 Weighing Station Selector Component
**Goal**: Add UI for selecting weighing station in Steps 4 & 20

**Tasks**:
1. Define weighing station options (e.g., "WS-1", "WS-2", "WS-3", "WS-4")
2. Add state: `weighingStation` 
3. Step 4 UI:
   - Add dropdown/select before weight input
   - Validate selection before allowing proceed
4. Step 20 UI:
   - Add dropdown/select before weight input
   - Validate selection before allowing proceed
5. Update `executeStep` to include `weighing_station` in payload

**Files**:
- `/app/frontend/src/pages/StationWorkflow.js`

**UI Design**:
```jsx
// State
const [weighingStation, setWeighingStation] = useState("");

// Weighing station options (could come from config/API)
const weighingStations = ["WS-1", "WS-2", "WS-3", "WS-4"];

// In Step 4 & 20 rendering
{currentStep === 4 && (
  <>
    <select 
      value={weighingStation}
      onChange={(e) => setWeighingStation(e.target.value)}
      className="weighing-station-select"
    >
      <option value="">Select Weighing Station</option>
      {weighingStations.map(ws => (
        <option key={ws} value={ws}>{ws}</option>
      ))}
    </select>
    
    <input
      type="number"
      placeholder="Enter weight (tonnes)"
      value={weight}
      onChange={(e) => setWeight(e.target.value)}
    />
  </>
)}

// In executeStep
const payload = {
  work_order_id: workOrderId,
  step_number: currentStep,
  data: {
    weight: weight,
    weighing_station: weighingStation  // NEW
  }
};
```

#### 3.2 Enhanced Data Loading
**Goal**: Ensure previous weighing_station is loaded when navigating back

**Tasks**:
1. Update `loadPreviousStepData()` to extract `weighing_station` from weights
2. Populate `weighingStation` state when returning to Step 4/20

**Files**:
- `/app/frontend/src/pages/StationWorkflow.js`

---

### Phase 4: Testing

#### 4.1 Backend Testing
**Test Scenarios**:
1. **Station Release (Step 9)**:
   - Start packing at Station A
   - In Step 8, scan different Station B barcode
   - Execute Step 9 validation
   - Verify: Station A released (IDLE), Station B locked (OCCUPIED)
   - Verify: work_order.assigned_station updated to Station B
   - Verify: audit log shows station reassignment

2. **Weighing Station (Step 4)**:
   - Execute Step 4 with `weighing_station: "WS-1"` and `weight: 23.5`
   - Verify: weights record contains `weighing_station: "WS-1"`
   - Query weights table and confirm field is populated
   - Navigate back to Step 4, verify weighing_station displayed

3. **Weighing Station (Step 20)**:
   - Execute Step 20 with `weighing_station: "WS-2"` and `weight: 24.1`
   - Verify: weights record contains `weighing_station: "WS-2"`
   - Query weights table and confirm field is populated
   - Navigate back to Step 20, verify weighing_station displayed

4. **Data Persistence**:
   - Complete Steps 1-20 with various weighing stations
   - Navigate back from Step 10 to Step 4
   - Verify: previous weighing_station and weight displayed
   - Navigate back from Step 22 to Step 20
   - Verify: previous weighing_station and weight displayed

**Tool**: `deep_testing_backend_v2`

#### 4.2 Frontend Testing
**Test Scenarios**:
1. **Weighing Station UI (Step 4)**:
   - Verify dropdown displays with options WS-1, WS-2, WS-3, WS-4
   - Select WS-2, enter weight 23.6
   - Click Proceed
   - Verify: API called with correct payload

2. **Weighing Station UI (Step 20)**:
   - Verify dropdown displays with options
   - Select WS-3, enter weight 24.2
   - Click Proceed
   - Verify: API called with correct payload

3. **Validation**:
   - Try to proceed Step 4 without selecting weighing station
   - Verify: error message shown
   - Try to proceed Step 20 without selecting weighing station
   - Verify: error message shown

4. **Navigation Back**:
   - Complete Step 4 with WS-1 and 23.5t
   - Go to Step 10, then back to Step 4
   - Verify: WS-1 pre-selected in dropdown, weight 23.5 displayed

**Tool**: `auto_frontend_testing_agent`

---

## Summary of Files to Modify/Create

### New Files:
1. `/app/ALTER_WEIGHTS_TABLE.sql` - SQL migration script

### Modified Files:
1. `/app/MSSQL_SCHEMA.sql` - Update Weights table definition
2. `/app/backend/server.py`:
   - Step 4 logic: Add weighing_station handling
   - Step 9 logic: Add explicit station release/lock
   - Step 20 logic: Add weighing_station handling
3. `/app/frontend/src/pages/StationWorkflow.js`:
   - Add weighingStation state
   - Add weighing station dropdown for Steps 4 & 20
   - Update executeStep to include weighing_station
   - Update loadPreviousStepData to populate weighing_station

### Documentation:
1. `/app/test_result.md` - Update with new tasks

---

## Risk Assessment

### Low Risk:
- ✅ Weighing station field addition (backward compatible, nullable)
- ✅ Frontend dropdown UI (isolated change)

### Medium Risk:
- ⚠️ Station release logic in Step 9 (touches station locking mechanism)
  - Mitigation: Comprehensive testing with multiple scenarios
  - Fallback: Can be disabled if issues arise

### Dependencies:
- None - all changes are additive or isolated

---

## Acceptance Criteria

### Feature 1: Enhanced Navigation ✓
- [x] Users can navigate back to any previous step
- [x] Previous barcodes, weights, photos, manual entries are displayed
- [x] Users can edit and re-execute steps
- **Status**: Already implemented and tested

### Feature 2: Station Release Logic
- [ ] When station changes between Step 2 and Step 8, old station is released in Step 9
- [ ] New station is locked to work order in Step 9
- [ ] Work order `assigned_station` field updated
- [ ] Audit log records station reassignment
- [ ] No impact on workflows where station doesn't change

### Feature 3: Weighing Station Selection
- [ ] Weighing station dropdown visible in Step 4
- [ ] Weighing station dropdown visible in Step 20
- [ ] Cannot proceed without selecting weighing station
- [ ] Weighing station stored in database for both NET and GROSS weights
- [ ] Previous weighing station displayed when navigating back
- [ ] Weighing station data available for FG Label generation (Step 22)
- [ ] Weighing station data included in reports

---

## Next Steps

1. ✅ Confirm plan with user
2. ⏳ Execute Phase 1: Database schema updates
3. ⏳ Execute Phase 2: Backend implementation
4. ⏳ Execute Phase 3: Frontend implementation
5. ⏳ Execute Phase 4: Comprehensive testing
6. ⏳ Final verification and handoff
