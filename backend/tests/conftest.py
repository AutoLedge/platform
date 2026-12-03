"""Test configuration.

autoledge loads its settings when it is first imported, so this file sets the
environment BEFORE any autoledge import (pytest loads conftest.py first). Real
environment variables beat .env files, so the tests never read
backend/.env.development and can never reach the shared dev database or Plaid.
Values already exported in your shell are overwritten on purpose.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from tests.support import (
    TEST_DATABASE_URL,
    TEST_SUPABASE_URL,
    FakeJWKS,
    assert_local_test_database,
    make_token,
)

# Every field of autoledge.core.config.Settings, so none falls back to the file.
TEST_ENV = {
    "APP_ENV": "development",
    "ENVIRONMENT": "development",
    "DEBUG": "false",
    "DATABASE_URL": TEST_DATABASE_URL,
    "SUPABASE_URL": TEST_SUPABASE_URL,
    "CORS_ORIGINS": "http://localhost:5173",
    "PLAID_CLIENT_ID": "test-client-id",
    "PLAID_SECRET": "test-secret",
    "PLAID_COUNTRY_CODES": "CA,US",
    "PLAID_TOKEN_ENCRYPTION_KEY": Fernet.generate_key().decode(),
    # A dummy: the autouse fixture below stops any real Storage call, and the
    # local-Storage tests get the stack's real key from the CLI at run time.
    "SUPABASE_SECRET_KEY": "test-supabase-secret-key",
    # Blank parses to None (unset), and stops the env file from supplying one.
    "PLAID_WEBHOOK_URL": "",
}
os.environ.update(TEST_ENV)

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def no_plaid_network(monkeypatch):
    """Tests never talk to Plaid: any attempt fails loudly."""
    from autoledge.services import plaid as plaid_service

    def refuse(*args, **kwargs):
        raise AssertionError("Tests must not call Plaid")

    monkeypatch.setattr(plaid_service, "client", refuse)


# Fixtures that give a test its own Storage: the real local stack, or an
# in-memory fake. Any other test that reaches the network fails loudly.
STORAGE_FIXTURES = ("local_storage", "fake_storage")


@pytest.fixture(autouse=True)
def no_storage_network(request, monkeypatch):
    """Tests never talk to Storage unless they ask for a Storage fixture."""
    if any(name in request.fixturenames for name in STORAGE_FIXTURES):
        return
    from autoledge.services import storage as storage_service

    def refuse(*args, **kwargs):
        raise AssertionError(
            "Tests must not call Storage (use local_storage or a fake)"
        )

    monkeypatch.setattr(storage_service, "_network_transport", refuse)


@pytest.fixture
def fake_storage():
    """An in-memory Storage that the app's routes use instead of the real one
    (see tests/fakes.py). Set `.failing = {"delete"}` to simulate an outage."""
    from autoledge.main import app
    from autoledge.services.storage import get_storage
    from tests.fakes import FakeStorage

    fake = FakeStorage()
    app.dependency_overrides[get_storage] = lambda: fake
    try:
        yield fake
    finally:
        app.dependency_overrides.pop(get_storage, None)


@pytest.fixture(scope="session")
def local_storage_key():
    """The local stack's secret key, read from the Supabase CLI at run time.
    Never printed: a failure message names the problem, not the output."""
    try:
        result = subprocess.run(
            ["supabase", "status", "-o", "env"],
            cwd=BACKEND,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except OSError, subprocess.TimeoutExpired:
        result = None
    values = {}
    if result is not None and result.returncode == 0:
        for line in result.stdout.splitlines():
            name, sep, value = line.partition("=")
            if sep:
                values[name.strip()] = value.strip().strip('"')
    key = values.get("SECRET_KEY") or values.get("SERVICE_ROLE_KEY")
    if not key:
        pytest.exit(
            "Local Supabase Storage not available (the Supabase CLI is missing or "
            "the stack is stopped). Start it with: cd backend; supabase start",
            returncode=3,
        )
    from pydantic import SecretStr

    return SecretStr(key)


@pytest.fixture
def local_storage(engine, local_storage_key):
    """The real invoice-files bucket on the local stack (created by the
    migrations, which `engine` applies). Every path passed to upload() is
    deleted when the test ends."""
    from autoledge.core.config import settings
    from autoledge.services.storage import StorageService

    class TrackingStorage(StorageService):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.created: list[str] = []

        def upload(self, path, data, content_type):
            self.created.append(path)
            super().upload(path, data, content_type)

    service = TrackingStorage(settings.SUPABASE_URL, local_storage_key)
    try:
        yield service
    finally:
        for path in service.created:
            StorageService(settings.SUPABASE_URL, local_storage_key).delete(path)


def _database_url() -> str:
    from autoledge.core.config import settings

    return settings.DATABASE_URL.get_secret_value()


def alembic(*args: str) -> subprocess.CompletedProcess[str]:
    """Run Alembic as a subprocess (keeps its logging setup out of pytest)."""
    assert_local_test_database(_database_url())
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND,
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture(scope="session")
def engine():
    """The app's engine, after proving it points at the local test database,
    and after building the schema from the Alembic chain (a no-op when current)."""
    try:
        assert_local_test_database(_database_url())
    except RuntimeError as exc:
        pytest.exit(str(exc), returncode=3)

    from autoledge.db.session import engine as app_engine

    try:
        with app_engine.connect() as conn:
            conn.execute(text("select 1"))
    except OperationalError:
        pytest.exit(
            "Test database not reachable on 127.0.0.1:54322. "
            "Start it with: cd backend; supabase start",
            returncode=3,
        )
    result = alembic("upgrade", "head")
    if result.returncode != 0:
        pytest.exit(
            f"alembic upgrade head failed:\n{result.stderr[-2000:]}", returncode=3
        )
    return app_engine


@pytest.fixture
def db_session(engine):
    """A session whose work is rolled back after the test. The route's own
    db.commit() only releases a savepoint."""
    conn = engine.connect()
    outer = conn.begin()
    session = Session(bind=conn, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        conn.close()


@pytest.fixture(scope="session")
def signing_key():
    return ec.generate_private_key(ec.SECP256R1())


@pytest.fixture
def fake_jwks(signing_key, monkeypatch):
    """Replaces Supabase's key set with the test key. Set `.down = True` to
    simulate the key endpoint being unreachable."""
    from autoledge.core import security

    jwks = FakeJWKS(signing_key)
    monkeypatch.setattr(security, "_jwks_client", lambda: jwks)
    return jwks


@pytest.fixture
def headers_for(signing_key):
    """headers_for(user_or_id, **claims) -> Authorization header for that user."""

    def build(user, **claims):
        sub = getattr(user, "id", user)
        return {"Authorization": f"Bearer {make_token(signing_key, sub, **claims)}"}

    return build


@pytest.fixture
def client(db_session, fake_jwks):
    """The real app, using the rolled-back session and the test signing key."""
    from autoledge.db.session import get_db
    from autoledge.main import app

    app.dependency_overrides[get_db] = lambda: db_session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def committed(engine):
    """A session factory whose sessions really commit: for tests of row locks
    and requests racing, which a rolled-back session can't show. Everything the
    app and auth tables hold is wiped afterwards (local test database only)."""
    factory = sessionmaker(bind=engine)
    try:
        yield factory
    finally:
        _wipe(engine)


def _wipe(engine) -> None:
    from autoledge.db.base import Base

    assert_local_test_database(_database_url())
    tables = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"truncate table {tables} restart identity cascade"))
        conn.execute(text("delete from auth.users"))
