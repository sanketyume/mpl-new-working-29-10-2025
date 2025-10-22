# Database Configuration Quick Reference

## Choose Your Database

The Coil Packing System supports both **MongoDB** and **MS SQL Server**. Choose one based on your infrastructure and requirements.

---

## Quick Setup

### For MongoDB (Default)

**No changes needed!** Application works out-of-the-box.

```bash
# /app/backend/.env
DATABASE_TYPE="mongodb"
MONGO_URL="mongodb://localhost:27017"
DB_NAME="mpl_system"
```

### For MS SQL Server

1. **Create database** using `/app/MSSQL_SCHEMA.sql`
2. **Update .env**:
```bash
DATABASE_TYPE="mssql"
MSSQL_CONNECTION_STRING="mssql+aioodbc://username:password@server/CoilPackingSystem?driver=ODBC+Driver+17+for+SQL+Server"
```
3. **Migrate data** (see full guide)
4. **Restart**: `sudo supervisorctl restart backend`

---

## Connection String Examples

### MongoDB
```bash
# Local
MONGO_URL="mongodb://localhost:27017"

# With authentication
MONGO_URL="mongodb://username:password@localhost:27017"

# MongoDB Atlas
MONGO_URL="mongodb+srv://username:password@cluster.mongodb.net"

# Replica Set
MONGO_URL="mongodb://host1:27017,host2:27017,host3:27017/?replicaSet=rs0"
```

### MS SQL Server
```bash
# SQL Authentication
MSSQL_CONNECTION_STRING="mssql+aioodbc://sa:Password123@localhost:1433/CoilPackingSystem?driver=ODBC+Driver+17+for+SQL+Server"

# Windows Authentication
MSSQL_CONNECTION_STRING="mssql+aioodbc://localhost/CoilPackingSystem?driver=ODBC+Driver+17+for+SQL+Server&Trusted_Connection=yes"

# Azure SQL Database
MSSQL_CONNECTION_STRING="mssql+aioodbc://admin@myserver:Password123@myserver.database.windows.net:1433/CoilPackingSystem?driver=ODBC+Driver+17+for+SQL+Server&Encrypt=yes&TrustServerCertificate=no"

# Custom Port
MSSQL_CONNECTION_STRING="mssql+aioodbc://username:password@server:1435/CoilPackingSystem?driver=ODBC+Driver+17+for+SQL+Server"
```

---

## Verification Commands

### Check Current Database Type
```bash
grep DATABASE_TYPE /app/backend/.env
```

### Test MongoDB Connection
```bash
mongosh "mongodb://localhost:27017/mpl_system" --eval "db.stats()"
```

### Test MS SQL Connection
```bash
sqlcmd -S localhost -U username -P password -d CoilPackingSystem -Q "SELECT @@VERSION"
```

### Check Backend Logs
```bash
tail -50 /var/log/supervisor/backend.out.log | grep -i database
```

---

## Common Tasks

### Switch from MongoDB to MS SQL
```bash
# 1. Update .env
DATABASE_TYPE="mssql"
MSSQL_CONNECTION_STRING="your_connection_string"

# 2. Restart
sudo supervisorctl restart backend
```

### Switch from MS SQL to MongoDB
```bash
# 1. Update .env
DATABASE_TYPE="mongodb"

# 2. Restart
sudo supervisorctl restart backend
```

### Backup MongoDB Data
```bash
mongodump --uri="mongodb://localhost:27017/mpl_system" --out=/backup/mongodb_$(date +%Y%m%d)
```

### Backup MS SQL Data
```sql
BACKUP DATABASE CoilPackingSystem 
TO DISK = '/backup/CoilPackingSystem.bak' 
WITH FORMAT, COMPRESSION;
```

---

## File Locations

| Component | Path |
|-----------|------|
| Environment Config | `/app/backend/.env` |
| MS SQL Schema | `/app/MSSQL_SCHEMA.sql` |
| Migration Guide | `/app/DATABASE_MIGRATION_GUIDE.md` |
| Database Abstraction | `/app/backend/database/` |
| Backend Logs | `/var/log/supervisor/backend.*.log` |

---

## Support Matrix

| Feature | MongoDB | MS SQL Server |
|---------|---------|---------------|
| Authentication | ✅ | ✅ |
| Work Orders | ✅ | ✅ |
| 27-Step Packing | ✅ | ✅ |
| Barcode Scanning | ✅ | ✅ |
| Photo Capture | ✅ | ✅ |
| Weight Recording | ✅ | ✅ |
| Reports | ✅ | ✅ |
| Supervisor Override | ✅ | ✅ |
| Multi-scan Steps | ✅ | ✅ |
| PWA Support | ✅ | ✅ |

**Both databases provide full feature parity!**

---

## Need Help?

- **Full Migration Guide**: `/app/DATABASE_MIGRATION_GUIDE.md`
- **Schema Reference**: `/app/MSSQL_SCHEMA.sql`
- **Backend Logs**: `tail -100 /var/log/supervisor/backend.err.log`

---

**Quick Status Check**:
```bash
# One-liner to check database status
echo "Database Type: $(grep DATABASE_TYPE /app/backend/.env | cut -d= -f2)" && \
echo "Backend Status: $(sudo supervisorctl status backend | awk '{print $2}')"
```
