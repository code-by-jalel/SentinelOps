import os
from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./sentinelops.db")
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

def init_db() -> None:
    from app.models.records import EventRecord, IncidentRecord  # noqa: F401
    Base.metadata.create_all(bind=engine)

def check_database_connection() -> None:
    """Raise if the configured database cannot execute a simple query."""
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
