"""Database rules the N3 spot checks verified by hand, now permanent."""

import datetime as dt
import uuid
from contextlib import contextmanager
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from autoledge.models import FinancialAccount, MembershipRole, Transaction, User
from tests.factories import add_member, make_business, make_user

APP_TABLES = {
    "profiles",
    "businesses",
    "business_memberships",
    "plaid_items",
    "financial_accounts",
    "transactions",
}


@contextmanager
def rejected(db_session, constraint):
    """The statements inside must fail on `constraint`. The savepoint keeps
    the session usable afterwards."""
    with pytest.raises(IntegrityError) as caught:
        with db_session.begin_nested():
            yield
    assert constraint in str(caught.value)


# --- RLS ---------------------------------------------------------------------


def test_every_public_table_has_rls_and_no_policies(db_session):
    rows = db_session.execute(
        text("select tablename, rowsecurity from pg_tables where schemaname = 'public'")
    ).all()
    tables = {name: rls for name, rls in rows}
    assert APP_TABLES <= set(tables)
    assert "alembic_version" in tables  # included: the first migration enables it
    assert [name for name, rls in tables.items() if not rls] == []
    policies = db_session.scalar(
        text("select count(*) from pg_policies where schemaname = 'public'")
    )
    assert policies == 0


# --- auth.users triggers -----------------------------------------------------


def test_sign_up_trigger_creates_the_profile(db_session):
    user = make_user(db_session, email="new@example.test", full_name="Grace Hopper")
    assert (user.email, user.full_name) == ("new@example.test", "Grace Hopper")


def test_email_change_is_copied_to_the_profile(db_session):
    user = make_user(db_session, email="old@example.test")
    db_session.execute(
        text("update auth.users set email = :email where id = :id"),
        {"email": "changed@example.test", "id": user.id},
    )
    db_session.expire_all()
    assert db_session.get(User, user.id).email == "changed@example.test"


# --- businesses.currency (N25) -----------------------------------------------


def test_business_currency_defaults_to_cad(db_session):
    business = make_business(db_session, make_user(db_session))
    db_session.refresh(business)
    assert business.currency == "CAD"


@pytest.mark.parametrize("value", ["usd", "US", "USDX", ""])
def test_business_currency_must_be_three_uppercase_letters(db_session, value):
    business = make_business(db_session, make_user(db_session))
    with rejected(db_session, "businesses_currency_check"):
        db_session.execute(
            text("update businesses set currency = :c where id = :b"),
            {"c": value, "b": business.id},
        )


# --- business_memberships ----------------------------------------------------


def test_only_one_owner_per_business(db_session):
    owner, second = make_user(db_session), make_user(db_session)
    business = make_business(db_session, owner)
    with rejected(db_session, "business_memberships_one_owner_idx"):
        add_member(db_session, business, second, role=MembershipRole.OWNER)


def test_member_alongside_the_owner_is_fine(db_session):
    owner, member = make_user(db_session), make_user(db_session)
    business = make_business(db_session, owner)
    add_member(db_session, business, member)  # no error


def test_unknown_role_is_rejected(db_session):
    owner, other = make_user(db_session), make_user(db_session)
    business = make_business(db_session, owner)
    with rejected(db_session, "business_memberships_role_check"):
        db_session.execute(
            text(
                "insert into business_memberships (business_id, user_id, role) "
                "values (:b, :u, 'admin')"
            ),
            {"b": business.id, "u": other.id},
        )


# --- transactions: composite foreign key (N1) --------------------------------


def _account(db_session, business):
    account = FinancialAccount(
        business_id=business.id,
        plaid_account_id=f"acc-{uuid.uuid4()}",
        name="Chequing",
        type="depository",
    )
    db_session.add(account)
    db_session.flush()
    return account


def _transaction(business, account):
    return Transaction(
        business_id=business.id,
        account_id=account.id,
        plaid_transaction_id=f"txn-{uuid.uuid4()}",
        amount=Decimal("12.34"),
        currency="CAD",
        date=dt.date(2026, 11, 1),
        pending=False,
        description="COFFEE",
    )


def test_transaction_in_its_accounts_business_is_fine(db_session):
    business = make_business(db_session, make_user(db_session))
    db_session.add(_transaction(business, _account(db_session, business)))
    db_session.flush()  # no error


def test_transaction_in_another_business_than_its_account_is_rejected(db_session):
    user = make_user(db_session)
    a, b = make_business(db_session, user, "A"), make_business(db_session, user, "B")
    account = _account(db_session, a)
    with rejected(db_session, "transactions_account_id_business_id_fkey"):
        db_session.add(_transaction(b, account))
        db_session.flush()
