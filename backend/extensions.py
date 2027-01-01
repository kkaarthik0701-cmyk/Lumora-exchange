"""Shared Flask extension instances (imported across models and routes)."""

from pathlib import Path

from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event
from sqlalchemy.engine import Engine

_MIGRATIONS_DIR = str(Path(__file__).resolve().parent / "migrations")

db = SQLAlchemy()
migrate = Migrate(directory=_MIGRATIONS_DIR)
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["300 per minute"],
)


@event.listens_for(Engine, "connect")
def _configure_sqlite_connection(dbapi_connection, _connection_record) -> None:
    """Enable FK enforcement and a busy timeout on every new SQLite DBAPI connection."""
    if dbapi_connection.__class__.__module__.startswith("sqlite3"):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=15000")
        finally:
            cursor.close()
