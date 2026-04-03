from collections.abc import Generator
import os

from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine

from trainrail_api import models  # noqa: F401

DATABASE_URL = os.getenv("TRAINRAIL_DATABASE_URL", "sqlite:///./trainrail.db")

# Enable foreign_keys for SQLite constraint enforcement
connect_args = {}
if DATABASE_URL.startswith("sqlite"):
    connect_args = {
        "check_same_thread": False,
        "timeout": 30
    }

engine = create_engine(DATABASE_URL, echo=False, connect_args=connect_args)

# Enable PRAGMA foreign_keys for SQLite to enforce foreign key constraints
@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_conn, connection_record):
    """Enable foreign key constraint enforcement for SQLite"""
    if "sqlite" in DATABASE_URL.lower():
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def init_db() -> None:
    SQLModel.metadata.create_all(engine)


def get_session() -> Generator[Session, None, None]:
    with Session(engine) as session:
        yield session
