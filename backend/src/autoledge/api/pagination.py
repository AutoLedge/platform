"""Keyset pagination and search helpers shared by the list endpoints
(transactions, invoices)."""

import base64
import binascii
import datetime as dt
import uuid

from fastapi import HTTPException, status


def encode_cursor(date: dt.date, row_id: uuid.UUID) -> str:
    """Opaque keyset cursor: the (date, id) of the last row returned."""
    return base64.urlsafe_b64encode(f"{date.isoformat()}|{row_id}".encode()).decode()


def decode_cursor(cursor: str) -> tuple[dt.date, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode()).decode()
        date_text, id_text = raw.split("|")
        return dt.date.fromisoformat(date_text), uuid.UUID(id_text)
    except (binascii.Error, UnicodeError, ValueError) as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, detail="Invalid cursor"
        ) from exc


def like_pattern(text: str) -> str:
    r"""A substring pattern in which the user's \, % and _ are literal
    (escaped with \, which the query passes as ilike's escape character)."""
    escaped = text.replace("\\", r"\\").replace("%", r"\%").replace("_", r"\_")
    return f"%{escaped}%"
