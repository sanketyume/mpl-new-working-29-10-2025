"""
Database Factory.
Creates and returns the appropriate database instance based on configuration.
"""
import os
from typing import Optional
from .base_repository import BaseDatabase
from .mongodb_repository import MongoDatabase
from .mssql_repository import MSSQLDatabase


_database_instance: Optional[BaseDatabase] = None


async def get_database() -> BaseDatabase:
    """
    Get the configured database instance (singleton pattern).
    Database type is determined by DATABASE_TYPE environment variable.
    
    Supported values:
    - 'mongodb' (default): Use MongoDB
    - 'mssql': Use MS SQL Server
    
    Returns:
        BaseDatabase: The configured database instance
    
    Raises:
        ValueError: If DATABASE_TYPE is not supported
        ValueError: If required connection environment variables are missing
    """
    global _database_instance
    
    if _database_instance is not None:
        return _database_instance
    
    database_type = os.environ.get('DATABASE_TYPE', 'mongodb').lower()
    
    if database_type == 'mongodb':
        # MongoDB configuration
        mongo_url = os.environ.get('MONGO_URL')
        db_name = os.environ.get('DB_NAME')
        
        if not mongo_url or not db_name:
            raise ValueError("MONGO_URL and DB_NAME environment variables are required for MongoDB")
        
        _database_instance = MongoDatabase(mongo_url, db_name)
        await _database_instance.connect()
        print(f"✅ Connected to MongoDB: {db_name}")
        
    elif database_type == 'mssql':
        # MS SQL Server configuration
        mssql_server = os.environ.get('MSSQL_SERVER')
        mssql_port = os.environ.get('MSSQL_PORT', '1433')
        mssql_database = os.environ.get('MSSQL_DATABASE')
        mssql_username = os.environ.get('MSSQL_USERNAME')
        mssql_password = os.environ.get('MSSQL_PASSWORD')
        
        if not all([mssql_server, mssql_database, mssql_username, mssql_password]):
            raise ValueError("MSSQL_SERVER, MSSQL_DATABASE, MSSQL_USERNAME, and MSSQL_PASSWORD environment variables are required for MS SQL Server")
        
        _database_instance = MSSQLDatabase(mssql_server, int(mssql_port), mssql_database, mssql_username, mssql_password)
        await _database_instance.connect()
        print(f"✅ Connected to MS SQL Server: {mssql_database}")
        
    else:
        raise ValueError(f"Unsupported DATABASE_TYPE: {database_type}. Use 'mongodb' or 'mssql'")
    
    return _database_instance


async def close_database():
    """Close the database connection."""
    global _database_instance
    
    if _database_instance is not None:
        await _database_instance.disconnect()
        _database_instance = None
        print("✅ Database connection closed")
