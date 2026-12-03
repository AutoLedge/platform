"""Counterparties (vendors and customers): name normalisation and get-or-create.

normalized_name is what duplicate detection compares, so "Acme Supplies Ltd.",
"ACME  SUPPLIES, LTD" and "Acme Supplies" are one counterparty. The name is
kept as first typed: a later spelling never renames it.
"""

import re
import unicodedata
import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autoledge.models import Counterparty

# Removed from the end of a name, repeatedly ("Acme Holdings Co Ltd" -> "acme
# holdings"), but never the last word left ("Company Ltd" -> "company").
LEGAL_FORMS = frozenset(
    "inc incorporated ltd limited llc llp lp plc corp corporation co company "
    "gmbh ulc ltee sa srl".split()
)

# Anything but a letter, digit or space (\w also matches "_", so it's listed).
_NOT_WORD = re.compile(r"[^\w\s]|_")


def normalize_name(name: str) -> str:
    """The comparison form of a counterparty name: accents dropped, case-folded,
    "&" as "and", punctuation as spaces, trailing legal forms removed."""
    decomposed = unicodedata.normalize("NFKD", name)
    text = "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()
    words = _NOT_WORD.sub(" ", text.replace("&", " and ")).split()
    while len(words) > 1 and words[-1] in LEGAL_FORMS:
        words.pop()
    return " ".join(words)


def get_or_create(db: Session, business_id: uuid.UUID, name: str) -> Counterparty:
    """The business's counterparty for `name`, created (as typed, trimmed) if
    new. Race-safe: two requests creating the same name get the same row."""
    name = name.strip()
    normalized = normalize_name(name)
    db.execute(
        insert(Counterparty)
        .values(business_id=business_id, name=name, normalized_name=normalized)
        .on_conflict_do_nothing(index_elements=["business_id", "normalized_name"])
    )
    return db.scalars(
        select(Counterparty).where(
            Counterparty.business_id == business_id,
            Counterparty.normalized_name == normalized,
        )
    ).one()
