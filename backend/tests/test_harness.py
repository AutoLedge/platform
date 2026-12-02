"""The harness itself: guard, rollback isolation, signed-in requests, committed
sessions."""

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from autoledge.models import Business
from tests.factories import make_business, make_user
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


def test_rollback_isolation_part_1(db_session):
    make_business(db_session, make_user(db_session), name="Isolation Co")
    query = select(Business).where(Business.name == "Isolation Co")
    assert db_session.scalar(query) is not None


def test_rollback_isolation_part_2(db_session):
    # Runs right after part 1 (file order): its business must be gone.
    query = select(Business).where(Business.name == "Isolation Co")
    assert db_session.scalar(query) is None


def test_signed_in_request_needs_no_real_supabase(client, db_session, headers_for):
    user = make_user(db_session, email="harness@example.test")
    response = client.get("/me", headers=headers_for(user))
    assert response.status_code == 200
    assert response.json()["id"] == str(user.id)


def test_committed_sessions_see_each_other_and_conflict_on_row_locks(committed):
    with committed() as a, committed() as b:
        business = Business(name="Lock Co")
        a.add(business)
        a.commit()
        business_id = business.id
        # Session b sees the committed row.
        assert b.get(Business, business_id) is not None
        # a takes the row lock and keeps its transaction open ...
        a.execute(select(Business).where(Business.id == business_id).with_for_update())
        # ... so b can't take it without waiting: this is how N21 will test two
        # requests racing for one invoice.
        with pytest.raises(OperationalError) as caught:
            b.execute(
                select(Business)
                .where(Business.id == business_id)
                .with_for_update(nowait=True)
            )
        # 55P03 = lock_not_available
        assert getattr(caught.value.orig, "pgcode", None) == "55P03"


def test_committed_data_is_removed_afterwards(db_session):
    # Runs right after the test above (file order).
    query = select(Business).where(Business.name == "Lock Co")
    assert db_session.scalar(query) is None
