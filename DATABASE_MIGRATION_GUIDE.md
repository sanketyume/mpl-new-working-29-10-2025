# Database Migration Guide: MongoDB to MS SQL Server

## Overview

This guide provides step-by-step instructions for migrating the Coil Packing System from MongoDB to MS SQL Server. The application now supports **dual database capability**, allowing deployment with either MongoDB or MS SQL Server based on customer preferences.

## Architecture

The application uses a **Database Abstraction Layer (Repository Pattern)** that provides:
- **Unified Interface**: Same API for both MongoDB and MS SQL operations
- **Runtime Selection**: Choose database type via environment variable
- **Query Translation**: Automatic translation of MongoDB-style queries to SQL
- **Zero Code Changes**: Application logic remains unchanged regardless of database choice

## Quick Start

### Option 1: Continue Using MongoDB (Default)
No changes needed! The application works out-of-the-box with MongoDB.

```bash
# .env configuration
DATABASE_TYPE="mongodb"
MONGO_URL="mongodb://localhost:27017"
DB_NAME="mpl_system"
```

### Option 2: Switch to MS SQL Server

1. **Set Environment Variable**:
```bash
# In /app/backend/.env
DATABASE_TYPE="mssql"
MSSQL_CONNECTION_STRING="mssql+aioodbc://username:password@server/CoilPackingSystem?driver=ODBC+Driver+17+for+SQL+Server"
```

2. **Create Database Schema**:
```bash
# Execute the schema creation script
sqlcmd -S your_server -i /app/MSSQL_SCHEMA.sql
```

3. **Migrate Data** (see detailed steps below)

4. **Restart Backend**:
```bash
sudo supervisorctl restart backend
```

---

## Detailed Migration Steps

### Prerequisites

#### 1. MS SQL Server Requirements
- **MS SQL Server 2019 or later** (Express, Standard, or Enterprise)
- **ODBC Driver 17 for SQL Server** installed on the application server
- **Network Connectivity** between application server and SQL Server
- **Database Credentials** with CREATE DATABASE and DML permissions

#### 2. Install ODBC Driver (if not already installed)
```bash
# On Ubuntu/Debian
curl https://packages.microsoft.com/keys/microsoft.asc | apt-key add -
curl https://packages.microsoft.com/config/ubuntu/$(lsb_release -rs)/prod.list > /etc/apt/sources.list.d/mssql-release.list
apt-get update
ACCEPT_EULA=Y apt-get install -y msodbcsql17 unixodbc-dev

# Verify installation
odbcinst -j
```

#### 3. Verify Python Dependencies
```bash
cd /app/backend
pip install -r requirements.txt
# Should include: sqlalchemy==2.0.23, aioodbc==0.5.0, pyodbc==5.0.1
```

---

### Step 1: Prepare MS SQL Server

#### 1.1 Create Database
```sql
-- Execute MSSQL_SCHEMA.sql on your SQL Server
sqlcmd -S your_server -U your_username -P your_password -i /app/MSSQL_SCHEMA.sql
```

Or manually:
```sql
CREATE DATABASE CoilPackingSystem;
GO

USE CoilPackingSystem;
GO

-- Tables are defined in /app/MSSQL_SCHEMA.sql
-- Run the entire schema script to create all 14 tables
```

#### 1.2 Verify Schema Creation
```sql
USE CoilPackingSystem;
GO

-- Should return 14 tables
SELECT TABLE_NAME 
FROM INFORMATION_SCHEMA.TABLES 
WHERE TABLE_TYPE = 'BASE TABLE'
ORDER BY TABLE_NAME;

-- Expected tables:
-- AuditLogs, Coils, FGLabels, PackingStyles, PasswordHistory, 
-- Photos, Scans, ShiftSettings, Shifts, Stations, 
-- StepExecutions, Users, Weights, WorkOrders
```

---

### Step 2: Data Migration

#### 2.1 Export Data from MongoDB

**Option A: Using mongoexport (Recommended)**
```bash
# Export all collections to JSON files
mkdir -p /tmp/mongodb_export

# Export each collection
mongoexport --uri="mongodb://localhost:27017/mpl_system" --collection=users --out=/tmp/mongodb_export/users.json
mongoexport --uri="mongodb://localhost:27017/mpl_system" --collection=work_orders --out=/tmp/mongodb_export/work_orders.json
mongoexport --uri="mongodb://localhost:27017/mpl_system" --collection=stations --out=/tmp/mongodb_export/stations.json
mongoexport --uri="mongodb://localhost:27017/mpl_system" --collection=shifts --out=/tmp/mongodb_export/shifts.json
mongoexport --uri="mongodb://localhost:27017/mpl_system" --collection=shift_settings --out=/tmp/mongodb_export/shift_settings.json
mongoexport --uri="mongodb://localhost:27017/mpl_system" --collection=coils --out=/tmp/mongodb_export/coils.json
mongoexport --uri="mongodb://localhost:27017/mpl_system" --collection=packing_styles --out=/tmp/mongodb_export/packing_styles.json
mongoexport --uri="mongodb://localhost:27017/mpl_system" --collection=step_executions --out=/tmp/mongodb_export/step_executions.json
mongoexport --uri="mongodb://localhost:27017/mpl_system" --collection=scans --out=/tmp/mongodb_export/scans.json
mongoexport --uri="mongodb://localhost:27017/mpl_system" --collection=photos --out=/tmp/mongodb_export/photos.json
mongoexport --uri="mongodb://localhost:27017/mpl_system" --collection=weights --out=/tmp/mongodb_export/weights.json
mongoexport --uri="mongodb://localhost:27017/mpl_system" --collection=fg_labels --out=/tmp/mongodb_export/fg_labels.json
mongoexport --uri="mongodb://localhost:27017/mpl_system" --collection=audit_logs --out=/tmp/mongodb_export/audit_logs.json
mongoexport --uri="mongodb://localhost:27017/mpl_system" --collection=password_history --out=/tmp/mongodb_export/password_history.json
```

**Option B: Using mongodump**
```bash
mongodump --uri="mongodb://localhost:27017/mpl_system" --out=/tmp/mongodb_dump
```

#### 2.2 Transform Data for SQL Server

Create a Python migration script (`/tmp/migrate_data.py`):

```python
#!/usr/bin/env python3
"""
Data migration script from MongoDB to MS SQL Server.
Reads exported JSON files and inserts into SQL Server.
"""
import json
import pyodbc
from datetime import datetime
from pathlib import Path

# Configuration
EXPORT_DIR = "/tmp/mongodb_export"
SQL_CONNECTION_STRING = "DRIVER={ODBC Driver 17 for SQL Server};SERVER=your_server;DATABASE=CoilPackingSystem;UID=username;PWD=password"

# Collection to Table mapping
COLLECTION_TABLE_MAP = {
    "users": "Users",
    "work_orders": "WorkOrders",
    "stations": "Stations",
    "shifts": "Shifts",
    "shift_settings": "ShiftSettings",
    "coils": "Coils",
    "packing_styles": "PackingStyles",
    "step_executions": "StepExecutions",
    "scans": "Scans",
    "photos": "Photos",
    "weights": "Weights",
    "fg_labels": "FGLabels",
    "audit_logs": "AuditLogs",
    "password_history": "PasswordHistory"
}

def clean_document(doc):
    """Remove MongoDB-specific fields and convert data types."""
    if "_id" in doc:
        del doc["_id"]  # Remove MongoDB ObjectId
    
    # Convert datetime strings to datetime objects if needed
    for key, value in doc.items():
        if isinstance(value, str) and "T" in value and "Z" in value:
            try:
                doc[key] = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except:
                pass  # Keep as string if parsing fails
    
    return doc

def build_insert_query(table_name, document):
    """Build INSERT query dynamically based on document fields."""
    columns = list(document.keys())
    placeholders = ["?" for _ in columns]
    
    query = f"INSERT INTO {table_name} ({', '.join(columns)}) VALUES ({', '.join(placeholders)})"
    values = [document[col] for col in columns]
    
    return query, values

def migrate_collection(connection, collection_name):
    """Migrate a single collection from JSON to SQL."""
    table_name = COLLECTION_TABLE_MAP[collection_name]
    json_file = Path(EXPORT_DIR) / f"{collection_name}.json"
    
    if not json_file.exists():
        print(f"❌ File not found: {json_file}")
        return 0
    
    print(f"📦 Migrating {collection_name} -> {table_name}...")
    
    cursor = connection.cursor()
    count = 0
    
    with open(json_file, 'r') as f:
        for line in f:
            try:
                document = json.loads(line)
                document = clean_document(document)
                
                query, values = build_insert_query(table_name, document)
                cursor.execute(query, values)
                count += 1
                
                if count % 100 == 0:
                    print(f"  ... {count} records migrated")
                    connection.commit()
            
            except Exception as e:
                print(f"❌ Error migrating record: {e}")
                print(f"   Document: {document}")
                continue
    
    connection.commit()
    print(f"✅ Migrated {count} records from {collection_name}")
    return count

def main():
    """Main migration process."""
    print("🚀 Starting MongoDB to MS SQL Server Migration")
    print(f"📁 Reading from: {EXPORT_DIR}")
    print(f"🎯 Target: MS SQL Server\n")
    
    try:
        # Connect to SQL Server
        connection = pyodbc.connect(SQL_CONNECTION_STRING)
        print("✅ Connected to MS SQL Server\n")
        
        # Migration order (respecting foreign key dependencies)
        migration_order = [
            "users",
            "shifts",
            "shift_settings",
            "packing_styles",
            "stations",
            "work_orders",
            "coils",
            "step_executions",
            "scans",
            "photos",
            "weights",
            "fg_labels",
            "audit_logs",
            "password_history"
        ]
        
        total_records = 0
        for collection in migration_order:
            count = migrate_collection(connection, collection)
            total_records += count
            print()
        
        print(f"✅ Migration Complete! Total records migrated: {total_records}")
        connection.close()
    
    except Exception as e:
        print(f"❌ Migration failed: {e}")
        raise

if __name__ == "__main__":
    main()
```

#### 2.3 Run Migration Script
```bash
# Update connection string in the script
nano /tmp/migrate_data.py

# Run migration
python3 /tmp/migrate_data.py
```

#### 2.4 Verify Data Migration
```sql
USE CoilPackingSystem;
GO

-- Check record counts
SELECT 'Users' as TableName, COUNT(*) as RecordCount FROM Users
UNION ALL
SELECT 'WorkOrders', COUNT(*) FROM WorkOrders
UNION ALL
SELECT 'Stations', COUNT(*) FROM Stations
UNION ALL
SELECT 'Shifts', COUNT(*) FROM Shifts
UNION ALL
SELECT 'Coils', COUNT(*) FROM Coils
UNION ALL
SELECT 'StepExecutions', COUNT(*) FROM StepExecutions
UNION ALL
SELECT 'Scans', COUNT(*) FROM Scans
UNION ALL
SELECT 'Photos', COUNT(*) FROM Photos
UNION ALL
SELECT 'Weights', COUNT(*) FROM Weights;
```

---

### Step 3: Configure Application for MS SQL

#### 3.1 Update Environment Variables
Edit `/app/backend/.env`:

```bash
# Database Configuration
DATABASE_TYPE="mssql"

# MS SQL Server Connection String
# Format: mssql+aioodbc://username:password@server:port/database?driver=ODBC+Driver+17+for+SQL+Server

# Example for SQL Authentication:
MSSQL_CONNECTION_STRING="mssql+aioodbc://sa:YourPassword@localhost:1433/CoilPackingSystem?driver=ODBC+Driver+17+for+SQL+Server"

# Example for Windows Authentication:
MSSQL_CONNECTION_STRING="mssql+aioodbc://localhost/CoilPackingSystem?driver=ODBC+Driver+17+for+SQL+Server&Trusted_Connection=yes"

# Example for Azure SQL:
MSSQL_CONNECTION_STRING="mssql+aioodbc://username@servername:password@servername.database.windows.net:1433/CoilPackingSystem?driver=ODBC+Driver+17+for+SQL+Server"

# Keep MongoDB settings (not used when DATABASE_TYPE=mssql)
MONGO_URL="mongodb://localhost:27017"
DB_NAME="mpl_system"
```

#### 3.2 Test Connection
```bash
# Test connection from Python
python3 << EOF
import pyodbc

connection_string = "DRIVER={ODBC Driver 17 for SQL Server};SERVER=localhost;DATABASE=CoilPackingSystem;UID=username;PWD=password"

try:
    conn = pyodbc.connect(connection_string)
    print("✅ Connection successful!")
    cursor = conn.cursor()
    cursor.execute("SELECT @@VERSION")
    row = cursor.fetchone()
    print(f"SQL Server Version: {row[0]}")
    conn.close()
except Exception as e:
    print(f"❌ Connection failed: {e}")
EOF
```

#### 3.3 Restart Backend
```bash
sudo supervisorctl restart backend
```

#### 3.4 Verify Backend Logs
```bash
# Check for successful database initialization
tail -50 /var/log/supervisor/backend.out.log | grep -i "database\|mssql"

# Expected output:
# INFO - Database initialized: mssql
# ✅ Connected to MS SQL Server
```

---

### Step 4: Testing & Validation

#### 4.1 Backend API Testing
```bash
# Test login
curl -X POST http://localhost:8001/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"admin123"}'

# Test users list (requires token from login)
TOKEN="your_access_token_here"
curl -H "Authorization: Bearer $TOKEN" http://localhost:8001/api/users
```

#### 4.2 Frontend Testing
1. Open application in browser
2. Login with existing credentials
3. Navigate through all modules:
   - Dashboard
   - Work Orders
   - Stations
   - Packing Workflow
   - Reports

#### 4.3 Data Integrity Checks
```sql
-- Verify foreign key relationships
SELECT 
    wo.id as work_order_id,
    wo.coil_id,
    c.coil_number,
    se.step_number
FROM WorkOrders wo
LEFT JOIN Coils c ON wo.coil_id = c.id
LEFT JOIN StepExecutions se ON wo.id = se.work_order_id
WHERE wo.status = 'COMPLETED'
LIMIT 10;

-- Verify timestamps
SELECT MIN(created_at) as oldest_record, MAX(created_at) as newest_record
FROM WorkOrders;
```

---

## Switching Between Databases

The application can switch between MongoDB and MS SQL by simply changing the environment variable:

### Switch from MongoDB to MS SQL:
```bash
# Edit .env file
DATABASE_TYPE="mssql"
MSSQL_CONNECTION_STRING="mssql+aioodbc://..."

# Restart backend
sudo supervisorctl restart backend
```

### Switch from MS SQL to MongoDB:
```bash
# Edit .env file
DATABASE_TYPE="mongodb"

# Restart backend
sudo supervisorctl restart backend
```

**Note**: Data is not automatically synchronized between databases. Choose one database and stick with it for production.

---

## Database Abstraction Layer Details

### Architecture Components

```
┌─────────────────────────────────────────────────┐
│           Application Layer (server.py)         │
│      Uses: db.users.find_one({"id": "..."})    │
└─────────────────┬───────────────────────────────┘
                  │
┌─────────────────▼───────────────────────────────┐
│         Database Abstraction Layer              │
│           (database/db_factory.py)              │
│  Routing based on DATABASE_TYPE env variable    │
└─────────────────┬───────────────────────────────┘
                  │
        ┌─────────┴─────────┐
        │                   │
┌───────▼────────┐  ┌──────▼──────────┐
│   MongoDB      │  │   MS SQL        │
│  Repository    │  │  Repository     │
│  (Motor)       │  │  (SQLAlchemy)   │
└───────┬────────┘  └──────┬──────────┘
        │                  │
┌───────▼────────┐  ┌──────▼──────────┐
│   MongoDB      │  │   MS SQL        │
│   Server       │  │   Server        │
└────────────────┘  └─────────────────┘
```

### Query Translation Examples

**MongoDB Query**:
```python
db.users.find_one({"username": "admin", "status": "ACTIVE"})
```

**Translated SQL** (automatic):
```sql
SELECT * FROM Users WHERE username = 'admin' AND status = 'ACTIVE'
```

**MongoDB Update**:
```python
db.users.update_one(
    {"id": "user-001"}, 
    {"$set": {"last_login": datetime.now()}}
)
```

**Translated SQL** (automatic):
```sql
UPDATE Users SET last_login = '2025-01-22 10:30:00' WHERE id = 'user-001'
```

---

## Troubleshooting

### Issue: ODBC Driver Not Found
```
Error: [01000] [unixODBC][Driver Manager]Can't open lib 'ODBC Driver 17 for SQL Server'
```

**Solution**:
```bash
# Install ODBC Driver
ACCEPT_EULA=Y apt-get install -y msodbcsql17

# Verify installation
odbcinst -q -d
```

### Issue: Connection Timeout
```
Error: [08001] [Microsoft][ODBC Driver 17 for SQL Server]TCP Provider: Error code 0x2749
```

**Solution**:
- Check SQL Server is running: `systemctl status mssql-server`
- Verify firewall allows port 1433
- Test with `telnet your_server 1433`
- Enable TCP/IP in SQL Server Configuration Manager

### Issue: Authentication Failed
```
Error: [28000] [Microsoft][ODBC Driver 17 for SQL Server]Login failed for user 'username'
```

**Solution**:
- Verify SQL Server authentication mode (Mixed mode required for SQL auth)
- Check username and password in connection string
- Ensure user has appropriate database permissions

### Issue: Backend Fails to Start
```bash
# Check logs
tail -100 /var/log/supervisor/backend.err.log

# Common issues:
# 1. Syntax error in connection string - check .env file
# 2. Missing ODBC driver - install msodbcsql17
# 3. Database doesn't exist - run MSSQL_SCHEMA.sql
```

---

## Performance Considerations

### MongoDB Advantages:
- ✅ Flexible schema (no migrations needed)
- ✅ Faster for document-style queries
- ✅ Built-in replication and sharding
- ✅ Better for read-heavy workloads

### MS SQL Advantages:
- ✅ Strong ACID compliance
- ✅ Better for complex joins and transactions
- ✅ Mature enterprise tooling (SSMS, SSIS)
- ✅ Better integration with Microsoft ecosystem
- ✅ Advanced security features

### Optimization Tips:

**For MS SQL**:
1. Create indexes on frequently queried fields:
```sql
CREATE INDEX IX_WorkOrders_Status ON WorkOrders(status);
CREATE INDEX IX_Scans_Barcode ON Scans(barcode);
CREATE INDEX IX_StepExecutions_WorkOrder ON StepExecutions(work_order_id);
```

2. Enable Read Committed Snapshot Isolation:
```sql
ALTER DATABASE CoilPackingSystem SET READ_COMMITTED_SNAPSHOT ON;
```

3. Update statistics regularly:
```sql
EXEC sp_updatestats;
```

**For MongoDB**:
1. Create indexes:
```javascript
db.work_orders.createIndex({status: 1})
db.scans.createIndex({barcode: 1})
db.step_executions.createIndex({work_order_id: 1})
```

---

## Rollback Plan

If migration encounters issues, you can quickly rollback to MongoDB:

```bash
# 1. Stop backend
sudo supervisorctl stop backend

# 2. Switch back to MongoDB
echo 'DATABASE_TYPE="mongodb"' >> /app/backend/.env

# 3. Start backend
sudo supervisorctl start backend

# 4. Verify
curl http://localhost:8001/api/auth/login -X POST \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"admin123"}'
```

Your MongoDB data remains unchanged, so rollback is instant and safe.

---

## Support & Resources

- **MSSQL Schema**: `/app/MSSQL_SCHEMA.sql`
- **Database Abstraction Code**: `/app/backend/database/`
- **Configuration**: `/app/backend/.env`
- **Logs**: `/var/log/supervisor/backend.*.log`

For issues or questions, refer to the troubleshooting section or contact support.

---

## Summary

✅ **Database abstraction layer implemented**  
✅ **Support for both MongoDB and MS SQL Server**  
✅ **Simple environment variable configuration**  
✅ **Automatic query translation**  
✅ **No application code changes required**  
✅ **Complete migration guide provided**  

The application is now ready to be deployed with either database based on customer requirements!
