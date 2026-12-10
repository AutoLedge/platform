"""Shared helpers for the tests. Must not import autoledge: conftest.py imports
this module before it sets the test environment."""

import time
from types import SimpleNamespace

import jwt
from sqlalchemy.engine import make_url

# The local Supabase stack that `supabase start` runs from backend/supabase.
TEST_DB_HOST = "127.0.0.1"
TEST_DB_PORT = 54322
# +psycopg2: the project's driver. SQLAlchemy 2.1 maps plain postgresql:// to
# psycopg 3, which is not installed.
TEST_DATABASE_URL = (
    f"postgresql+psycopg2://postgres:postgres@{TEST_DB_HOST}:{TEST_DB_PORT}/postgres"
)
TEST_SUPABASE_URL = "http://127.0.0.1:54321"


def assert_local_test_database(url: str) -> None:
    """Refuse to run against anything but the local test database.

    Tests roll back, truncate and rebuild tables. Pointed at the shared dev
    database that would be destructive, so this runs before any connection."""
    parsed = make_url(url)
    if parsed.host not in (TEST_DB_HOST, "localhost") or parsed.port != TEST_DB_PORT:
        raise RuntimeError(
            f"Refusing to run tests against {parsed.host}:{parsed.port}. "
            "Tests only run against the local test database on "
            f"{TEST_DB_HOST}:{TEST_DB_PORT}."
        )


class FakeJWKS:
    """Stands in for Supabase's key set: verifies against our own test key."""

    def __init__(self, key):
        self.key = key
        self.down = False  # True simulates the key endpoint being unreachable

    def get_signing_key_from_jwt(self, token):
        if self.down:
            raise jwt.exceptions.PyJWKClientConnectionError("simulated outage")
        return SimpleNamespace(key=self.key.public_key())


def make_token(
    key, sub, *, aud="authenticated", iss=None, exp_in=600, alg="ES256", **extra
):
    """A Supabase-shaped access token signed with the throwaway test key."""
    if iss is None:
        # Imported late: the environment is set by conftest.py.
        from autoledge.core.config import settings

        iss = f"{settings.SUPABASE_URL}/auth/v1"
    claims = {
        "sub": str(sub),
        "aud": aud,
        "iss": iss,
        "exp": int(time.time()) + exp_in,
        **extra,
    }
    if alg == "HS256":  # the algorithm the API must refuse
        return jwt.encode(claims, "x" * 32, algorithm="HS256")
    return jwt.encode(claims, key, algorithm=alg, headers={"kid": "test"})


def count_statements(session, call) -> int:
    """How many SQL statements `call()` runs on `session`'s connection."""
    from sqlalchemy import event

    seen = []

    def record(*args):
        seen.append(args)

    connection = session.connection()
    event.listen(connection, "before_cursor_execute", record)
    try:
        call()
    finally:
        event.remove(connection, "before_cursor_execute", record)
    return len(seen)
