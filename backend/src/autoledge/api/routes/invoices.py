"""Invoices of one business. Any member.

POST   /businesses/{business_id}/invoices/parse   read an Invoice Template v1
                                                  workbook; saves nothing
POST   /businesses/{business_id}/invoices         create
GET    /businesses/{business_id}/invoices         filtered list, newest first
GET    /businesses/{business_id}/invoices/counts  how many the list would show
                                                  under each status tab
GET    /businesses/{business_id}/invoices/{id}    read
PATCH  /businesses/{business_id}/invoices/{id}    partial update
DELETE /businesses/{business_id}/invoices/{id}    delete (and its file)
POST   /businesses/{business_id}/invoices/{id}/file   upload or replace the .xlsx
GET    /businesses/{business_id}/invoices/{id}/file   a 60-second download link
DELETE /businesses/{business_id}/invoices/{id}/file   delete the file

Static paths such as /invoices/parse and /invoices/counts are registered
before /invoices/{invoice_id}, so an id route can never shadow them. The list
and the counts apply their filters through apply_invoice_filters, so they
can't disagree.

amount_matched is the sum of the invoice's confirmed matches (the
reconciliation service keeps it so), so amount_matched > 0 here means "has a
confirmed match". Such an invoice can't be deleted, its total can't go below
the matched amount, and its direction and currency are locked. Rejected
matches lock nothing, and are deleted with the invoice.

A file lives in Storage at {business_id}/{invoice_id}/{file_id}: ids only,
never the person's file name. The object is uploaded before its row is
written (and deleted again if the row fails); on delete the row goes first
and the object after, so a failure leaves at most an unreferenced object.
"""

import datetime as dt
import hashlib
import logging
import re
import uuid
from typing import Annotated

from fastapi import File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import Select, func, not_, or_, select, tuple_
from sqlalchemy.exc import IntegrityError

from autoledge.api.deps import CurrentBusiness, CurrentUser, DbSession, Storage
from autoledge.api.pagination import decode_cursor, encode_cursor, like_pattern
from autoledge.api.routers import business_router
from autoledge.models import (
    Counterparty,
    Invoice,
    InvoiceDirection,
    InvoiceFile,
    MatchStatus,
    ReconciliationMatch,
    ReconciliationStatus,
    User,
)
from autoledge.schemas.invoice import (
    InvoiceCreate,
    InvoiceDetail,
    InvoiceFileDownload,
    InvoiceFileInfo,
    InvoicePage,
    InvoiceParseFields,
    InvoiceParseResponse,
    InvoiceResponse,
    InvoiceTabCounts,
    InvoiceUpdate,
    ParseWarningResponse,
)
from autoledge.services import counterparties
from autoledge.services.invoice_parser import (
    TEMPLATE_VERSION,
    InvoiceTemplateError,
    parse_invoice,
    validate_xlsx,
)
from autoledge.services.invoices import new_invoice
from autoledge.services.reconciliation_queries import overdue as is_overdue
from autoledge.services.storage import XLSX_CONTENT_TYPE, StorageServiceError

logger = logging.getLogger(__name__)

router = business_router(tags=["invoices"])

DUPLICATE_CONSTRAINT = "invoices_business_counterparty_direction_number_key"
# The frontend matches this text and the code: change neither lightly.
DUPLICATE_MESSAGE = (
    "An invoice with this number already exists for this counterparty and direction"
)
DUPLICATE_CODE = "duplicate_invoice_number"
# The columns of DUPLICATE_CONSTRAINT.
DUPLICATE_KEY = ("business_id", "counterparty_id", "direction", "invoice_number")

MAX_FILE_BYTES = 5 * 1024 * 1024  # 5 MB, the invoice-files bucket's limit too
DOWNLOAD_SECONDS = 60

# Shared by the list and the counts, so their parameters can't drift.
DateFrom = Annotated[dt.date | None, Query(alias="from")]
DateTo = Annotated[dt.date | None, Query(alias="to")]
SearchText = Annotated[str | None, Query(min_length=1, max_length=100)]


def read_upload(file: UploadFile) -> bytes:
    """The uploaded bytes, reading at most 5 MB + 1 byte. 413 when larger."""
    data = file.file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE, detail="File is larger than 5 MB"
        )
    return data


@router.post("/invoices/parse")
def parse_invoice_file(
    file: Annotated[UploadFile, File(description="An Invoice Template v1 .xlsx")],
) -> InvoiceParseResponse:
    """The invoice fields in the file, and warnings for anything to fix.

    Writes nothing: the person reviews the fields, then saves the invoice and
    uploads the file again with it.
    """
    data = read_upload(file)
    try:
        parsed = parse_invoice(data)
    except InvoiceTemplateError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from None
    return InvoiceParseResponse(
        template_version=TEMPLATE_VERSION,
        fields=InvoiceParseFields(
            direction=parsed.direction,
            invoice_number=parsed.invoice_number,
            issue_date=parsed.issue_date,
            due_date=parsed.due_date,
            currency=parsed.currency,
            total=parsed.total,
            counterparty_name=parsed.counterparty_name,
            notes=parsed.notes,
        ),
        warnings=[
            ParseWarningResponse(
                code=w.code, message=w.message, field=w.field, row=w.row
            )
            for w in parsed.warnings
        ],
    )


# --- invoices ----------------------------------------------------------------


def _invoices(business_id: uuid.UUID) -> Select:
    """One row per invoice of the business: the invoice, its counterparty's
    name, the overdue flag and its file (or None). No per-row queries."""
    return (
        select(Invoice, Counterparty.name, is_overdue(), InvoiceFile)
        .join(Counterparty, Counterparty.id == Invoice.counterparty_id)
        .outerjoin(InvoiceFile, InvoiceFile.invoice_id == Invoice.id)
        .where(Invoice.business_id == business_id)
    )


def _response(row) -> InvoiceResponse:
    invoice, counterparty_name, overdue, file = row
    # The columns the response shares with the model, plus the derived fields.
    columns = {
        name: getattr(invoice, name)
        for name in InvoiceResponse.model_fields
        if hasattr(Invoice, name)
    }
    return InvoiceResponse(
        **columns,
        counterparty_name=counterparty_name,
        remaining=invoice.total - invoice.amount_matched - invoice.amount_written_off,
        overdue=overdue,
        has_file=file is not None,
    )


def file_info(file: InvoiceFile) -> InvoiceFileInfo:
    return InvoiceFileInfo(
        id=file.id,
        filename=file.original_filename,
        content_type=file.content_type,
        size_bytes=file.size_bytes,
        uploaded_at=file.created_at,
    )


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, detail="Invoice not found")


def _detail(
    db: DbSession, business_id: uuid.UUID, invoice_id: uuid.UUID
) -> InvoiceDetail:
    """The invoice with its file, its creator's name and its confirmed match
    count, in one query. Only the detail has these: the list never does."""
    confirmed_matches = (
        select(func.count(ReconciliationMatch.id))
        .where(
            ReconciliationMatch.invoice_id == Invoice.id,
            ReconciliationMatch.status == MatchStatus.CONFIRMED,
        )
        .scalar_subquery()
    )
    row = db.execute(
        _invoices(business_id)
        .add_columns(User.full_name, confirmed_matches)
        .outerjoin(User, User.id == Invoice.created_by)
        .where(Invoice.id == invoice_id)
    ).first()
    if row is None:
        raise _not_found()
    file, creator_name, match_count = row[3], row[4], row[5]
    return InvoiceDetail(
        **_response(row[:4]).model_dump(),
        file=file_info(file) if file else None,
        created_by_name=creator_name if creator_name and creator_name.strip() else None,
        matched_transaction_count=match_count,
    )


def get_invoice_for_update(
    db: DbSession, business_id: uuid.UUID, invoice_id: uuid.UUID
) -> Invoice:
    """The business's invoice, locked until the transaction ends. 404 when it
    doesn't exist or belongs to another business."""
    invoice = db.scalars(
        select(Invoice)
        .where(Invoice.id == invoice_id, Invoice.business_id == business_id)
        .with_for_update()
    ).one_or_none()
    if invoice is None:
        raise _not_found()
    return invoice


def _existing_duplicate(
    db: DbSession,
    business_id: uuid.UUID,
    counterparty_id: uuid.UUID,
    direction: InvoiceDirection,
    invoice_number: str,
    exclude_id: uuid.UUID | None,
) -> uuid.UUID | None:
    """The id of the other invoice with this counterparty, direction and
    number, or None when it is gone (deleted since the flush failed)."""
    query = select(Invoice.id).where(
        Invoice.business_id == business_id,
        Invoice.counterparty_id == counterparty_id,
        Invoice.direction == direction,
        Invoice.invoice_number == invoice_number,
    )
    if exclude_id is not None:
        query = query.where(Invoice.id != exclude_id)
    with db.no_autoflush:
        return db.scalars(query.limit(1)).first()


def _save(db: DbSession, invoice: Invoice, changes: dict | None = None) -> None:
    """Apply `changes` and flush the invoice in a savepoint; the duplicate rule
    becomes 409, with the existing invoice's id. Create (a new invoice) and
    update (its changes) both come through here.

    The changes are set inside the savepoint on purpose: begin_nested() first
    flushes whatever is pending, so a change made before it would be written
    outside the savepoint, and its failure would leave the session unusable.
    After the savepoint rolls back the session is clean and can still read."""
    changes = changes or {}
    key = (
        *(changes.get(name, getattr(invoice, name)) for name in DUPLICATE_KEY),
        invoice.id,  # None for a new invoice
    )
    try:
        with db.begin_nested():
            for name, value in changes.items():
                setattr(invoice, name, value)
            db.add(invoice)
            db.flush()
    except IntegrityError as exc:
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint != DUPLICATE_CONSTRAINT:
            raise
        # The savepoint is rolled back; the transaction is still usable.
        existing_id = _existing_duplicate(db, *key)
        detail = (
            {
                "code": DUPLICATE_CODE,
                "message": DUPLICATE_MESSAGE,
                "invoice_id": str(existing_id),
            }
            if existing_id
            else DUPLICATE_MESSAGE
        )
        raise HTTPException(status.HTTP_409_CONFLICT, detail=detail) from None


def delete_object(
    storage: Storage, invoice_id: uuid.UUID, file_id: uuid.UUID, path: str
) -> None:
    """Best effort, after the row is committed: a leftover object is logged by
    id only and never fails the request."""
    try:
        storage.delete(path)
    except StorageServiceError:
        logger.warning(
            "Leftover invoice file object: invoice %s, file %s", invoice_id, file_id
        )


@router.post("/invoices", status_code=status.HTTP_201_CREATED)
def create_invoice(
    body: InvoiceCreate, ctx: CurrentBusiness, user: CurrentUser, db: DbSession
) -> InvoiceDetail:
    """Record an invoice. The counterparty is found by name (ignoring case,
    accents, punctuation and legal forms) or created."""
    invoice = new_invoice(db, ctx.business.id, user.id, body)
    _save(db, invoice)
    db.commit()
    return _detail(db, ctx.business.id, invoice.id)


def apply_invoice_filters(
    query: Select,
    *,
    status_filter: ReconciliationStatus | None = None,
    direction: InvoiceDirection | None = None,
    counterparty_id: uuid.UUID | None = None,
    q: str | None = None,
    date_from: dt.date | None = None,
    date_to: dt.date | None = None,
    overdue: bool | None = None,
) -> Select:
    """The list's filters on a query of Invoice joined to Counterparty: what
    the list and the counts share. 422 when `from` is after `to`."""
    if date_from and date_to and date_from > date_to:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="'from' must be on or before 'to'",
        )

    if status_filter:
        query = query.where(Invoice.reconciliation_status == status_filter)
    if direction:
        query = query.where(Invoice.direction == direction)
    if counterparty_id:
        query = query.where(Invoice.counterparty_id == counterparty_id)
    if q:
        pattern = like_pattern(q)
        query = query.where(
            or_(
                Invoice.invoice_number.ilike(pattern, escape="\\"),
                Counterparty.name.ilike(pattern, escape="\\"),
            )
        )
    if date_from:
        query = query.where(Invoice.issue_date >= date_from)
    if date_to:
        query = query.where(Invoice.issue_date <= date_to)
    if overdue is not None:
        query = query.where(is_overdue() if overdue else not_(is_overdue()))
    return query


@router.get("/invoices")
def list_invoices(
    ctx: CurrentBusiness,
    db: DbSession,
    status_filter: Annotated[ReconciliationStatus | None, Query(alias="status")] = None,
    direction: InvoiceDirection | None = None,
    counterparty_id: uuid.UUID | None = None,
    q: SearchText = None,
    date_from: DateFrom = None,
    date_to: DateTo = None,
    overdue: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: str | None = None,
) -> InvoicePage:
    """The business's invoices, newest issue date first (then id).

    `q` is a case-insensitive substring of the invoice number or the
    counterparty name; `from` / `to` are inclusive issue dates. Pass
    `next_cursor` back as `cursor` for the next page.
    """
    query = apply_invoice_filters(
        _invoices(ctx.business.id),
        status_filter=status_filter,
        direction=direction,
        counterparty_id=counterparty_id,
        q=q,
        date_from=date_from,
        date_to=date_to,
        overdue=overdue,
    )
    if cursor:
        cursor_date, cursor_id = decode_cursor(cursor)
        query = query.where(
            tuple_(Invoice.issue_date, Invoice.id) < (cursor_date, cursor_id)
        )

    rows = db.execute(
        query.order_by(Invoice.issue_date.desc(), Invoice.id.desc()).limit(limit + 1)
    ).all()
    more = len(rows) > limit
    rows = rows[:limit]
    last = rows[-1][0] if more else None
    return InvoicePage(
        items=[_response(row) for row in rows],
        next_cursor=encode_cursor(last.issue_date, last.id) if last else None,
    )


@router.get("/invoices/counts")
def count_invoices(
    ctx: CurrentBusiness,
    db: DbSession,
    direction: InvoiceDirection | None = None,
    counterparty_id: uuid.UUID | None = None,
    q: SearchText = None,
    date_from: DateFrom = None,
    date_to: DateTo = None,
    overdue: bool | None = None,
) -> InvoiceTabCounts:
    """How many invoices the list would show under each status tab with the
    same filters, in one query. Takes the list's filters except `status`,
    `limit` and `cursor`. `total` is every tab together. The reconciliation
    summary stays whole-business."""
    status_ = Invoice.reconciliation_status
    query = (
        select(
            func.count(),
            func.count().filter(status_ == ReconciliationStatus.UNMATCHED),
            func.count().filter(status_ == ReconciliationStatus.PARTIAL),
            func.count().filter(status_ == ReconciliationStatus.MATCHED),
        )
        .select_from(Invoice)
        .join(Counterparty, Counterparty.id == Invoice.counterparty_id)
        .where(Invoice.business_id == ctx.business.id)
    )
    total, unmatched, partial, matched = db.execute(
        apply_invoice_filters(
            query,
            direction=direction,
            counterparty_id=counterparty_id,
            q=q,
            date_from=date_from,
            date_to=date_to,
            overdue=overdue,
        )
    ).one()
    return InvoiceTabCounts(
        total=total, unmatched=unmatched, partial=partial, matched=matched
    )


@router.get("/invoices/{invoice_id}")
def get_invoice(
    invoice_id: uuid.UUID, ctx: CurrentBusiness, db: DbSession
) -> InvoiceDetail:
    return _detail(db, ctx.business.id, invoice_id)


@router.patch("/invoices/{invoice_id}")
def update_invoice(
    invoice_id: uuid.UUID, body: InvoiceUpdate, ctx: CurrentBusiness, db: DbSession
) -> InvoiceDetail:
    """Change the fields sent. due_date and notes can be cleared with null.
    With a confirmed match, total can't go below amount_matched and direction
    and currency can't change."""
    invoice = get_invoice_for_update(db, ctx.business.id, invoice_id)
    changes = {name: getattr(body, name) for name in body.model_fields_set}

    issue_date = changes.get("issue_date", invoice.issue_date)
    due_date = changes.get("due_date", invoice.due_date)
    if due_date is not None and due_date < issue_date:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Due date can't be before the issue date",
        )
    settled = invoice.amount_matched + invoice.amount_written_off
    if "total" in changes and changes["total"] < settled:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="Total can't be below the amount already matched",
        )
    locked_change = any(
        name in changes and changes[name] != getattr(invoice, name)
        for name in ("direction", "currency")
    )
    if locked_change and invoice.amount_matched > 0:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="Direction and currency can't change once the invoice is matched",
        )

    if "counterparty_name" in changes:
        counterparty = counterparties.get_or_create(
            db, ctx.business.id, changes.pop("counterparty_name")
        )
        changes["counterparty_id"] = counterparty.id
    _save(db, invoice, changes)
    db.commit()
    return _detail(db, ctx.business.id, invoice_id)


@router.delete("/invoices/{invoice_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_invoice(
    invoice_id: uuid.UUID, ctx: CurrentBusiness, db: DbSession, storage: Storage
) -> Response:
    """Delete the invoice, its file and its rejected matches. Refused while
    it has a confirmed match. The counterparty stays."""
    invoice = get_invoice_for_update(db, ctx.business.id, invoice_id)
    if invoice.amount_matched > 0:
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail="Unmatch this invoice before deleting it"
        )
    # Read before the commit, which expires the (then deleted) row.
    file = db.execute(
        select(InvoiceFile.id, InvoiceFile.storage_path).where(
            InvoiceFile.invoice_id == invoice.id
        )
    ).one_or_none()
    db.delete(invoice)  # the file row goes with it (ON DELETE CASCADE)
    db.commit()
    if file is not None:
        delete_object(storage, invoice_id, file.id, file.storage_path)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- the invoice's file ------------------------------------------------------

_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def display_name(filename: str | None) -> str:
    """The client's file name reduced to something safe to show and to offer
    as the download name. Never used in a path or a log line."""
    name = re.split(r"[\\/]", filename or "")[-1]
    name = _CONTROL.sub("", name).strip()[:255]
    return name or "invoice.xlsx"


def _storage_unavailable() -> HTTPException:
    return HTTPException(
        status.HTTP_502_BAD_GATEWAY, detail="File storage is unavailable"
    )


def _file_of(
    db: DbSession, business_id: uuid.UUID, invoice_id: uuid.UUID
) -> InvoiceFile | None:
    return db.scalars(
        select(InvoiceFile).where(
            InvoiceFile.business_id == business_id,
            InvoiceFile.invoice_id == invoice_id,
        )
    ).one_or_none()


def _no_file() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, detail="This invoice has no file")


@router.post("/invoices/{invoice_id}/file", status_code=status.HTTP_201_CREATED)
def upload_invoice_file(
    invoice_id: uuid.UUID,
    file: Annotated[UploadFile, File(description="Any .xlsx workbook, 5 MB at most")],
    ctx: CurrentBusiness,
    user: CurrentUser,
    db: DbSession,
    storage: Storage,
) -> InvoiceFileInfo:
    """Attach the workbook to the invoice, replacing any earlier file. The
    type is checked by content; the name sent is kept for display only."""
    data = read_upload(file)
    try:
        validate_xlsx(data)
    except InvoiceTemplateError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from None

    invoice = get_invoice_for_update(db, ctx.business.id, invoice_id)
    file_id = uuid.uuid4()
    path = f"{ctx.business.id}/{invoice.id}/{file_id}"
    try:
        storage.upload(path, data, XLSX_CONTENT_TYPE)
    except StorageServiceError:
        raise _storage_unavailable() from None

    try:
        old = _file_of(db, ctx.business.id, invoice.id)
        old_object = (old.id, old.storage_path) if old else None
        if old is not None:
            db.delete(old)
            db.flush()  # one file per invoice: the old row goes first
        db.add(
            InvoiceFile(
                id=file_id,
                business_id=ctx.business.id,
                invoice_id=invoice.id,
                storage_path=path,
                original_filename=display_name(file.filename),
                content_type=XLSX_CONTENT_TYPE,
                size_bytes=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                uploaded_by=user.id,
            )
        )
        db.commit()
    except Exception:
        delete_object(storage, invoice_id, file_id, path)
        raise

    if old_object is not None:
        delete_object(storage, invoice_id, *old_object)
    return file_info(db.get_one(InvoiceFile, file_id))


@router.get("/invoices/{invoice_id}/file")
def download_invoice_file(
    invoice_id: uuid.UUID, ctx: CurrentBusiness, db: DbSession, storage: Storage
) -> InvoiceFileDownload:
    """A link that serves the file for 60 seconds, made on each request."""
    file = _file_of(db, ctx.business.id, invoice_id)
    if file is None:
        invoice = db.scalar(
            select(Invoice.id).where(
                Invoice.id == invoice_id, Invoice.business_id == ctx.business.id
            )
        )
        raise _no_file() if invoice else _not_found()
    try:
        url = storage.signed_url(
            file.storage_path,
            expires_in=DOWNLOAD_SECONDS,
            download_name=file.original_filename,
        )
    except StorageServiceError:
        raise _storage_unavailable() from None
    return InvoiceFileDownload(
        url=url, filename=file.original_filename, expires_in=DOWNLOAD_SECONDS
    )


@router.delete("/invoices/{invoice_id}/file", status_code=status.HTTP_204_NO_CONTENT)
def delete_invoice_file(
    invoice_id: uuid.UUID, ctx: CurrentBusiness, db: DbSession, storage: Storage
) -> Response:
    """Remove the file; the invoice stays."""
    invoice = get_invoice_for_update(db, ctx.business.id, invoice_id)
    file = _file_of(db, ctx.business.id, invoice.id)
    if file is None:
        raise _no_file()
    file_id, path = file.id, file.storage_path  # the commit expires the row
    db.delete(file)
    db.commit()
    delete_object(storage, invoice_id, file_id, path)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
