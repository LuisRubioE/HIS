from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
import os

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    # In production, refuse to fall back to an ephemeral local SQLite file —
    # that would silently run on throwaway storage if the env var is missing.
    if os.getenv("ENVIRONMENT", "development").lower() == "production":
        raise RuntimeError("DATABASE_URL must be set in production")
    DATABASE_URL = "sqlite:///./his.db"

# Railway provides postgres:// URLs; SQLAlchemy requires postgresql://
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

if DATABASE_URL.startswith("sqlite"):
    engine = create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False},
    )
else:
    # Managed Postgres (Railway) drops idle connections at the proxy/server,
    # so hand out a connection only after a cheap liveness check (pool_pre_ping)
    # and recycle connections well before the server's idle timeout. Without
    # this, the first request after an idle spell got a dead connection and
    # stalled while SQLAlchemy detected the break and reconnected — a common
    # cause of "it's slow lately". A slightly larger pool also avoids queuing
    # when a page fires a couple of requests at once.
    # pool_size is what the pool RETAINS after a burst — every retained
    # connection keeps a Postgres backend process (and its memory) alive on
    # the DB service. 5 retained + 15 overflow keeps the same burst headroom
    # (total 20, above the 16-thread request pool in main.py) while idle
    # steady-state holds half the backends it used to; overflow connections
    # close as soon as they are returned.
    engine = create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        pool_recycle=1800,      # recycle connections every 30 min
        pool_size=5,
        max_overflow=15,
    )
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
