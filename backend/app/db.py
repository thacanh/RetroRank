from datetime import UTC, datetime
from functools import lru_cache

from sqlalchemy import URL, create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings

SCHEMA_REVISION = "0003_checkpoint_jobs"


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


@lru_cache
def engine() -> Engine:
    config = settings()
    url = URL.create(
        drivername="mysql+pymysql",
        username=config.db_user,
        password=config.db_password.get_secret_value(),
        host=config.db_host,
        port=config.db_port,
        database=config.db_name,
        query={"charset": "utf8mb4"},
    )
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_recycle=1800,
        isolation_level="READ COMMITTED",
        hide_parameters=True,
        connect_args={
            "connect_timeout": 3,
            "read_timeout": 8,
            "write_timeout": 8,
            "init_command": "SET SESSION time_zone = '+00:00'",
        },
    )


@lru_cache
def sessions() -> sessionmaker[Session]:
    return sessionmaker(engine(), expire_on_commit=False)


def database_status() -> tuple[str, str]:
    with engine().connect() as connection:
        version = connection.scalar(text("SELECT VERSION()"))
        revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
        if not isinstance(version, str) or not version.startswith("8.4."):
            raise RuntimeError("Unexpected database version")
        if revision != SCHEMA_REVISION:
            raise RuntimeError("Unexpected schema revision")
        return version, revision
