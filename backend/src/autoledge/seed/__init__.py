"""`uv run seed-invoices <business_id>`: demo invoices for the Plaid Sandbox.

DEVELOPMENT ONLY. It writes to the database the development settings point at
(backend/.env.development: the shared dev database, not the local test stack)
and refuses to run when ENVIRONMENT isn't "development".

From the business's live, posted, unmarked transactions with a currency it
creates payable invoices for money out and receivable invoices for money in,
with the exact amount and currency, so the suggestions have something to find;
plus four invoices no transaction pays (one overdue) and two same-amount
recurring bills. Every invoice number starts with SEED-. It never creates
matches and uploads nothing to Storage. For each invoice created it writes an
Invoice Template v1 workbook (SEED-<n>.xlsx) to the output folder.

Re-running skips the invoices that already exist. `--remove` deletes the
business's SEED- invoices, except those with a confirmed match or a file.

It prints counts and the output folder only: never amounts or descriptions.
"""

import argparse
import dataclasses
import datetime as dt
import io
import re
import sys
import uuid
import warnings
from collections import defaultdict
from decimal import Decimal
from importlib import resources
from pathlib import Path

import openpyxl
from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from autoledge.core.config import BACKEND_DIR, settings
from autoledge.models import (
    Business,
    Counterparty,
    Invoice,
    InvoiceFile,
    MatchStatus,
    ReconciliationMatch,
    Transaction,
)
from autoledge.schemas.invoice import InvoiceCreate
from autoledge.services.counterparties import normalize_name
from autoledge.services.invoices import new_invoice

PREFIX = "SEED-"
DEFAULT_OUT = BACKEND_DIR / "seed_output"
TEMPLATE = "invoice_template_v1.xlsx"
MAX_PAYABLE = 12
MAX_RECEIVABLE = 6
NOTES = "Seed invoice for trying reconciliation (uv run seed-invoices)."

# Invoices no transaction pays: (number, counterparty, direction, total, overdue).
UNPAID = [
    ("SEED-OPEN-1", "Northwind Office Supply", "payable", "248.60", True),
    ("SEED-OPEN-2", "Harbour Cleaning Co", "payable", "415.00", False),
    ("SEED-OPEN-3", "Maple Street Cafe", "receivable", "1180.25", False),
    ("SEED-OPEN-4", "Bluebird Design Studio", "receivable", "2730.00", False),
]
RECURRING_NAME = "Seed Property Management"
RECURRING_TOTAL = Decimal("1850.00")


class SeedError(Exception):
    """A reason to stop, safe to print."""


@dataclasses.dataclass
class SeedResult:
    created: int = 0
    skipped: int = 0  # already there
    files: int = 0


@dataclasses.dataclass
class RemoveResult:
    removed: int = 0
    kept: int = 0  # with a confirmed match or a file


# --- choosing the invoices ----------------------------------------------------


def _counterparty_name(txn: Transaction) -> str:
    """The merchant name, else the description without numbers and symbols."""
    if txn.merchant_name and txn.merchant_name.strip():
        return txn.merchant_name.strip()[:200]
    words = [w for w in re.split(r"[^A-Za-z&']+", txn.description) if len(w) > 1]
    return " ".join(w.capitalize() for w in words[:4]) or "Bank transaction"


def _dates(txn: Transaction) -> tuple[dt.date, dt.date]:
    """Issue 3 to 20 days before the transaction, due 15 to 30 days after
    issue: varied, and the same on every run (from the transaction id)."""
    seed = txn.id.int
    issue = txn.date - dt.timedelta(days=3 + seed % 18)
    return issue, issue + dt.timedelta(days=15 + (seed // 18) % 16)


def _from_transaction(
    txn: Transaction, number: str, dates: tuple[dt.date, dt.date] | None = None
) -> InvoiceCreate:
    issue, due = dates or _dates(txn)
    return InvoiceCreate(
        counterparty_name=_counterparty_name(txn),
        direction="payable" if txn.amount > 0 else "receivable",
        invoice_number=number,
        issue_date=issue,
        due_date=due,
        currency=txn.currency,
        total=abs(txn.amount),
        notes=NOTES,
    )


def _open_transactions(db: Session, business_id: uuid.UUID) -> list[Transaction]:
    """Live, posted, unmarked, non-zero transactions with a currency, newest
    first: the ones an invoice can be matched to."""
    return list(
        db.scalars(
            select(Transaction)
            .where(
                Transaction.business_id == business_id,
                Transaction.removed_at.is_(None),
                Transaction.pending.is_(False),
                Transaction.no_invoice_marked_at.is_(None),
                Transaction.currency.is_not(None),
                Transaction.amount != 0,
            )
            .order_by(Transaction.date.desc(), Transaction.id.desc())
        )
    )


def _recurring(
    transactions: list[Transaction],
) -> tuple[list[InvoiceCreate], set[uuid.UUID]]:
    """Two bills of the same amount from one counterparty, and the ids of the
    transactions they copy. When two money-out transactions share an amount
    and currency, each bill is due on the day of its own payment, so the
    suggestions must tell them apart by closeness to the due date; otherwise
    they are two unpaid monthly bills."""
    groups: dict[tuple[Decimal, str], list[Transaction]] = defaultdict(list)
    for txn in transactions:
        if txn.amount > 0:
            groups[(txn.amount, txn.currency)].append(txn)
    pair = next((txns[:2] for txns in groups.values() if len(txns) >= 2), None)
    if pair:
        pair = sorted(pair, key=lambda t: (t.date, t.id))
        bills = [
            _from_transaction(
                txn, f"{PREFIX}RECUR-{i}", (txn.date - dt.timedelta(days=10), txn.date)
            )
            for i, txn in enumerate(pair, start=1)
        ]
        # One counterparty for both, as for a real recurring bill.
        bills[1] = bills[1].model_copy(
            update={"counterparty_name": bills[0].counterparty_name}
        )
        return bills, {txn.id for txn in pair}
    today = dt.date.today()
    bills = [
        InvoiceCreate(
            counterparty_name=RECURRING_NAME,
            direction="payable",
            invoice_number=f"{PREFIX}RECUR-{i}",
            issue_date=issue,
            due_date=issue + dt.timedelta(days=15),
            currency="CAD",
            total=RECURRING_TOTAL,
            notes=NOTES,
        )
        for i, issue in enumerate(
            (today - dt.timedelta(days=40), today - dt.timedelta(days=10)), start=1
        )
    ]
    return bills, set()


def _unpaid(currency: str) -> list[InvoiceCreate]:
    today = dt.date.today()
    invoices = []
    for number, name, direction, total, overdue in UNPAID:
        issue = today - dt.timedelta(days=60 if overdue else 5)
        invoices.append(
            InvoiceCreate(
                counterparty_name=name,
                direction=direction,
                invoice_number=number,
                issue_date=issue,
                due_date=issue + dt.timedelta(days=30),
                currency=currency,
                total=Decimal(total),
                notes=NOTES,
            )
        )
    return invoices


def plan(db: Session, business_id: uuid.UUID) -> list[InvoiceCreate]:
    """Every invoice the seed wants for the business, in a stable order."""
    transactions = _open_transactions(db, business_id)
    planned, used = _recurring(transactions)
    rest = [t for t in transactions if t.id not in used]
    money_out = [t for t in rest if t.amount > 0][:MAX_PAYABLE]
    money_in = [t for t in rest if t.amount < 0][:MAX_RECEIVABLE]
    for txn in money_out + money_in:
        planned.append(_from_transaction(txn, f"{PREFIX}{txn.id.hex[:8].upper()}"))
    currencies = [t.currency for t in transactions]
    currency = max(sorted(set(currencies)), key=currencies.count, default="CAD")
    return planned + _unpaid(currency)


# --- the database -------------------------------------------------------------


def _business(db: Session, business_id: uuid.UUID) -> Business:
    business = db.get(Business, business_id)
    if business is None:
        raise SeedError("No business has this id")
    return business


def _exists(db: Session, business_id: uuid.UUID, data: InvoiceCreate) -> bool:
    """The duplicate rule: same counterparty (by normalised name), direction
    and number."""
    return bool(
        db.scalar(
            select(
                exists().where(
                    Invoice.business_id == business_id,
                    Invoice.counterparty_id == Counterparty.id,
                    Counterparty.business_id == business_id,
                    Counterparty.normalized_name
                    == normalize_name(data.counterparty_name),
                    Invoice.direction == data.direction,
                    Invoice.invoice_number == data.invoice_number,
                )
            )
        )
    )


def seed_invoices(db: Session, business_id: uuid.UUID, out_dir: Path) -> SeedResult:
    """Create the planned invoices that don't exist yet and write a workbook
    for each. Flushes; the caller commits."""
    business = _business(db, business_id)
    result = SeedResult()
    created = []
    for data in plan(db, business_id):
        if _exists(db, business_id, data):
            result.skipped += 1
            continue
        invoice = new_invoice(db, business_id, None, data)
        db.add(invoice)
        db.flush()
        created.append(data)
        result.created += 1
    if created:
        out_dir.mkdir(parents=True, exist_ok=True)
        template = template_bytes()
        for data in created:
            path = out_dir / f"{data.invoice_number}.xlsx"
            path.write_bytes(workbook(template, data, business.name))
            result.files += 1
    return result


def remove_seed_invoices(db: Session, business_id: uuid.UUID) -> RemoveResult:
    """Delete the business's SEED- invoices, keeping (and counting) those with
    a confirmed match or a file. Rejected decisions go with their invoice.
    Flushes; the caller commits."""
    _business(db, business_id)
    has_confirmed = exists().where(
        ReconciliationMatch.invoice_id == Invoice.id,
        ReconciliationMatch.status == MatchStatus.CONFIRMED,
    )
    has_file = exists().where(InvoiceFile.invoice_id == Invoice.id)
    rows = db.execute(
        select(Invoice, has_confirmed | has_file).where(
            Invoice.business_id == business_id,
            Invoice.invoice_number.startswith(PREFIX, autoescape=True),
        )
    ).all()
    result = RemoveResult()
    for invoice, keep in rows:
        if keep:
            result.kept += 1
        else:
            db.delete(invoice)
            result.removed += 1
    db.flush()
    return result


# --- the workbooks ------------------------------------------------------------


def template_bytes() -> bytes:
    """The package's copy of Invoice Template v1 (a test keeps it identical
    to tests/fixtures/invoice_template_v1.xlsx)."""
    return resources.files(__package__).joinpath(TEMPLATE).read_bytes()


def _cells(wb, name: str) -> list:
    cells = []
    for sheet, ref in wb.defined_names[name].destinations:
        found = wb[sheet][ref]
        if isinstance(found, tuple):
            for row in found:
                cells.extend(row if isinstance(row, tuple) else (row,))
        else:
            cells.append(found)
    return cells


def _no_tax(wb) -> str:
    """The template's own "No tax" entry, read from its Tax_List."""
    for cell in _cells(wb, "Tax_List"):
        if isinstance(cell.value, str) and cell.value.strip().lower() == "no tax":
            return cell.value
    raise SeedError("The invoice template has no 'No tax' entry")


def workbook(template: bytes, data: InvoiceCreate, business_name: str) -> bytes:
    """The template filled in for `data`, with one line item worth the total.
    Every example value in the template's input cells is cleared first; the
    formulas stay, and the parser recomputes them (openpyxl keeps no cached
    values)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # dropped workbook extensions
        wb = openpyxl.load_workbook(io.BytesIO(template))
    for name in wb.defined_names:
        if name == "Template_Version" or name.endswith("_List"):
            continue
        for cell in _cells(wb, name):
            if not (isinstance(cell.value, str) and cell.value.startswith("=")):
                cell.value = None

    payable = data.direction == "payable"
    values = {
        "Direction": "Payable" if payable else "Receivable",
        "Invoice_Number": data.invoice_number,
        "Issue_Date": data.issue_date,
        "Due_Date": data.due_date,
        "Currency": data.currency,
        "Seller_Name": data.counterparty_name if payable else business_name,
        "Buyer_Name": business_name if payable else data.counterparty_name,
        "Notes": data.notes,
    }
    for name, value in values.items():
        _cells(wb, name)[0].value = value
    line = {
        "Line_Description": "Goods and services",
        "Line_Quantity": 1,
        "Line_UnitPrice": data.total,
        "Line_Tax": _no_tax(wb),
        "Line_TaxRate": 0,
    }
    for name, value in line.items():
        _cells(wb, name)[0].value = value

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# --- the command --------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="seed-invoices",
        description=(
            "Create demo invoices (numbers starting with SEED-) from a "
            "business's Sandbox transactions. DEVELOPMENT ONLY: it writes to "
            "the database in backend/.env.development, which is the shared dev "
            "database, and refuses to run when ENVIRONMENT isn't development."
        ),
    )
    parser.add_argument("business_id", type=uuid.UUID, help="the business's id")
    parser.add_argument(
        "--remove",
        action="store_true",
        help="delete the business's SEED- invoices instead (keeps those with a "
        "confirmed match or a file: unmatch first)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help=f"where to write the workbooks (default: {DEFAULT_OUT})",
    )
    return parser


def main(argv: list[str] | None = None, session: Session | None = None) -> int:
    """Exit code 0 on success, 1 when it refuses. `session` is for tests."""
    args = _parser().parse_args(argv)
    if settings.ENVIRONMENT != "development":
        print("seed-invoices runs only when ENVIRONMENT is development.")
        return 1

    if session is None:
        from autoledge.db.session import SessionLocal

        db = SessionLocal()
    else:
        db = session
    try:
        if args.remove:
            removed = remove_seed_invoices(db, args.business_id)
            db.commit()
            print(
                f"Removed {removed.removed} seed invoices; kept {removed.kept} "
                "with a confirmed match or a file."
            )
        else:
            seeded = seed_invoices(db, args.business_id, args.out)
            db.commit()
            print(
                f"Created {seeded.created} invoices, skipped {seeded.skipped} "
                f"that already exist; wrote {seeded.files} files to {args.out}."
            )
    except SeedError as exc:
        db.rollback()
        print(exc)
        return 1
    finally:
        if session is None:
            db.close()
    return 0


def cli() -> None:
    sys.exit(main())
