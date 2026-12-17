"""Database connection (PostgreSQL in production, SQLite as a local fallback)."""
import os

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

# Serverless hosts (Vercel) run one short-lived function per request: no background threads there.
SERVERLESS = bool(os.getenv("VERCEL")) or os.getenv("JUDGE_INLINE", "").lower() == "true"

DATABASE_URL = (os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL")
                or ("sqlite:////tmp/codelens.db" if SERVERLESS else "sqlite:///./codelens.db"))
# Render / Neon give "postgres://" or "postgresql://"; SQLAlchemy needs the psycopg driver name.
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

IS_SQLITE = DATABASE_URL.startswith("sqlite")

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    connect_args={"check_same_thread": False} if IS_SQLITE else {},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
