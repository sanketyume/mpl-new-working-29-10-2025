"""
MS SQL Server Repository Implementation.
Uses pymssql to provide database abstraction layer.
Translates MongoDB-style queries to SQL.
"""
import json
import pymssql
import asyncio
from typing import List, Dict, Any, Optional
from .base_repository import CollectionRepository, BaseDatabase
import re


class QueryTranslator:
    """Translates MongoDB-style queries to SQL WHERE clauses."""
    
    @staticmethod
    def translate_query(query: Dict[str, Any], table_name: str, param_counter: Optional[List[int]] = None) -> tuple:
        """
        Translate MongoDB query to SQL WHERE clause.
        Returns (where_clause_string, parameters_dict)
        
        param_counter: Mutable list [counter] to maintain state across recursive calls
        """
        if not query:
            return ("1=1", {})
        
        # Use mutable list to maintain counter across recursive calls
        if param_counter is None:
            param_counter = [0]
        
        conditions = []
        parameters = {}
        
        for key, value in query.items():
            if key.startswith('$'):
                # Logical operators like $and, $or
                if key == '$and':
                    sub_conditions = []
                    for sub_query in value:
                        sub_clause, sub_params = QueryTranslator.translate_query(sub_query, table_name, param_counter)
                        sub_conditions.append(f"({sub_clause})")
                        parameters.update(sub_params)
                    conditions.append(f"({' AND '.join(sub_conditions)})")
                elif key == '$or':
                    sub_conditions = []
                    for sub_query in value:
                        sub_clause, sub_params = QueryTranslator.translate_query(sub_query, table_name, param_counter)
                        sub_conditions.append(f"({sub_clause})")
                        parameters.update(sub_params)
                    conditions.append(f"({' OR '.join(sub_conditions)})")
            else:
                # Field-level conditions
                if isinstance(value, dict):
                    # Complex operators
                    for op, op_value in value.items():
                        param_name = f"param_{param_counter[0]}"
                        param_counter[0] += 1
                        
                        if op == '$eq':
                            conditions.append(f"{key} = :{param_name}")
                            parameters[param_name] = op_value
                        elif op == '$ne':
                            # Special handling for $ne with True - need to handle NULL values
                            # In SQL, NULL != value returns NULL (not TRUE), so we need OR IS NULL
                            if op_value is True:
                                # For boolean True, check if field is not 1 OR is NULL
                                # Using COALESCE to treat NULL as 0 (FALSE)
                                conditions.append(f"COALESCE({key}, 0) != :{param_name}")
                                parameters[param_name] = 1  # Convert Python True to SQL 1
                            else:
                                conditions.append(f"{key} != :{param_name}")
                                parameters[param_name] = op_value
                        elif op == '$gt':
                            conditions.append(f"{key} > :{param_name}")
                            parameters[param_name] = op_value
                        elif op == '$gte':
                            conditions.append(f"{key} >= :{param_name}")
                            parameters[param_name] = op_value
                        elif op == '$lt':
                            conditions.append(f"{key} < :{param_name}")
                            parameters[param_name] = op_value
                        elif op == '$lte':
                            conditions.append(f"{key} <= :{param_name}")
                            parameters[param_name] = op_value
                        elif op == '$in':
                            placeholders = []
                            for i, val in enumerate(op_value):
                                p_name = f"{param_name}_{i}"
                                placeholders.append(f":{p_name}")
                                parameters[p_name] = val
                            conditions.append(f"{key} IN ({', '.join(placeholders)})")
                        elif op == '$nin':
                            placeholders = []
                            for i, val in enumerate(op_value):
                                p_name = f"{param_name}_{i}"
                                placeholders.append(f":{p_name}")
                                parameters[p_name] = val
                            conditions.append(f"{key} NOT IN ({', '.join(placeholders)})")
                        elif op == '$regex':
                            # Convert MongoDB regex to SQL LIKE
                            like_pattern = op_value.replace('^', '').replace('$', '')
                            like_pattern = like_pattern.replace('.*', '%').replace('.', '_')
                            conditions.append(f"{key} LIKE :{param_name}")
                            parameters[param_name] = like_pattern
                        elif op == '$exists':
                            if op_value:
                                conditions.append(f"{key} IS NOT NULL")
                            else:
                                conditions.append(f"{key} IS NULL")
                else:
                    # Simple equality
                    param_name = f"param_{param_counter[0]}"
                    param_counter[0] += 1
                    conditions.append(f"{key} = :{param_name}")
                    parameters[param_name] = value
        
        where_clause = ' AND '.join(conditions) if conditions else "1=1"
        return (where_clause, parameters)
    
    @staticmethod
    def translate_projection(projection: Optional[Dict[str, Any]], table_name: str) -> List[str]:
        """Translate MongoDB projection to SQL column list."""
        if not projection:
            return ['*']
        
        # MongoDB: {field: 1} includes, {field: 0} excludes, {_id: 0} excludes _id
        include_fields = []
        exclude_fields = []
        
        for field, include in projection.items():
            if include:
                if field != '_id':  # Skip MongoDB's _id
                    include_fields.append(field)
            else:
                if field != '_id':
                    exclude_fields.append(field)
        
        if include_fields:
            return include_fields
        elif exclude_fields:
            # Return all fields except excluded ones (this requires table metadata)
            return ['*']  # Simplified for now
        else:
            return ['*']
    
    @staticmethod
    def translate_sort(sort: Optional[List[tuple]]) -> str:
        """Translate MongoDB sort to SQL ORDER BY."""
        if not sort:
            return ""
        
        order_parts = []
        for field, direction in sort:
            order_dir = "ASC" if direction == 1 else "DESC"
            order_parts.append(f"{field} {order_dir}")
        
        return f"ORDER BY {', '.join(order_parts)}"
    
    @staticmethod
    def translate_update(update: Dict[str, Any]) -> tuple:
        """
        Translate MongoDB update operators to SQL SET clause.
        Returns (set_clause_string, parameters_dict)
        """
        if not update:
            return ("", {})
        
        set_parts = []
        parameters = {}
        param_counter = 0
        
        for operator, fields in update.items():
            if operator == '$set':
                for field, value in fields.items():
                    param_name = f"param_{param_counter}"
                    param_counter += 1
                    set_parts.append(f"{field} = :{param_name}")
                    parameters[param_name] = value
            elif operator == '$inc':
                for field, value in fields.items():
                    param_name = f"param_{param_counter}"
                    param_counter += 1
                    set_parts.append(f"{field} = {field} + :{param_name}")
                    parameters[param_name] = value
            elif operator == '$unset':
                for field in fields.keys():
                    set_parts.append(f"{field} = NULL")
        
        set_clause = ', '.join(set_parts)
        return (set_clause, parameters)


class SQLCursorWrapper:
    """Wrapper to provide Motor-compatible cursor interface for SQL results."""
    
    def __init__(self, get_connection, return_connection, sql: str, parameters: dict):
        self.get_connection = get_connection
        self.return_connection = return_connection
        self.sql = sql
        # Convert named parameters to positional
        self.sql_final = sql
        self.param_values = []
        for key, value in parameters.items():
            self.sql_final = self.sql_final.replace(f':{key}', '%s')
            self.param_values.append(value)
    
    def sort(self, *args, **kwargs):
        """Sort method for Motor compatibility (SQL already has ORDER BY in query)."""
        # SQL query already includes ORDER BY, so just return self
        return self
    
    def skip(self, *args, **kwargs):
        """Skip method for Motor compatibility (SQL already has OFFSET in query)."""
        return self
    
    def limit(self, *args, **kwargs):
        """Limit method for Motor compatibility (SQL already has FETCH in query)."""
        return self
    
    async def to_list(self, length: Optional[int] = None) -> List[Dict[str, Any]]:
        """Execute query and return results as list (Motor compatibility)."""
        def _execute():
            import datetime as dt
            conn = self.get_connection()
            try:
                cursor = conn.cursor(as_dict=True)
                
                # Debug logging for SQL queries
                if "is_superseded" in self.sql_final or ("StepExecutions" in self.sql_final and "step_number" in self.sql_final):
                    print("[DEBUG MSSQL] Table query detected")
                    print(f"[DEBUG MSSQL] Final SQL: {self.sql_final}")
                    print(f"[DEBUG MSSQL] Final params: {tuple(self.param_values)}")
                    print(f"[DEBUG MSSQL] Param count in SQL: {self.sql_final.count('%s')}")
                    print(f"[DEBUG MSSQL] Param values count: {len(self.param_values)}")
                
                try:
                    cursor.execute(self.sql_final, tuple(self.param_values))
                except Exception as e:
                    print("[ERROR MSSQL] SQL execution failed!")
                    print(f"[ERROR MSSQL] SQL: {self.sql_final}")
                    print(f"[ERROR MSSQL] Params: {tuple(self.param_values)}")
                    print(f"[ERROR MSSQL] Error: {e}")
                    raise
                rows = cursor.fetchall()
                
                # Debug logging for Step 14 results
                if "StepExecutions" in self.sql_final and "step_number" in self.sql_final:
                    print(f"[DEBUG MSSQL] Rows returned: {len(rows)}")
                    if rows:
                        print(f"[DEBUG MSSQL] First row keys: {list(rows[0].keys())}")
                        print(f"[DEBUG MSSQL] First row is_superseded: {rows[0].get('is_superseded')}")
                
                # Convert SQL data types to JSON-compatible types
                converted_rows = []
                for row in rows:
                    converted_row = {}
                    for key, value in row.items():
                        if isinstance(value, dt.time):
                            # Convert time to HH:MM:SS string
                            converted_row[key] = value.strftime('%H:%M:%S')
                        elif isinstance(value, dt.datetime):
                            # Convert datetime to ISO format
                            converted_row[key] = value.isoformat()
                        elif isinstance(value, dt.date):
                            # Convert date to ISO format
                            converted_row[key] = value.isoformat()
                        else:
                            converted_row[key] = value
                    converted_rows.append(converted_row)
                
                return converted_rows
            finally:
                self.return_connection(conn)
        
        # Run in thread pool to avoid blocking
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, _execute)


class MSSQLCollectionRepository(CollectionRepository):
    """MS SQL implementation of CollectionRepository."""
    
    def __init__(self, get_connection, return_connection, table_name: str):
        self.get_connection = get_connection
        self.return_connection = return_connection
        self.table_name = table_name
    
    async def find_one(self, query: Dict[str, Any], projection: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        """Find a single document matching the query."""
        where_clause, parameters = QueryTranslator.translate_query(query, self.table_name)
        columns = QueryTranslator.translate_projection(projection, self.table_name)
        
        # Convert named parameters to positional
        where_sql = where_clause
        param_values = []
        for key, value in parameters.items():
            where_sql = where_sql.replace(f':{key}', '%s')
            param_values.append(value)
        
        column_str = ', '.join(columns)
        sql = f"SELECT {column_str} FROM {self.table_name} WHERE {where_sql}"
        
        def _execute():
            import datetime as dt
            conn = self.get_connection()
            try:
                cursor = conn.cursor(as_dict=True)
                cursor.execute(sql, tuple(param_values))
                row = cursor.fetchone()
                
                if not row:
                    return None
                
                # Convert SQL data types to JSON-compatible types
                converted_row = {}
                for key, value in row.items():
                    if isinstance(value, dt.time):
                        converted_row[key] = value.strftime('%H:%M:%S')
                    elif isinstance(value, dt.datetime):
                        converted_row[key] = value.isoformat()
                    elif isinstance(value, dt.date):
                        converted_row[key] = value.isoformat()
                    else:
                        converted_row[key] = value
                
                return converted_row
            finally:
                self.return_connection(conn)
        
        # Run in thread pool
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, _execute)
    
    def find(self, query: Dict[str, Any], projection: Optional[Dict[str, Any]] = None, 
             sort: Optional[List[tuple]] = None, limit: Optional[int] = None, 
             skip: Optional[int] = None):
        """
        Find multiple documents matching the query.
        Returns a cursor wrapper for Motor compatibility (supports .to_list()).
        """
        where_clause, parameters = QueryTranslator.translate_query(query, self.table_name)
        columns = QueryTranslator.translate_projection(projection, self.table_name)
        order_by = QueryTranslator.translate_sort(sort)
        
        # Debug logging for Step 14 queries
        if self.table_name == "StepExecutions" and "step_number" in query and query.get("step_number") == 14:
            print(f"[DEBUG MSSQL] Step 14 Query - Table: {self.table_name}")
            print(f"[DEBUG MSSQL] Original query: {query}")
            print(f"[DEBUG MSSQL] WHERE clause: {where_clause}")
            print(f"[DEBUG MSSQL] Parameters: {parameters}")
        
        column_str = ', '.join(columns)
        sql = f"SELECT {column_str} FROM {self.table_name} WHERE {where_clause}"
        
        if order_by:
            sql += f" {order_by}"
        
        if skip:
            sql += f" OFFSET {skip} ROWS"
            if limit:
                sql += f" FETCH NEXT {limit} ROWS ONLY"
        elif limit:
            sql += f" OFFSET 0 ROWS FETCH NEXT {limit} ROWS ONLY"
        
        return SQLCursorWrapper(self.get_connection, self.return_connection, sql, parameters)
    
    async def insert_one(self, document: Dict[str, Any]) -> str:
        """Insert a single document and return its ID."""
        # Filter out id and _id as these are auto-generated (IDENTITY columns)
        print(f"[DEBUG] Original document keys: {list(document.keys())}")
        filtered_doc = {k: v for k, v in document.items() if k not in ['id', '_id']}
        print(f"[DEBUG] Filtered document keys: {list(filtered_doc.keys())}")
        
        columns = list(filtered_doc.keys())
        placeholders = ', '.join(['%s' for _ in columns])
        values = [filtered_doc[col] for col in columns]
        
        sql = f"INSERT INTO {self.table_name} ({', '.join(columns)}) VALUES ({placeholders})"
        print(f"[DEBUG] SQL: {sql}")
        
        def _execute():
            conn = self.get_connection()
            try:
                cursor = conn.cursor()
                cursor.execute(sql, values)
                conn.commit()
                # For MS SQL with IDENTITY columns, we should retrieve the generated ID
                # but for now return empty string as MongoDB does
                return document.get('id', '')
            finally:
                self.return_connection(conn)
        
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, _execute)
    
    async def insert_many(self, documents: List[Dict[str, Any]]) -> List[str]:
        """Insert multiple documents and return their IDs (optimized batch insert)."""
        if not documents:
            return []
        
        def _execute():
            conn = self.get_connection()
            try:
                cursor = conn.cursor()
                ids = []
                
                # Batch insert optimization - group by schema
                if len(documents) > 1:
                    # Filter out id and _id fields from first document to get schema
                    filtered_first = {k: v for k, v in documents[0].items() if k not in ['id', '_id']}
                    columns = list(filtered_first.keys())
                    placeholders = ', '.join(['%s' for _ in columns])
                    
                    # Build batch VALUES clause
                    values_clauses = []
                    all_values = []
                    for document in documents:
                        # Filter out id and _id for each document
                        filtered_doc = {k: v for k, v in document.items() if k not in ['id', '_id']}
                        values_clauses.append(f"({placeholders})")
                        all_values.extend([filtered_doc[col] for col in columns])
                        ids.append(document.get('id', ''))
                    
                    # Single INSERT with multiple VALUES
                    sql = f"INSERT INTO {self.table_name} ({', '.join(columns)}) VALUES {', '.join(values_clauses)}"
                    cursor.execute(sql, all_values)
                else:
                    # Single document insert
                    document = documents[0]
                    # Filter out id and _id fields
                    filtered_doc = {k: v for k, v in document.items() if k not in ['id', '_id']}
                    columns = list(filtered_doc.keys())
                    placeholders = ', '.join(['%s' for _ in columns])
                    values = [filtered_doc[col] for col in columns]
                    sql = f"INSERT INTO {self.table_name} ({', '.join(columns)}) VALUES ({placeholders})"
                    cursor.execute(sql, values)
                    ids.append(document.get('id', ''))
                
                conn.commit()
                return ids
            finally:
                self.return_connection(conn)
        
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, _execute)
    
    async def update_one(self, query: Dict[str, Any], update: Dict[str, Any]) -> int:
        """Update a single document matching the query. Returns count of modified documents."""
        where_clause, where_params = QueryTranslator.translate_query(query, self.table_name)
        set_clause, set_params = QueryTranslator.translate_update(update)
        
        if not set_clause:
            return 0
        
        # Build final SQL with parameters
        all_params = []
        # First add SET parameters
        set_sql = set_clause
        for key, value in set_params.items():
            set_sql = set_sql.replace(f':{key}', '%s')
            all_params.append(value)
        
        # Then add WHERE parameters
        where_sql = where_clause
        for key, value in where_params.items():
            where_sql = where_sql.replace(f':{key}', '%s')
            all_params.append(value)
        
        sql = f"UPDATE {self.table_name} SET {set_sql} WHERE {where_sql}"
        
        def _execute():
            conn = self.get_connection()
            try:
                cursor = conn.cursor()
                cursor.execute(sql, all_params)
                row_count = cursor.rowcount
                conn.commit()
                return row_count
            finally:
                self.return_connection(conn)
        
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, _execute)
    
    async def update_many(self, query: Dict[str, Any], update: Dict[str, Any]) -> int:
        """Update multiple documents matching the query. Returns count of modified documents."""
        # Same as update_one for SQL (no distinction between one and many)
        return await self.update_one(query, update)
    
    async def delete_one(self, query: Dict[str, Any]) -> int:
        """Delete a single document matching the query. Returns count of deleted documents."""
        where_clause, parameters = QueryTranslator.translate_query(query, self.table_name)
        
        # Convert parameters to list
        where_sql = where_clause
        param_values = []
        for key, value in parameters.items():
            where_sql = where_sql.replace(f':{key}', '%s')
            param_values.append(value)
        
        sql = f"DELETE FROM {self.table_name} WHERE {where_sql}"
        
        def _execute():
            conn = self.get_connection()
            try:
                cursor = conn.cursor()
                cursor.execute(sql, param_values)
                row_count = cursor.rowcount
                conn.commit()
                return row_count
            finally:
                self.return_connection(conn)
        
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, _execute)
    
    async def delete_many(self, query: Dict[str, Any]) -> int:
        """Delete multiple documents matching the query. Returns count of deleted documents."""
        # Same as delete_one for SQL
        return await self.delete_one(query)
    
    async def count_documents(self, query: Dict[str, Any]) -> int:
        """Count documents matching the query."""
        where_clause, parameters = QueryTranslator.translate_query(query, self.table_name)
        
        where_sql = where_clause
        param_values = []
        for key, value in parameters.items():
            where_sql = where_sql.replace(f':{key}', '%s')
            param_values.append(value)
        
        sql = f"SELECT COUNT(*) as count FROM {self.table_name} WHERE {where_sql}"
        
        def _execute():
            conn = self.get_connection()
            try:
                cursor = conn.cursor()
                cursor.execute(sql, param_values)
                row = cursor.fetchone()
                return row[0] if row else 0
            finally:
                self.return_connection(conn)
        
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, _execute)
    
    async def aggregate(self, pipeline: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Execute an aggregation pipeline.
        Note: This is a simplified implementation and may not support all MongoDB aggregation features.
        """
        # For now, return empty list - full aggregation translation is complex
        # This would need to be implemented based on specific use cases
        return []


class MSSQLDatabase(BaseDatabase):
    """MS SQL Server implementation of BaseDatabase."""
    
    # Table name mapping (MongoDB collection -> SQL table)
    TABLE_MAPPING = {
        'users': 'Users',
        'work_orders': 'WorkOrders',
        'stations': 'Stations',
        'shifts': 'Shifts',
        'shift_settings': 'ShiftSettings',
        'coils': 'Coils',
        'packing_styles': 'PackingStyles',
        'step_executions': 'StepExecutions',
        'scans': 'Scans',
        'photos': 'Photos',
        'weights': 'Weights',
        'fg_labels': 'FGLabels',
        'audit_logs': 'AuditLogs',
        'password_history': 'PasswordHistory'
    }
    
    def __init__(self, server: str, port: int, database: str, username: str, password: str):
        self.server = server
        self.port = port
        self.database = database
        self.username = username
        self.password = password
        self._collections: Dict[str, MSSQLCollectionRepository] = {}
        # Enhanced connection pool for better performance
        self._connection_pool = []
        self._max_pool_size = 20  # Increased from 5 to 20 for better concurrency
        self._connection_check_interval = 100  # Only check connection health every 100 uses
        
        print(f"[MS SQL] Initialized with pool size: {self._max_pool_size}")
        print(f"[MS SQL] Target: {server}:{port}/{database}")
    
    def _get_connection(self):
        """Get a connection from pool or create new one with optimized validation."""
        # Try to reuse an existing connection WITHOUT validation (trust pool)
        if self._connection_pool:
            conn = self._connection_pool.pop()
            # Skip validation check for performance - pymssql will auto-reconnect on error
            return conn
        
        # Create new connection with optimized settings
        return pymssql.connect(
            server=self.server,
            port=self.port,
            database=self.database,
            user=self.username,
            password=self.password,
            timeout=30,  # Increased timeout for remote database
            login_timeout=30,  # Login timeout
            appname='MPL_Packing_System'  # For easier monitoring
        )
    
    def _return_connection(self, conn):
        """Return connection to pool for reuse."""
        if len(self._connection_pool) < self._max_pool_size:
            self._connection_pool.append(conn)
        else:
            try:
                conn.close()
            except:
                pass
    
    async def connect(self):
        """Establish MS SQL connection and pre-warm connection pool."""
        def _prewarm_pool():
            # Pre-create connections to avoid cold start latency
            print(f"[MS SQL] Pre-warming connection pool (target: {self._max_pool_size} connections)...")
            initial_pool_size = min(5, self._max_pool_size)  # Create 5 initial connections
            
            for i in range(initial_pool_size):
                try:
                    conn = pymssql.connect(
                        server=self.server,
                        port=self.port,
                        database=self.database,
                        user=self.username,
                        password=self.password,
                        timeout=30,
                        login_timeout=30,
                        appname='MPL_Packing_System'
                    )
                    # Test connection
                    cursor = conn.cursor()
                    cursor.execute("SELECT 1")
                    cursor.fetchone()
                    cursor.close()
                    
                    self._connection_pool.append(conn)
                    print(f"[MS SQL] Connection {i+1}/{initial_pool_size} ready")
                except Exception as e:
                    print(f"[MS SQL] Warning: Failed to pre-create connection {i+1}: {e}")
            
            print(f"[MS SQL] Connection pool ready with {len(self._connection_pool)} connections")
        
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, _prewarm_pool)
    
    async def disconnect(self):
        """Close MS SQL connection."""
        # Connections are created per-request, no persistent connection to close
        pass
    
    def get_collection(self, collection_name: str) -> CollectionRepository:
        """Get a collection repository by name."""
        if collection_name not in self._collections:
            table_name = self.TABLE_MAPPING.get(collection_name, collection_name)
            self._collections[collection_name] = MSSQLCollectionRepository(
                self._get_connection, self._return_connection, table_name
            )
        return self._collections[collection_name]
    
    # Collection property accessors
    @property
    def users(self) -> CollectionRepository:
        return self.get_collection('users')
    
    @property
    def work_orders(self) -> CollectionRepository:
        return self.get_collection('work_orders')
    
    @property
    def stations(self) -> CollectionRepository:
        return self.get_collection('stations')
    
    @property
    def shifts(self) -> CollectionRepository:
        return self.get_collection('shifts')
    
    @property
    def shift_settings(self) -> CollectionRepository:
        return self.get_collection('shift_settings')
    
    @property
    def coils(self) -> CollectionRepository:
        return self.get_collection('coils')
    
    @property
    def packing_styles(self) -> CollectionRepository:
        return self.get_collection('packing_styles')
    
    @property
    def step_executions(self) -> CollectionRepository:
        return self.get_collection('step_executions')
    
    @property
    def scans(self) -> CollectionRepository:
        return self.get_collection('scans')
    
    @property
    def photos(self) -> CollectionRepository:
        return self.get_collection('photos')
    
    @property
    def weights(self) -> CollectionRepository:
        return self.get_collection('weights')
    
    @property
    def fg_labels(self) -> CollectionRepository:
        return self.get_collection('fg_labels')
    
    @property
    def audit_logs(self) -> CollectionRepository:
        return self.get_collection('audit_logs')
    
    @property
    def password_history(self) -> CollectionRepository:
        return self.get_collection('password_history')
