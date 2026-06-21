"""Pytest fixtures — an isolated test database built from the ORM metadata (no Alembic needed).

Uses a separate database (default `aonami_collections_test`) on the same server so it never
touches the seeded demo data. Tables are dropped + recreated once per session.
"""

from __future__ import annotations

import os

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

TEST_DB = os.environ.get("TEST_DB_NAME", "aonami_collections_test")
ADMIN_URL = os.environ.get(
    "ADMIN_DATABASE_URL", "postgresql://aonami:aonami@localhost:5433/postgres"
)
TEST_URL = f"postgresql+psycopg://aonami:aonami@localhost:5433/{TEST_DB}"

# Point the app at the test DB BEFORE importing app modules.
os.environ["DATABASE_URL"] = TEST_URL
os.environ["PROVIDER_MODE"] = "mock"


def _ensure_database() -> None:
    with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (TEST_DB,)
        ).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{TEST_DB}"')


# NOTE: not autouse — pure-engine tests (test_engine, test_delinquency) must run with no DB.
# Only db/client fixtures depend on this, so the test database is touched only when needed.
@pytest.fixture(scope="session")
def _schema():
    _ensure_database()
    from sqlalchemy import text

    import app.comms.models  # noqa: F401 — register comms-schema tables
    import app.compliance.models  # noqa: F401 — register compliance-schema tables
    import app.connectors.models  # noqa: F401 — register connectors-schema tables
    import app.ml.models  # noqa: F401 — register ml-schema tables
    import app.models  # noqa: F401
    from app.core.db import Base

    engine = create_engine(TEST_URL, future=True)
    with engine.begin() as conn:
        conn.execute(text("CREATE SCHEMA IF NOT EXISTS compliance"))
        conn.execute(text("CREATE SCHEMA IF NOT EXISTS connectors"))
        conn.execute(text("CREATE SCHEMA IF NOT EXISTS ml"))
        conn.execute(text("CREATE SCHEMA IF NOT EXISTS comms"))
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    engine.dispose()


@pytest.fixture()
def db(_schema):
    engine = create_engine(TEST_URL, future=True)
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(_schema):
    from app.main import app

    return TestClient(app)
