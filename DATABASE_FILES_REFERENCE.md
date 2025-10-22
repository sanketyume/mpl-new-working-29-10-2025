# MS SQL Database Files Reference

## Overview

Your backend uses a **Database Abstraction Layer** that allows switching between MongoDB and MS SQL without changing the main application code.

---

## 📁 Database Files Structure

```
/app/backend/
├── server.py                           # Main application (uses database abstraction)
└── database/                           # Database abstraction layer
    ├── __init__.py                     # Package exports
    ├── base_repository.py              # Abstract interfaces
    ├── db_factory.py                   # Database selector (MongoDB vs MS SQL)
    ├── mongodb_repository.py           # MongoDB implementation
    └── mssql_repository.py            # MS SQL implementation ⭐ (YOUR FILE)
```

---

## 🎯 Main MS SQL File

### **File**: `/app/backend/database/mssql_repository.py`

**Size**: 548 lines  
**Purpose**: Complete MS SQL Server implementation

**What it contains**:

1. **QueryTranslator Class** (Lines 14-110)
   - Converts MongoDB queries to SQL
   - Handles operators: `$eq`, `$ne`, `$gt`, `$gte`, `$lt`, `$lte`, `$in`, `$nin`, `$regex`, `$exists`, `$and`, `$or`
   - Example:
     ```python
     # MongoDB: {"username": "admin"}
     # SQL:     WHERE username = 'admin'
     ```

2. **SQLCursorWrapper Class** (Lines 113-150)
   - Provides Motor (MongoDB) cursor compatibility
   - Methods: `.to_list()`, `.sort()`, `.skip()`, `.limit()`

3. **MSSQLCollectionRepository Class** (Lines 153-380)
   - Implements CRUD operations for MS SQL
   - Methods:
     - `find_one()` - Find single record
     - `find()` - Find multiple records
     - `insert_one()` - Insert single record
     - `insert_many()` - Insert multiple records
     - `update_one()` - Update single record
     - `update_many()` - Update multiple records
     - `delete_one()` - Delete single record
     - `delete_many()` - Delete multiple records
     - `count_documents()` - Count records
     - `aggregate()` - Aggregation (simplified)

4. **MSSQLDatabase Class** (Lines 383-548)
   - Main MS SQL database class
   - Connection management using `pymssql`
   - Table name mapping (MongoDB collections → SQL tables)
   - Collection property accessors (users, shifts, etc.)

---

## 🔧 Supporting Files

### 1. **Base Repository** (`/app/backend/database/base_repository.py`)
**Purpose**: Abstract interfaces that both MongoDB and MS SQL implement

**Key Classes**:
- `CollectionRepository` - Interface for collection operations
- `BaseDatabase` - Interface for database connection

**Why it matters**: Ensures both databases provide the same methods

---

### 2. **Database Factory** (`/app/backend/database/db_factory.py`)
**Purpose**: Selects which database to use based on `.env` configuration

**Key Function**:
```python
async def get_database() -> BaseDatabase:
    database_type = os.environ.get('DATABASE_TYPE', 'mongodb').lower()
    
    if database_type == 'mongodb':
        return MongoDatabase(...)
    elif database_type == 'mssql':
        return MSSQLDatabase(...)  # ← Returns MS SQL when configured
```

**Why it matters**: This is what reads your `.env` and decides which database to use

---

### 3. **MongoDB Repository** (`/app/backend/database/mongodb_repository.py`)
**Purpose**: MongoDB implementation (for comparison)

**Why it matters**: Shows the parallel structure - both implement the same interface

---

### 4. **Package Init** (`/app/backend/database/__init__.py`)
**Purpose**: Exports the main functions

```python
from .db_factory import get_database, close_database
__all__ = ['get_database', 'close_database']
```

---

## 🔍 How It Works

### Connection Flow:

```
1. Application starts
   ↓
2. server.py calls: db = await get_database()
   ↓
3. db_factory.py reads: DATABASE_TYPE from .env
   ↓
4. If "mssql" → Creates MSSQLDatabase instance
   ↓
5. MSSQLDatabase connects to: 223.178.218.34:301
   ↓
6. Application uses: db.users.find_one({"username": "admin"})
   ↓
7. mssql_repository.py:
   - Translates to: SELECT * FROM Users WHERE username = 'admin'
   - Executes query
   - Returns result
```

---

## 📝 Example: How a Query Works

### Application Code (server.py):
```python
user = await db.users.find_one({"username": "admin"})
```

### What Happens in mssql_repository.py:

**Step 1: Query Translation**
```python
# QueryTranslator.translate_query() converts:
{"username": "admin"}
# To:
"username = %s", ["admin"]
```

**Step 2: SQL Generation**
```python
# MSSQLCollectionRepository.find_one() creates:
sql = "SELECT * FROM Users WHERE username = %s"
parameters = ["admin"]
```

**Step 3: Execution**
```python
# Executes query using pymssql:
conn = pymssql.connect(server='223.178.218.34', port=301, ...)
cursor = conn.cursor(as_dict=True)
cursor.execute(sql, parameters)
row = cursor.fetchone()
conn.close()
return row
```

---

## 🎨 Table Name Mapping

MS SQL uses different naming conventions. The mapping is defined in `MSSQLDatabase.TABLE_MAPPING`:

| MongoDB Collection | MS SQL Table |
|-------------------|-------------|
| `users` | `Users` |
| `work_orders` | `WorkOrders` |
| `stations` | `Stations` |
| `shifts` | `Shifts` |
| `shift_settings` | `ShiftSettings` |
| `coils` | `Coils` |
| `packing_styles` | `PackingStyles` |
| `step_executions` | `StepExecutions` |
| `scans` | `Scans` |
| `photos` | `Photos` |
| `weights` | `Weights` |
| `fg_labels` | `FGLabels` |
| `audit_logs` | `AuditLogs` |
| `password_history` | `PasswordHistory` |

---

## 🔧 Key Components in mssql_repository.py

### 1. Connection Management
```python
def _create_connection(self):
    """Create a new pymssql connection."""
    return pymssql.connect(
        server=self.server,          # 223.178.218.34
        port=self.port,              # 301
        database=self.database,      # MPLCoilPackingStation
        user=self.username,          # sa
        password=self.password,      # Welcome123#
        timeout=30
    )
```

### 2. Async Wrapper
```python
async def find_one(self, query, projection=None):
    def _execute():
        conn = self.conn_factory()
        cursor = conn.cursor(as_dict=True)
        cursor.execute(sql, parameters)
        row = cursor.fetchone()
        conn.close()
        return row
    
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _execute)
```

Why? Because `pymssql` is synchronous, but FastAPI needs async operations.

### 3. Query Translation Examples

**Simple Equality**:
```python
# Input:  {"username": "admin"}
# Output: "username = %s", ["admin"]
```

**Comparison Operators**:
```python
# Input:  {"age": {"$gte": 18}}
# Output: "age >= %s", [18]
```

**Boolean Filters**:
```python
# Input:  {"is_active": True}
# Output: "is_active = %s", [True]  # Converted to 1 in SQL
```

**Multiple Conditions**:
```python
# Input:  {"username": "admin", "status": "ACTIVE"}
# Output: "username = %s AND status = %s", ["admin", "ACTIVE"]
```

---

## 📊 File Sizes

| File | Lines | Size | Purpose |
|------|-------|------|---------|
| `mssql_repository.py` | 548 | 22 KB | MS SQL implementation ⭐ |
| `mongodb_repository.py` | 181 | 7.3 KB | MongoDB implementation |
| `base_repository.py` | 145 | 4.6 KB | Abstract interfaces |
| `db_factory.py` | 82 | 2.8 KB | Database selector |
| `__init__.py` | 4 | 128 B | Package exports |

---

## 🚀 Where Your Changes Go

**If you want to modify MS SQL behavior**, edit:
```
/app/backend/database/mssql_repository.py
```

**Common modifications**:
1. **Add new query operators** → `QueryTranslator.translate_query()`
2. **Change connection settings** → `MSSQLDatabase._create_connection()`
3. **Add connection pooling** → `MSSQLDatabase.__init__()`
4. **Custom table mappings** → `MSSQLDatabase.TABLE_MAPPING`
5. **Optimize queries** → `MSSQLCollectionRepository` methods

---

## 🔍 Debugging MS SQL Issues

### Check Logs:
```bash
tail -100 /var/log/supervisor/backend.err.log
```

### Test Connection:
```python
import pymssql
conn = pymssql.connect(
    server='223.178.218.34',
    port=301,
    user='sa',
    password='Welcome123#',
    database='MPLCoilPackingStation'
)
print("✅ Connected!")
conn.close()
```

### View Generated SQL:
Add print statements in `mssql_repository.py`:
```python
async def find_one(self, query, projection=None):
    where_clause, parameters = QueryTranslator.translate_query(query, self.table_name)
    # Add this:
    print(f"SQL: SELECT * FROM {self.table_name} WHERE {where_clause}")
    print(f"Parameters: {parameters}")
    ...
```

---

## 📚 Related Files

| File | Purpose |
|------|---------|
| `/app/backend/.env` | Database configuration |
| `/app/backend/server.py` | Main application (uses database) |
| `/app/MSSQL_SCHEMA.sql` | MS SQL table definitions |
| `/tmp/migrate_mongo_to_mssql.py` | Data migration script |
| `/tmp/create_mssql_schema.py` | Schema creation script |

---

## 💡 Key Takeaways

1. **Main File**: `/app/backend/database/mssql_repository.py` (548 lines)
2. **What it does**: Translates MongoDB-style queries to SQL and executes them
3. **Connection**: Uses `pymssql` to connect to your SQL Server (223.178.218.34:301)
4. **Integration**: Transparent - `server.py` doesn't know which database it's using
5. **Tested**: ✅ All CRUD operations verified and working

---

## 🎯 Quick Reference

**View the file**:
```bash
cat /app/backend/database/mssql_repository.py
```

**Edit the file**:
```bash
nano /app/backend/database/mssql_repository.py
```

**After changes**:
```bash
sudo supervisorctl restart backend
```

**Check if using MS SQL**:
```bash
tail -20 /var/log/supervisor/backend.err.log | grep "Database initialized"
# Should show: Database initialized: mssql
```

---

**Your MS SQL database file is: `/app/backend/database/mssql_repository.py`** 🎉
