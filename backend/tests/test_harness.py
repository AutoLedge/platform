"""The harness itself: the guard that keeps tests on the local test database.
Isolation and committed sessions are exercised by every database test and by
test_reconciliation_concurrency.py."""

import pytest

from tests.support import assert_local_test_database


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://postgres:pw@db.abcdefghij.supabase.co:5432/postgres",
        "postgresql://postgres:pw@aws-0-us-east-1.pooler.supabase.com:5432/postgres",
        "postgresql://postgres:pw@127.0.0.1:5432/postgres",  # right host, wrong port
        "postgresql://postgres:pw@localhost:5432/postgres",
    ],
)
def test_guard_refuses_anything_but_the_local_test_database(url):
    with pytest.raises(RuntimeError):
        assert_local_test_database(url)


def test_guard_accepts_the_local_test_database():
    assert_local_test_database(
        "postgresql+psycopg2://postgres:postgres@127.0.0.1:54322/postgres"
    )
