from collections.abc import Generator
import os

from sqlmodel import Session, SQLModel, create_engine

from trainrail_api import models  # noqa: F401

DATABASE_URL = os.getenv("TRAINRAIL_DATABASE_URL", "sqlite:///./trainrail.db")

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, echo=False, connect_args=connect_args)


def init_db() -> None:
    SQLModel.metadata.create_all(engine)


def get_session() -> Generator[Session, None, None]:
    with Session(engine) as session:
        yield session
