from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect as sa_inspect
import logging
import os

from .database import engine, Base, SessionLocal
from . import models
from .routers import auth, users, games, tournaments

logger = logging.getLogger(__name__)


def _migrate_schema():
    """Drop and recreate tables if the schema is outdated (old username-based schema)."""
    inspector = sa_inspect(engine)
    if inspector.has_table("users"):
        columns = [c["name"] for c in inspector.get_columns("users")]
        if "first_name" not in columns:
            logger.warning("Outdated DB schema detected — recreating all tables.")
            Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def _bootstrap_admin():
    """Create the first admin user from env vars if no users exist yet."""
    admin_email = os.getenv("ADMIN_EMAIL", "").strip().lower()
    admin_password = os.getenv("ADMIN_PASSWORD", "").strip()
    if not admin_email or not admin_password:
        return

    db = SessionLocal()
    try:
        if db.query(models.User).count() == 0:
            from .auth import hash_password
            user = models.User(
                first_name=os.getenv("ADMIN_FIRST_NAME", "Admin"),
                last_name=os.getenv("ADMIN_LAST_NAME", "User"),
                email=admin_email,
                hashed_password=hash_password(admin_password),
                role=models.UserRole.admin,
            )
            db.add(user)
            db.commit()
            logger.info("Bootstrap admin created: %s", admin_email)
    except Exception as e:
        logger.error("Bootstrap admin failed: %s", e)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    _migrate_schema()
    _bootstrap_admin()
    yield


app = FastAPI(
    title="Here I Stand – Game Tracker",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(games.router)
app.include_router(tournaments.router)


@app.get("/health", include_in_schema=False)
def health():
    return {"status": "ok"}


# Serve frontend
frontend_dir = os.path.join(os.path.dirname(__file__), "..", "..", "frontend")
if os.path.isdir(frontend_dir):
    app.mount("/static", StaticFiles(directory=os.path.join(frontend_dir, "static")), name="static")

    @app.get("/", include_in_schema=False)
    def serve_index():
        return FileResponse(os.path.join(frontend_dir, "index.html"))

    @app.get("/{path:path}", include_in_schema=False)
    def serve_spa(path: str):
        file_path = os.path.join(frontend_dir, path)
        if os.path.isfile(file_path):
            return FileResponse(file_path)
        return FileResponse(os.path.join(frontend_dir, "index.html"))
