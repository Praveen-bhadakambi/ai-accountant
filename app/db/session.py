"""
Database connection setup. Deliberately thin: everything that touches SQL
goes through the SQLAlchemy engine/session created here, never a raw
sqlite3 connection, so swapping DATABASE_URL to a Postgres URL later
(ARCHITECTURE.md Section 8/9) needs no code changes elsewhere.
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import DATABASE_URL
from app.db.models import Base

# SQLite needs this flag to allow use across the single-threaded script
# contexts we use it in (ingestion script, test suite). Harmless no-op for
# other database backends.
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def init_db() -> None:
    """Create all tables that don't exist yet. Safe to call every run -
    SQLAlchemy only creates what's missing, it never drops or alters."""
    Base.metadata.create_all(engine)


def get_session() -> Session:
    return SessionLocal()
