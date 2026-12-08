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


# The cases for the business currency backfill (N25): each business's accounts
# as (currency, inactive), and the currency the migration must give it.
BACKFILL_CASES = {
    "one currency": ([("USD", False), ("USD", False)], "USD"),
    "most common wins": ([("USD", False), ("EUR", False), ("EUR", False)], "EUR"),
    "tie goes alphabetically": ([("USD", False), ("GBP", False)], "GBP"),
    "lowercase counts": ([("usd", False), ("usd", False), ("EUR", False)], "USD"),
    "inactive ignored": ([("USD", True), ("USD", True), ("EUR", False)], "EUR"),
    "only inactive or null": ([("USD", True), (None, False)], "CAD"),
    "not a code ignored": ([("US", False), ("DOLLAR", False)], "CAD"),
    "no accounts": ([], "CAD"),
}


@pytest.mark.migration_chain
def test_business_currency_backfill(engine):
    """Downgrade one step (before businesses.currency), insert businesses and
    accounts with raw SQL, upgrade, and check what the backfill chose.
    Excluded from the normal run: it changes the schema."""
    down = alembic("downgrade", "16d1deff82e9")
    assert down.returncode == 0, down.stderr
    ids = {}
    try:
        with engine.begin() as conn:
            for case, (accounts, _) in BACKFILL_CASES.items():
                ids[case] = conn.scalar(
                    text("insert into businesses (name) values (:n) returning id"),
                    {"n": f"backfill: {case}"},
                )
                for currency, inactive in accounts:
                    conn.execute(
                        text(
                            "insert into financial_accounts (business_id, "
                            "plaid_account_id, name, type, currency, inactive_since) "
                            "values (:b, gen_random_uuid()::text, 'Account', "
                            "'depository', :c, "
                            "case when :inactive then now() end)"
                        ),
                        {"b": ids[case], "c": currency, "inactive": inactive},
                    )
        up = alembic("upgrade", "head")
        assert up.returncode == 0, up.stderr
        with engine.connect() as conn:
            got = {
                case: conn.scalar(
                    text("select currency from businesses where id = :b"),
                    {"b": business_id},
                )
                for case, business_id in ids.items()
            }
        assert got == {case: want for case, (_, want) in BACKFILL_CASES.items()}
    finally:
        alembic("upgrade", "head")  # leave the schema current even on failure
        with engine.begin() as conn:  # accounts go with them (ON DELETE CASCADE)
            conn.execute(
                text("delete from businesses where id = any(:ids)"),
                {"ids": list(ids.values())},
            )
