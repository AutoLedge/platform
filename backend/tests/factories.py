"""Small helpers that create rows through a given session."""

import datetime as dt
import json
import uuid
from decimal import Decimal

from sqlalchemy import text

from autoledge.models import (
    Business,
    BusinessMembership,
    Counterparty,
    FinancialAccount,
    Invoice,
    InvoiceDirection,
    InvoiceFile,
    MatchSource,
    MatchStatus,
    MembershipRole,
    PlaidEnvironment,
    PlaidItem,
    ReconciliationMatch,
    Transaction,
    User,
)


def make_user(session, *, email=None, full_name="Test User") -> User:
    """Insert into auth.users; the sign-up trigger creates the profile row."""
    user_id = uuid.uuid4()
    session.execute(
        text(
            "insert into auth.users (id, email, raw_user_meta_data) "
            "values (:id, :email, cast(:meta as jsonb))"
        ),
        {
            "id": user_id,
            "email": email or f"{user_id}@example.test",
            "meta": json.dumps({"full_name": full_name}),
        },
    )
    session.flush()
    user = session.get(User, user_id)
    assert user is not None, "the sign-up trigger did not create a profile"
    return user


def make_business(
    session, owner: User, name="Test Co", currency: str | None = None
) -> Business:
    business = Business(name=name)
    if currency is not None:  # otherwise the database default, CAD
        business.currency = currency
    session.add(business)
    session.flush()
    session.add(
        BusinessMembership(
            business_id=business.id, user_id=owner.id, role=MembershipRole.OWNER
        )
    )
    session.flush()
    return business


def add_member(
    session, business: Business, user: User, role=MembershipRole.MEMBER
) -> BusinessMembership:
    membership = BusinessMembership(business_id=business.id, user_id=user.id, role=role)
    session.add(membership)
    session.flush()
    return membership


def make_counterparty(
    session, business: Business, name="Acme Supplies Ltd"
) -> Counterparty:
    # normalized_name is naive on purpose: the real normalisation arrives in N20.
    counterparty = Counterparty(
        business_id=business.id, name=name, normalized_name=name.strip().lower()
    )
    session.add(counterparty)
    session.flush()
    return counterparty


def make_invoice(
    session,
    business: Business,
    counterparty: Counterparty,
    *,
    number="INV-1",
    direction=InvoiceDirection.PAYABLE,
    issue_date=dt.date(2026, 11, 15),
    due_date=dt.date(2026, 12, 15),
    currency="CAD",
    total=Decimal("100.00"),
    amount_matched=None,
    created_by: User | None = None,
) -> Invoice:
    """amount_matched=None leaves it to the database default (0)."""
    invoice = Invoice(
        business_id=business.id,
        counterparty_id=counterparty.id,
        direction=direction,
        invoice_number=number,
        issue_date=issue_date,
        due_date=due_date,
        currency=currency,
        total=total,
        created_by=created_by.id if created_by else None,
    )
    if amount_matched is not None:
        invoice.amount_matched = amount_matched
    session.add(invoice)
    session.flush()
    return invoice


def make_invoice_file(
    session,
    invoice: Invoice,
    *,
    path=None,
    sha256="a" * 64,
    size_bytes=1024,
    uploaded_by: User | None = None,
) -> InvoiceFile:
    invoice_file = InvoiceFile(
        business_id=invoice.business_id,
        invoice_id=invoice.id,
        storage_path=path or f"{invoice.business_id}/{invoice.id}/{uuid.uuid4()}",
        original_filename="invoice.xlsx",
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        size_bytes=size_bytes,
        sha256=sha256,
        uploaded_by=uploaded_by.id if uploaded_by else None,
    )
    session.add(invoice_file)
    session.flush()
    return invoice_file


def make_plaid_item(session, business: Business, **overrides) -> PlaidItem:
    """An Item with a dummy token ciphertext: tests never call Plaid."""
    values = {
        "business_id": business.id,
        "plaid_item_id": f"item-{uuid.uuid4()}",
        "access_token_ciphertext": "not-a-real-token",
        "plaid_environment": PlaidEnvironment.SANDBOX,
        "institution_name": "Test Bank",
    } | overrides
    item = PlaidItem(**values)
    session.add(item)
    session.flush()
    return item


def make_financial_account(
    session, business: Business, item: PlaidItem | None = None, **overrides
) -> FinancialAccount:
    """item=None: an account with no Item (as after the Item was removed)."""
    values = {
        "business_id": business.id,
        "plaid_item_id": item.id if item else None,
        "plaid_account_id": f"acc-{uuid.uuid4()}",
        "name": "Business Chequing",
        "mask": "4821",
        "type": "depository",
        "currency": "CAD",
    } | overrides
    account = FinancialAccount(**values)
    session.add(account)
    session.flush()
    return account


def make_transaction(session, account: FinancialAccount, **overrides) -> Transaction:
    """Posted, live, CAD, 100.00 money out (Plaid sign: positive = out)."""
    values = {
        "business_id": account.business_id,
        "account_id": account.id,
        "plaid_transaction_id": f"txn-{uuid.uuid4()}",
        "amount": Decimal("100.00"),
        "currency": "CAD",
        "date": dt.date(2026, 11, 20),
        "pending": False,
        "removed_at": None,
        "description": "POS ACME SUPPLIES 1234",
        "merchant_name": "Acme Supplies",
        "category": None,
    } | overrides
    transaction = Transaction(**values)
    session.add(transaction)
    session.flush()
    return transaction


_DEFAULT = object()


def make_match(
    session,
    invoice: Invoice,
    transaction: Transaction,
    *,
    status=MatchStatus.CONFIRMED,
    amount=_DEFAULT,
    source=MatchSource.MANUAL,
    score=None,
    reasons=None,
    decided_by: User | None = None,
    business_id=None,
) -> ReconciliationMatch:
    """A stored decision. amount defaults to the invoice's total when
    confirmed and to None when rejected. Does NOT update the invoice's
    amount_matched: tests that need it set it themselves."""
    if amount is _DEFAULT:
        amount = invoice.total if status == MatchStatus.CONFIRMED else None
    match = ReconciliationMatch(
        business_id=business_id or invoice.business_id,
        invoice_id=invoice.id,
        transaction_id=transaction.id,
        amount=amount,
        status=status,
        source=source,
        score=score,
        reasons=reasons,
        decided_by=decided_by.id if decided_by else None,
    )
    session.add(match)
    session.flush()
    return match
