# Quick Database Switch Guide

## .env File Location
**Path**: `/app/backend/.env`

---

## Switch to MongoDB

1. **Edit .env file**:
```bash
nano /app/backend/.env
```

2. **Set these values**:
```bash
DATABASE_TYPE="mongodb"
MONGO_URL="mongodb://localhost:27017"
DB_NAME="mpl_system"
```

3. **Restart backend**:
```bash
sudo supervisorctl restart backend
```

4. **Verify**:
```bash
tail -20 /var/log/supervisor/backend.err.log | grep "Database initialized"
# Should show: Database initialized: mongodb
```

---

## Switch to MS SQL Server

1. **Edit .env file**:
```bash
nano /app/backend/.env
```

2. **Set these values**:
```bash
DATABASE_TYPE="mssql"
MSSQL_SERVER="223.178.218.34"
MSSQL_PORT="301"
MSSQL_DATABASE="MPLCoilPackingStation"
MSSQL_USERNAME="sa"
MSSQL_PASSWORD="Welcome123#"
```

3. **Ensure MS SQL is seeded** (one-time):
```bash
# Check if data exists
python3 << 'EOF'
import pymssql
conn = pymssql.connect(
    server='223.178.218.34',
    port=301,
    user='sa',
    password='Welcome123#',
    database='MPLCoilPackingStation'
)
cursor = conn.cursor()
cursor.execute("SELECT COUNT(*) FROM Users")
count = cursor.fetchone()[0]
print(f"Users in MS SQL: {count}")
conn.close()
EOF

# If count is 0, run migration:
python3 /tmp/migrate_mongo_to_mssql.py
```

4. **Restart backend**:
```bash
sudo supervisorctl restart backend
```

5. **Verify**:
```bash
tail -20 /var/log/supervisor/backend.err.log | grep "Database initialized"
# Should show: Database initialized: mssql
```

---

## Database Seeding

### MongoDB Seeding
**Location**: `/app/backend/seed_data.py`

**Run**:
```bash
cd /app/backend
python3 seed_data.py
```

**What it seeds**:
- 4 users (admin, planner, operator, manager)
- 3 shifts (Shift-A, Shift-B, Shift-C)
- 20 stations (across MPL lines)
- 3 packing styles
- 10 sample coils

### MS SQL Seeding

**Option 1: Migrate from MongoDB** (Recommended)
```bash
python3 /tmp/migrate_mongo_to_mssql.py
```

**Option 2: Create tables only** (no data)
```bash
python3 /tmp/create_mssql_schema.py
```

---

## Test Database Connection

### Test MongoDB:
```bash
curl -X POST http://localhost:8001/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"admin123"}'
```

### Test MS SQL:
```bash
# First switch to mssql in .env, then restart, then:
curl -X POST http://localhost:8001/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"admin123"}'
```

**Expected Response** (both):
```json
{
  "access_token": "eyJhbGc...",
  "token_type": "bearer",
  "user": {
    "id": "admin-001",
    "username": "admin",
    "role": "ADMIN",
    ...
  }
}
```

---

## Common Commands

### View .env file:
```bash
cat /app/backend/.env
```

### Edit .env file:
```bash
nano /app/backend/.env
# Press Ctrl+O to save, Ctrl+X to exit
```

### Check current database type:
```bash
grep DATABASE_TYPE /app/backend/.env
```

### View backend logs:
```bash
tail -50 /var/log/supervisor/backend.err.log
```

### Restart services:
```bash
sudo supervisorctl restart backend
sudo supervisorctl restart all  # restart both backend and frontend
```

---

## Troubleshooting

### Backend won't start:
```bash
# Check logs
tail -100 /var/log/supervisor/backend.err.log

# Check if database is reachable
# For MongoDB:
mongosh mongodb://localhost:27017/mpl_system --eval "db.stats()"

# For MS SQL:
python3 -c "import pymssql; conn = pymssql.connect(server='223.178.218.34', port=301, user='sa', password='Welcome123#', database='MPLCoilPackingStation'); print('✅ Connected'); conn.close()"
```

### Login fails:
```bash
# Check if users exist
# For MongoDB:
mongosh mongodb://localhost:27017/mpl_system --eval "db.users.countDocuments()"

# For MS SQL:
python3 -c "import pymssql; conn = pymssql.connect(server='223.178.218.34', port=301, user='sa', password='Welcome123#', database='MPLCoilPackingStation'); cursor = conn.cursor(); cursor.execute('SELECT COUNT(*) FROM Users'); print(f'Users: {cursor.fetchone()[0]}'); conn.close()"
```

---

## Important Notes

1. **Data is NOT synchronized** between MongoDB and MS SQL
   - They are separate databases
   - Switching databases switches which data you're using
   - Changes made in MongoDB won't appear in MS SQL and vice versa

2. **Always restart backend** after changing DATABASE_TYPE

3. **Seed data before first use** of any database

4. **Default passwords**:
   - Admin: admin123
   - Planner: planner123
   - Operator: operator123
   - Manager: manager123

---

## Quick Switch Commands

### To MongoDB:
```bash
sed -i 's/DATABASE_TYPE="mssql"/DATABASE_TYPE="mongodb"/' /app/backend/.env
sudo supervisorctl restart backend
```

### To MS SQL:
```bash
sed -i 's/DATABASE_TYPE="mongodb"/DATABASE_TYPE="mssql"/' /app/backend/.env
sudo supervisorctl restart backend
```

---

## Files Reference

| File | Purpose |
|------|---------|
| `/app/backend/.env` | Database configuration |
| `/app/backend/seed_data.py` | MongoDB seeding script |
| `/tmp/create_mssql_schema.py` | MS SQL schema creation |
| `/tmp/migrate_mongo_to_mssql.py` | Data migration script |
| `/app/DATABASE_MIGRATION_GUIDE.md` | Complete migration guide |
| `/app/MSSQL_TESTING_RESULTS.md` | MS SQL test results |

---

## Support

For detailed information, see:
- **DATABASE_MIGRATION_GUIDE.md** - Complete setup guide
- **DATABASE_QUICK_REFERENCE.md** - Command reference
- **MSSQL_TESTING_RESULTS.md** - Test results and verification
