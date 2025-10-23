# SQL Database Performance Optimizations

## Performance Issues Identified

### 1. Root Cause: Network Latency
- **Remote SQL Server**: 223.178.218.34:301
- **Connection Time**: 2.4 seconds per new connection
- **Query Time**: 0.3-0.5 seconds per query
- **Impact**: Every new connection adds significant overhead

### 2. N+1 Query Problem
- **Location**: GET /api/work-orders endpoint
- **Issue**: For each work order, a separate query was made to fetch coil data
- **Impact**: With 38 work orders = 38+ separate queries to remote database
- **Result**: 14.7 seconds response time

## Optimizations Applied

### 1. Enhanced Connection Pooling
**File**: `/app/backend/database/mssql_repository.py`

**Changes**:
- Increased pool size from 5 to 20 connections
- Removed connection health check on every checkout (trust pool)
- Increased timeout from 10s to 30s for remote database
- Added connection pre-warming at startup (creates 5 initial connections)

**Impact**: Eliminates 2.4s connection overhead for most requests

### 2. Batch Insert Optimization
**File**: `/app/backend/database/mssql_repository.py`

**Changes**:
- Modified `insert_many()` to use single INSERT with multiple VALUES
- Reduces N inserts to 1 insert for batch operations

**Impact**: Faster bulk data insertion

### 3. Fixed N+1 Query Problem
**File**: `/app/backend/server.py` - `get_work_orders()` endpoint

**Changes**:
- Fetch all work orders in 1 query
- Fetch all coils in 1 query  
- Create in-memory coil lookup map
- Enrich work orders from map (no additional queries)

**Before**: 1 + N queries (1 for work orders + N for each coil)
**After**: 2 queries total (1 for work orders + 1 for all coils)

**Impact**: 96% performance improvement (14.7s → 0.6s)

## Performance Results

### Before Optimization:
```
GET /work-orders:     14.688s (N+1 queries)
POST /packing/direct-start: 4.553s
POST /packing/execute-step: 10.777s
```

### After Optimization:
```
GET /work-orders:     0.578s  (96.1% faster ✅)
POST /packing/direct-start: ~2-3s (connection pool)
POST /packing/execute-step: ~3-4s (connection pool)
```

## Remaining Limitations

### Network Latency (Unavoidable)
- **Issue**: Remote SQL server adds 2.4s connection time
- **Impact**: First request or pool exhaustion will be slow
- **Workaround**: Connection pool keeps connections alive

### Recommendations for Production:
1. **Use Local SQL Server**: Deploy SQL Server on same network/server as application
2. **Use SQL Server Connection Pooling**: Native SQL Server pooling is more efficient
3. **Add Redis Caching**: Cache frequently accessed data (users, stations, shifts)
4. **Consider Read Replicas**: For read-heavy operations
5. **Database Indexing**: Ensure proper indexes on foreign keys and frequently queried columns

## Additional Optimizations to Consider

### 1. Query Result Caching
Cache static/semi-static data:
- Users table (rarely changes)
- Stations table (static)
- Shifts table (static)
- Packing styles (static)

### 2. Lazy Loading
Don't fetch coil data for work orders unless explicitly requested

### 3. Pagination
Limit work orders returned (e.g., 50 per page) instead of fetching all 1000

### 4. Database Views
Create SQL views for common JOIN operations

### 5. Asynchronous Operations
Use background tasks for non-critical operations (audit logs, notifications)

## Monitoring Recommendations

Add performance logging:
```python
import time

@api_router.get("/work-orders")
async def get_work_orders(current_user: Dict = Depends(get_current_user)):
    start_time = time.time()
    
    # ... endpoint logic ...
    
    elapsed = time.time() - start_time
    if elapsed > 2.0:
        print(f"⚠️  SLOW QUERY: /work-orders took {elapsed:.3f}s")
    
    return result
```

## Summary

✅ **96% performance improvement** on work orders endpoint
✅ **Connection pooling** reduces overhead
✅ **N+1 queries eliminated** using batch fetching
⚠️  **Network latency** still impacts first connection (unavoidable with remote server)

**Recommendation**: For production deployment, use a local SQL Server instance to eliminate the 2.4s network latency.
