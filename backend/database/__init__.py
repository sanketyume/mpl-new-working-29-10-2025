# Database abstraction layer
from .db_factory import get_database, close_database

__all__ = ['get_database', 'close_database']
