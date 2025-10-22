"""
MongoDB Repository Implementation.
Wraps Motor AsyncIOMotorClient to provide database abstraction layer.
"""
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase, AsyncIOMotorCollection, AsyncIOMotorCursor
from typing import List, Dict, Any, Optional
from .base_repository import CollectionRepository, BaseDatabase


class MongoCursorWrapper:
    """Wrapper for MongoDB cursor to provide compatibility layer."""
    
    def __init__(self, cursor: AsyncIOMotorCursor):
        self._cursor = cursor
    
    async def to_list(self, length: Optional[int] = None) -> List[Dict[str, Any]]:
        """Convert cursor to list (Motor compatibility)."""
        return await self._cursor.to_list(length=length)
    
    def sort(self, *args, **kwargs):
        """Sort results."""
        self._cursor = self._cursor.sort(*args, **kwargs)
        return self
    
    def skip(self, *args, **kwargs):
        """Skip results."""
        self._cursor = self._cursor.skip(*args, **kwargs)
        return self
    
    def limit(self, *args, **kwargs):
        """Limit results."""
        self._cursor = self._cursor.limit(*args, **kwargs)
        return self


class MongoCollectionRepository(CollectionRepository):
    """MongoDB implementation of CollectionRepository."""
    
    def __init__(self, collection: AsyncIOMotorCollection):
        self._collection = collection
    
    async def find_one(self, query: Dict[str, Any], projection: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        """Find a single document matching the query."""
        return await self._collection.find_one(query, projection)
    
    def find(self, query: Dict[str, Any], projection: Optional[Dict[str, Any]] = None, 
             sort: Optional[List[tuple]] = None, limit: Optional[int] = None, 
             skip: Optional[int] = None):
        """
        Find multiple documents matching the query.
        Returns a cursor wrapper for Motor compatibility (supports .to_list()).
        """
        cursor = self._collection.find(query, projection)
        
        if sort:
            cursor = cursor.sort(sort)
        if skip:
            cursor = cursor.skip(skip)
        if limit:
            cursor = cursor.limit(limit)
        
        return MongoCursorWrapper(cursor)
    
    async def insert_one(self, document: Dict[str, Any]) -> str:
        """Insert a single document and return its ID."""
        result = await self._collection.insert_one(document)
        # Return the 'id' field from document (UUID) or MongoDB's _id as fallback
        return document.get('id', str(result.inserted_id))
    
    async def insert_many(self, documents: List[Dict[str, Any]]) -> List[str]:
        """Insert multiple documents and return their IDs."""
        if not documents:
            return []
        result = await self._collection.insert_many(documents)
        # Return the 'id' fields from documents or MongoDB's _ids as fallback
        return [doc.get('id', str(oid)) for doc, oid in zip(documents, result.inserted_ids)]
    
    async def update_one(self, query: Dict[str, Any], update: Dict[str, Any]) -> int:
        """Update a single document matching the query. Returns count of modified documents."""
        result = await self._collection.update_one(query, update)
        return result.modified_count
    
    async def update_many(self, query: Dict[str, Any], update: Dict[str, Any]) -> int:
        """Update multiple documents matching the query. Returns count of modified documents."""
        result = await self._collection.update_many(query, update)
        return result.modified_count
    
    async def delete_one(self, query: Dict[str, Any]) -> int:
        """Delete a single document matching the query. Returns count of deleted documents."""
        result = await self._collection.delete_one(query)
        return result.deleted_count
    
    async def delete_many(self, query: Dict[str, Any]) -> int:
        """Delete multiple documents matching the query. Returns count of deleted documents."""
        result = await self._collection.delete_many(query)
        return result.deleted_count
    
    async def count_documents(self, query: Dict[str, Any]) -> int:
        """Count documents matching the query."""
        return await self._collection.count_documents(query)
    
    async def aggregate(self, pipeline: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Execute an aggregation pipeline."""
        cursor = self._collection.aggregate(pipeline)
        return await cursor.to_list(length=None)


class MongoDatabase(BaseDatabase):
    """MongoDB implementation of BaseDatabase."""
    
    def __init__(self, connection_url: str, database_name: str):
        self.connection_url = connection_url
        self.database_name = database_name
        self._client: Optional[AsyncIOMotorClient] = None
        self._db: Optional[AsyncIOMotorDatabase] = None
        self._collections: Dict[str, MongoCollectionRepository] = {}
    
    async def connect(self):
        """Establish MongoDB connection."""
        self._client = AsyncIOMotorClient(self.connection_url)
        self._db = self._client[self.database_name]
    
    async def disconnect(self):
        """Close MongoDB connection."""
        if self._client:
            self._client.close()
    
    def get_collection(self, collection_name: str) -> CollectionRepository:
        """Get a collection repository by name."""
        if collection_name not in self._collections:
            mongo_collection = self._db[collection_name]
            self._collections[collection_name] = MongoCollectionRepository(mongo_collection)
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
