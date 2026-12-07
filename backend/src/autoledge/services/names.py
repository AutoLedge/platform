"""Name folding shared by counterparty normalisation and invoice matching.
Pure: no database, no settings."""

import re
import unicodedata

# Anything but a letter, digit or space (\w also matches "_", so it's listed).
_NOT_WORD = re.compile(r"[^\w\s]|_")


def name_words(text: str) -> list[str]:
    """The words of `text` for comparison: accents dropped, case-folded, "&"
    as "and", punctuation as spaces. Legal forms are kept."""
    decomposed = unicodedata.normalize("NFKD", text)
    folded = "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()
    return _NOT_WORD.sub(" ", folded.replace("&", " and ")).split()
