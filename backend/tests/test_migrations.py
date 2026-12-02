"""The migration chain: models match migrations, and the chain reverses cleanly."""

import pytest
from sqlalchemy import text

from tests.conftest import alembic


def test_models_match_migrations(engine):
    result = alembic("check")
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "No new upgrade operations detected" in output


@pytest.mark.migration_chain
def test_chain_round_trip(engine):
    """downgrade base empties everything the migrations created; upgrade head
    builds it again. Excluded from the normal run: it drops every table."""
    down = alembic("downgrade", "base")
    assert down.returncode == 0, down.stderr
    with engine.connect() as conn:
        tables = set(
            conn.scalars(
                text("select tablename from pg_tables where schemaname = 'public'")
            )
        )
        events = set(
            conn.scalars(
                text(
                    "select evtname from pg_event_trigger where evtname = 'ensure_rls'"
                )
            )
        )
        triggers = set(
            conn.scalars(
                text(
                    "select tgname from pg_trigger where tgname in "
                    "('on_auth_user_created', 'on_auth_user_email_changed')"
                )
            )
        )
    assert tables <= {"alembic_version"}
    assert events == set() and triggers == set()
    up = alembic("upgrade", "head")
    assert up.returncode == 0, up.stderr
    check = alembic("check")
    assert check.returncode == 0, check.stdout + check.stderr
