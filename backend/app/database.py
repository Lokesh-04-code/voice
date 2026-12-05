"""Database engine, connection pooling, session factory, and health utilities."""

from collections.abc import Generator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool, QueuePool

from app.config import Settings, get_settings, normalize_database_url
from app.utils.logger import get_logger

logger = get_logger(__name__)

MISSING_DATABASE_URL_MSG = (
    "DATABASE_URL is not configured. Add your Supabase PostgreSQL connection string "
    "to backend/.env (e.g. postgresql+psycopg2://postgres.<PROJECT_REF>:<DB_PASSWORD>"
    "@aws-0-<REGION>.pooler.supabase.com:5432/postgres?sslmode=require)."
)


class Base(DeclarativeBase):
    """Base declarative class for SQLAlchemy ORM models."""


def _is_sqlite_url(database_url: str) -> bool:
    return database_url.startswith("sqlite")


def _is_postgres_url(database_url: str) -> bool:
    return database_url.startswith("postgresql") or database_url.startswith("postgres")


def _build_engine(
    database_url: str,
    *,
    pool_size: int = 10,
    max_overflow: int = 20,
    pool_timeout: int = 30,
    pool_recycle: int = 1800,
    ssl_mode: str = "require",
    use_null_pool: bool = False,
    echo: bool = False,
) -> Engine:
    """Construct a SQLAlchemy engine configured for Supabase PostgreSQL (or SQLite in tests)."""
    normalized_url = normalize_database_url(database_url)
    if not normalized_url:
        raise RuntimeError(MISSING_DATABASE_URL_MSG)

    connect_args: dict[str, Any] = {}
    engine_kwargs: dict[str, Any] = {
        "pool_pre_ping": True,
        "echo": echo,
    }

    if _is_sqlite_url(normalized_url):
        connect_args["check_same_thread"] = False
    elif _is_postgres_url(normalized_url):
        if ssl_mode and "sslmode=" not in normalized_url.lower():
            connect_args["sslmode"] = ssl_mode
        connect_args["connect_timeout"] = 10
        connect_args["application_name"] = "voiceguard-ai"

        if use_null_pool:
            engine_kwargs["poolclass"] = NullPool
        else:
            engine_kwargs["poolclass"] = QueuePool
            engine_kwargs["pool_size"] = pool_size
            engine_kwargs["max_overflow"] = max_overflow
            engine_kwargs["pool_timeout"] = pool_timeout
            engine_kwargs["pool_recycle"] = pool_recycle

    built_engine = create_engine(
        normalized_url,
        connect_args=connect_args,
        **engine_kwargs,
    )

    if _is_sqlite_url(normalized_url):
        @event.listens_for(built_engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA busy_timeout=5000;")
            cursor.close()

    return built_engine


def build_engine_from_settings(settings: Settings | None = None) -> Engine | None:
    """Build an engine from Settings if DATABASE_URL is configured; otherwise return None."""
    resolved = settings or get_settings()
    if not resolved.database_url:
        return None
    return _build_engine(
        resolved.database_url,
        pool_size=resolved.db_pool_size,
        max_overflow=resolved.db_max_overflow,
        pool_timeout=resolved.db_pool_timeout,
        pool_recycle=resolved.db_pool_recycle,
        ssl_mode=resolved.db_ssl_mode,
        use_null_pool=resolved.db_use_null_pool,
        echo=resolved.db_echo,
    )


_settings = get_settings()
engine: Engine | None = build_engine_from_settings(_settings)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_engine() -> Engine:
    """Return the active SQLAlchemy engine or raise if DATABASE_URL is unconfigured."""
    global engine, SessionLocal
    if engine is None:
        settings = get_settings()
        engine = build_engine_from_settings(settings)
        if engine is None:
            raise RuntimeError(MISSING_DATABASE_URL_MSG)
        SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return engine


def dispose_engine() -> None:
    """Dispose the active engine connection pool on shutdown."""
    if engine is not None:
        engine.dispose()


def init_db(target_engine: Engine | None = None) -> None:
    """Create all database tables if they do not exist."""
    import app.models.db_models  # noqa: F401 - registers ORM metadata

    active_engine = target_engine or get_engine()
    Base.metadata.create_all(bind=active_engine)


def get_db() -> Generator[Session, None, None]:
    """Yield a transaction-safe SQLAlchemy session with automatic rollback on error."""
    active_engine = get_engine()
    db = sessionmaker(autocommit=False, autoflush=False, bind=active_engine)()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@contextmanager
def session_scope(target_engine: Engine | None = None) -> Generator[Session, None, None]:
    """Transactional context manager for standalone scripts and background jobs."""
    active_engine = target_engine or get_engine()
    db = sessionmaker(autocommit=False, autoflush=False, bind=active_engine)()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def check_database_health(target_engine: Engine | None = None) -> bool:
    """Verify database connectivity via a lightweight SELECT 1 probe."""
    try:
        active_engine = target_engine or get_engine()
        with active_engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except (SQLAlchemyError, RuntimeError) as exc:
        logger.error("Database health check failed", extra={"error": str(exc)})
        return False


def get_database_dialect(target_engine: Engine | None = None) -> str:
    """Return the active database dialect name (e.g. postgresql, sqlite, or unconfigured)."""
    active_engine = target_engine or engine
    if active_engine is None:
        return "unconfigured"
    return active_engine.dialect.name
