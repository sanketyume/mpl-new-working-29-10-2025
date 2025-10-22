# MongoDB to MS SQL Server Migration Guide

## Overview
This guide explains how to migrate the Coil Packing System from MongoDB to MS SQL Server.

## Schema Comparison

### Key Differences

| Aspect | MongoDB | MS SQL Server |
|--------|---------|---------------|
| **ID Field** | `_id` (ObjectId) | `id` (VARCHAR/INT) |
| **Dates** | ISO String | DATETIME2 |
| **JSON Fields** | Native BSON | NVARCHAR(MAX) as JSON |
| **Arrays** | Native Arrays | JSON strings or separate tables |
| **Relationships** | Manual references | FOREIGN KEY constraints |
| **Auto-increment** | Manual UUID | IDENTITY(1,1) |

## Table Mapping

### 1. users → Users
```javascript
// MongoDB
{
  _id: ObjectId,
  id: "user-001",
  username: "admin",
  password_hash: "...",
  role: "ADMIN",
  full_name: "Admin User",
  status: "ACTIVE",
  created_at: "2024-01-01T00:00:00Z"
}
```

```sql
-- MS SQL
CREATE TABLE Users (
    id VARCHAR(50) PRIMARY KEY,
    username VARCHAR(100) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(20) NOT NULL,
    full_name NVARCHAR(200) NOT NULL,
    status VARCHAR(20) DEFAULT 'ACTIVE',
    created_at DATETIME2 DEFAULT GETUTCDATE()
);
```

### 2. work_orders → WorkOrders
```javascript
// MongoDB
{
  _id: ObjectId,
  id: "wo-001",
  coil_id: "COIL123",
  assigned_mpl: "MPL1",
  packing_status: "IN_PROGRESS",
  current_step: 5
}
```

```sql
-- MS SQL
CREATE TABLE WorkOrders (
    id VARCHAR(50) PRIMARY KEY,
    coil_id VARCHAR(100) NOT NULL,
    assigned_mpl VARCHAR(20),
    packing_status VARCHAR(20) DEFAULT 'PENDING',
    current_step INT DEFAULT 1
);
```

### 3. scans → Scans
```javascript
// MongoDB - Array of scans
{
  work_order_id: "wo-001",
  step_number: 8,
  scans: [
    { scan_type: "OD", barcode: "123" },
    { scan_type: "ID", barcode: "456" }
  ]
}
```

```sql
-- MS SQL - Separate rows
CREATE TABLE Scans (
    id INT IDENTITY(1,1) PRIMARY KEY,
    work_order_id VARCHAR(50) NOT NULL,
    step_number INT NOT NULL,
    scan_type VARCHAR(50),
    barcode VARCHAR(200) NOT NULL,
    sequence_number INT
);
```

## Code Changes Required

### 1. Database Connection

**MongoDB (Current):**
```python
from motor.motor_asyncio import AsyncIOMotorClient

mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]
```

**MS SQL Server (New):**
```python
import aioodbc
import pyodbc

# Connection string
connection_string = (
    f"DRIVER={{ODBC Driver 17 for SQL Server}};"
    f"SERVER={os.environ['SQL_SERVER']};"
    f"DATABASE={os.environ['SQL_DATABASE']};"
    f"UID={os.environ['SQL_USERNAME']};"
    f"PWD={os.environ['SQL_PASSWORD']}"
)

# Async connection pool
dsn = f'DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={server};DATABASE={database};UID={username};PWD={password}'
pool = await aioodbc.create_pool(dsn=dsn, minsize=10, maxsize=20)
```

### 2. Query Patterns

**Find One:**
```python
# MongoDB
user = await db.users.find_one({"username": "admin"})

# MS SQL
async with pool.acquire() as conn:
    async with conn.cursor() as cursor:
        await cursor.execute(
            "SELECT * FROM Users WHERE username = ?",
            ("admin",)
        )
        row = await cursor.fetchone()
        user = dict(zip([column[0] for column in cursor.description], row))
```

**Insert:**
```python
# MongoDB
await db.users.insert_one({
    "id": "user-001",
    "username": "admin",
    "role": "ADMIN"
})

# MS SQL
async with pool.acquire() as conn:
    async with conn.cursor() as cursor:
        await cursor.execute(
            "INSERT INTO Users (id, username, role) VALUES (?, ?, ?)",
            ("user-001", "admin", "ADMIN")
        )
        await conn.commit()
```

**Update:**
```python
# MongoDB
await db.users.update_one(
    {"id": user_id},
    {"$set": {"status": "INACTIVE"}}
)

# MS SQL
async with pool.acquire() as conn:
    async with conn.cursor() as cursor:
        await cursor.execute(
            "UPDATE Users SET status = ? WHERE id = ?",
            ("INACTIVE", user_id)
        )
        await conn.commit()
```

**Find Many:**
```python
# MongoDB
users = await db.users.find({"role": "ADMIN"}).to_list(None)

# MS SQL
async with pool.acquire() as conn:
    async with conn.cursor() as cursor:
        await cursor.execute("SELECT * FROM Users WHERE role = ?", ("ADMIN",))
        rows = await cursor.fetchall()
        users = [dict(zip([column[0] for column in cursor.description], row)) for row in rows]
```

**Aggregation:**
```python
# MongoDB
stats = await db.work_orders.aggregate([
    {"$match": {"packing_status": "COMPLETED"}},
    {"$group": {"_id": "$assigned_mpl", "count": {"$sum": 1}}}
]).to_list(None)

# MS SQL
async with pool.acquire() as conn:
    async with conn.cursor() as cursor:
        await cursor.execute("""
            SELECT assigned_mpl, COUNT(*) as count
            FROM WorkOrders
            WHERE packing_status = 'COMPLETED'
            GROUP BY assigned_mpl
        """)
        rows = await cursor.fetchall()
        stats = [{"_id": row[0], "count": row[1]} for row in rows]
```

### 3. JSON Fields

**Storing JSON:**
```python
# MongoDB - Native
await db.packing_styles.insert_one({
    "materials": [
        {"item": "Paper", "quantity": 2},
        {"item": "Jacket", "quantity": 1}
    ]
})

# MS SQL - JSON string
import json
materials_json = json.dumps([
    {"item": "Paper", "quantity": 2},
    {"item": "Jacket", "quantity": 1}
])
await cursor.execute(
    "INSERT INTO PackingStyles (id, code, materials) VALUES (?, ?, ?)",
    (style_id, code, materials_json)
)
```

**Reading JSON:**
```python
# MS SQL
await cursor.execute("SELECT materials FROM PackingStyles WHERE id = ?", (style_id,))
row = await cursor.fetchone()
materials = json.loads(row[0]) if row[0] else []
```

### 4. Transaction Handling

```python
# MS SQL - Transactions
async with pool.acquire() as conn:
    try:
        # Start transaction
        await conn.execute("BEGIN TRANSACTION")
        
        async with conn.cursor() as cursor:
            # Operation 1
            await cursor.execute("INSERT INTO WorkOrders (...) VALUES (...)")
            
            # Operation 2
            await cursor.execute("UPDATE Stations SET state = ? WHERE id = ?", (...))
        
        # Commit
        await conn.commit()
    except Exception as e:
        # Rollback on error
        await conn.rollback()
        raise e
```

## Migration Steps

### Step 1: Setup MS SQL Server

1. **Install MS SQL Server:**
   - Download: https://www.microsoft.com/en-us/sql-server/sql-server-downloads
   - Or use Docker: `docker run -e "ACCEPT_EULA=Y" -e "SA_PASSWORD=YourPassword123!" -p 1433:1433 mcr.microsoft.com/mssql/server:2019-latest`

2. **Install ODBC Driver:**
   ```bash
   # Ubuntu/Debian
   curl https://packages.microsoft.com/keys/microsoft.asc | sudo apt-key add -
   sudo add-apt-repository "$(wget -qO- https://packages.microsoft.com/config/ubuntu/20.04/prod.list)"
   sudo apt-get update
   sudo apt-get install -y msodbcsql17 unixodbc-dev
   
   # macOS
   brew install msodbcsql17
   ```

3. **Create Database:**
   ```bash
   sqlcmd -S localhost -U sa -P 'YourPassword123!'
   > CREATE DATABASE CoilPackingSystem;
   > GO
   ```

4. **Run Schema Script:**
   ```bash
   sqlcmd -S localhost -U sa -P 'YourPassword123!' -d CoilPackingSystem -i MSSQL_SCHEMA.sql
   ```

### Step 2: Install Python Dependencies

```bash
pip install aioodbc pyodbc
```

Update `requirements.txt`:
```
aioodbc==0.5.0
pyodbc==5.0.1
```

### Step 3: Update Environment Variables

Create `.env`:
```env
# Old MongoDB (remove)
# MONGO_URL=mongodb://localhost:27017
# DB_NAME=mpl_system

# New MS SQL Server
SQL_SERVER=localhost
SQL_PORT=1433
SQL_DATABASE=CoilPackingSystem
SQL_USERNAME=sa
SQL_PASSWORD=YourPassword123!
SQL_DRIVER=ODBC Driver 17 for SQL Server
```

### Step 4: Create Database Wrapper

Create `database.py`:
```python
import aioodbc
import os
import json
from typing import Optional, List, Dict, Any

class SQLDatabase:
    def __init__(self):
        self.pool = None
        self.connection_string = (
            f"DRIVER={{{os.environ['SQL_DRIVER']}}};"
            f"SERVER={os.environ['SQL_SERVER']},{os.environ.get('SQL_PORT', '1433')};"
            f"DATABASE={os.environ['SQL_DATABASE']};"
            f"UID={os.environ['SQL_USERNAME']};"
            f"PWD={os.environ['SQL_PASSWORD']}"
        )
    
    async def connect(self):
        self.pool = await aioodbc.create_pool(
            dsn=self.connection_string,
            minsize=5,
            maxsize=20
        )
    
    async def close(self):
        if self.pool:
            self.pool.close()
            await self.pool.wait_closed()
    
    async def fetch_one(self, query: str, params: tuple = ()) -> Optional[Dict]:
        async with self.pool.acquire() as conn:
            async with conn.cursor() as cursor:
                await cursor.execute(query, params)
                row = await cursor.fetchone()
                if row:
                    columns = [column[0] for column in cursor.description]
                    return dict(zip(columns, row))
                return None
    
    async def fetch_all(self, query: str, params: tuple = ()) -> List[Dict]:
        async with self.pool.acquire() as conn:
            async with conn.cursor() as cursor:
                await cursor.execute(query, params)
                rows = await cursor.fetchall()
                columns = [column[0] for column in cursor.description]
                return [dict(zip(columns, row)) for row in rows]
    
    async def execute(self, query: str, params: tuple = ()) -> int:
        async with self.pool.acquire() as conn:
            async with conn.cursor() as cursor:
                await cursor.execute(query, params)
                await conn.commit()
                return cursor.rowcount

# Global instance
db = SQLDatabase()
```

### Step 5: Update server.py

Replace MongoDB calls with SQL queries:

```python
# OLD
user = await db.users.find_one({"username": username})

# NEW
user = await db.fetch_one(
    "SELECT * FROM Users WHERE username = ?",
    (username,)
)
```

### Step 6: Data Migration Script

Create `migrate_mongo_to_sql.py`:
```python
import asyncio
from motor.motor_asyncio import AsyncIOMotorClient
import aioodbc
import os
import json

async def migrate():
    # Connect to MongoDB
    mongo_client = AsyncIOMotorClient(os.environ['MONGO_URL'])
    mongo_db = mongo_client[os.environ['DB_NAME']]
    
    # Connect to MS SQL
    sql_conn = await aioodbc.connect(dsn=connection_string)
    cursor = await sql_conn.cursor()
    
    # Migrate Users
    users = await mongo_db.users.find({}, {"_id": 0}).to_list(None)
    for user in users:
        await cursor.execute(
            "INSERT INTO Users (id, username, password_hash, role, full_name, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user['id'], user['username'], user['password_hash'], user['role'], user['full_name'], user['status'], user['created_at'])
        )
    
    # Migrate Work Orders
    work_orders = await mongo_db.work_orders.find({}, {"_id": 0}).to_list(None)
    for wo in work_orders:
        await cursor.execute(
            "INSERT INTO WorkOrders (id, coil_id, assigned_mpl, ...) VALUES (?, ?, ?, ...)",
            (wo['id'], wo['coil_id'], wo.get('assigned_mpl'), ...)
        )
    
    await sql_conn.commit()
    print("Migration completed!")

if __name__ == "__main__":
    asyncio.run(migrate())
```

## Performance Considerations

### Indexes
- Already created in schema for common queries
- Add more indexes based on your query patterns

### Connection Pooling
```python
pool = await aioodbc.create_pool(
    dsn=connection_string,
    minsize=10,  # Minimum connections
    maxsize=50   # Maximum connections
)
```

### Query Optimization
- Use stored procedures for complex queries
- Use views for frequently accessed data
- Use CTEs for complex aggregations

## Advantages of MS SQL Server

✅ **ACID Transactions** - Better data integrity
✅ **Foreign Keys** - Referential integrity enforced
✅ **Stored Procedures** - Business logic in database
✅ **Better Tools** - SQL Server Management Studio
✅ **Enterprise Support** - Microsoft support
✅ **Better Reporting** - Integration with Power BI
✅ **Type Safety** - Strongly typed columns

## Disadvantages

❌ **More Complex** - Requires more setup
❌ **Windows Focused** - Best on Windows Server
❌ **Licensing** - Costs for production (unless using Express)
❌ **Less Flexible** - Rigid schema vs MongoDB's flexibility
❌ **Migration Effort** - Significant code changes needed

## Estimated Effort

- **Schema Creation:** 2-4 hours
- **Code Migration:** 20-40 hours (depending on complexity)
- **Data Migration:** 2-4 hours
- **Testing:** 10-20 hours
- **Total:** 34-68 hours

## Support

For questions or issues:
1. Check MS SQL Server documentation
2. Review aioodbc documentation
3. Test queries in SQL Server Management Studio first
4. Use transaction logging for debugging
