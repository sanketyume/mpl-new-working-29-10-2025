"""
Base Repository Interface for Database Abstraction Layer.
Defines common database operations that must be implemented by all database adapters.
"""
from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional


class CollectionRepository(ABC):
    """
    Abstract base class for collection-level operations.
    Each database adapter must implement these methods.
    """
    
    @abstractmethod
    async def find_one(self, query: Dict[str, Any], projection: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        """Find a single document matching the query."""
        pass
    
    @abstractmethod
    def find(self, query: Dict[str, Any], projection: Optional[Dict[str, Any]] = None, 
             sort: Optional[List[tuple]] = None, limit: Optional[int] = None, 
             skip: Optional[int] = None):
        """
        Find multiple documents matching the query.
        Returns a cursor-like object (for MongoDB compatibility with .to_list())
        or can be awaited directly for list results.
        """
        pass
    
    @abstractmethod
    async def insert_one(self, document: Dict[str, Any]) -> str:
        """Insert a single document and return its ID."""
        pass
    
    @abstractmethod
    async def insert_many(self, documents: List[Dict[str, Any]]) -> List[str]:
        """Insert multiple documents and return their IDs."""
        pass
    
    @abstractmethod
    async def update_one(self, query: Dict[str, Any], update: Dict[str, Any]) -> int:
        """Update a single document matching the query. Returns count of modified documents."""
        pass
    
    @abstractmethod
    async def update_many(self, query: Dict[str, Any], update: Dict[str, Any]) -> int:
        """Update multiple documents matching the query. Returns count of modified documents."""
        pass
    
    @abstractmethod
    async def delete_one(self, query: Dict[str, Any]) -> int:
        """Delete a single document matching the query. Returns count of deleted documents."""
        pass
    
    @abstractmethod
    async def delete_many(self, query: Dict[str, Any]) -> int:
        """Delete multiple documents matching the query. Returns count of deleted documents."""
        pass
    
    @abstractmethod
    async def count_documents(self, query: Dict[str, Any]) -> int:
        """Count documents matching the query."""
        pass
    
    @abstractmethod
    async def aggregate(self, pipeline: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Execute an aggregation pipeline."""
        pass


class BaseDatabase(ABC):
    """
    Abstract base class for database connection and collection access.
    Each database adapter must implement these methods and provide collection access.
    """
    
    @abstractmethod
    async def connect(self):
        """Establish database connection."""
        pass
    
    @abstractmethod
    async def disconnect(self):
        """Close database connection."""
        pass
    
    @abstractmethod
    def get_collection(self, collection_name: str) -> CollectionRepository:
        """Get a collection repository by name."""
        pass
    
    # Collection property accessors (for backward compatibility with existing code)
    @property
    @abstractmethod
    def users(self) -> CollectionRepository:
        pass
    
    @property
    @abstractmethod
    def work_orders(self) -> CollectionRepository:
        pass
    
    @property
    @abstractmethod
    def stations(self) -> CollectionRepository:
        pass
    
    @property
    @abstractmethod
    def shifts(self) -> CollectionRepository:
        pass
    
    @property
    @abstractmethod
    def shift_settings(self) -> CollectionRepository:
        pass
    
    @property
    @abstractmethod
    def coils(self) -> CollectionRepository:
        pass
    
    @property
    @abstractmethod
    def packing_styles(self) -> CollectionRepository:
        pass
    
    @property
    @abstractmethod
    def step_executions(self) -> CollectionRepository:
        pass
    
    @property
    @abstractmethod
    def scans(self) -> CollectionRepository:
        pass
    
    @property
    @abstractmethod
    def photos(self) -> CollectionRepository:
        pass
    
    @property
    @abstractmethod
    def weights(self) -> CollectionRepository:
        pass
    
    @property
    @abstractmethod
    def fg_labels(self) -> CollectionRepository:
        pass
    
    @property
    @abstractmethod
    def audit_logs(self) -> CollectionRepository:
        pass
    
    @property
    @abstractmethod
    def password_history(self) -> CollectionRepository:
        pass
