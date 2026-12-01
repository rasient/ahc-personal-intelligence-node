"""Input validation and normalisation. Authoritative: the API layer's schemas only mirror it."""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Iterable

from .errors import ValidationFailed

MAX_TITLE = 200
MAX_CONTENT = 100_000
MAX_NOTE = 2_000
MAX_CATEGORY = 64
MAX_TAGS = 20
MAX_TAG = 40
MAX_NAME = 100
MIN_SENSITIVITY, MAX_SENSITIVITY = 0, 3
DEFAULT_SENSITIVITY = 1  # new items are "personal" unless stated otherwise
MAX_SEARCH_TERMS = 16
MAX_LIMIT = 100

_CTRL_ANY = re.compile(r"[\x00-\x1f\x7f]")
_CTRL_NO_WS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SLUG = re.compile(r"^\w[\w.\-]{0,%d}$" % (MAX_CATEGORY - 1))


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise ValidationFailed(f"{field} must be a string")
    return value


def clean_title(value: Any, field: str = "title") -> str:
    s = unicodedata.normalize("NFC", _text(value, field)).strip()
    if not s:
        raise ValidationFailed(f"{field} must not be empty")
    if len(s) > MAX_TITLE:
        raise ValidationFailed(f"{field} is too long")
    if _CTRL_ANY.search(s):
        raise ValidationFailed(f"{field} contains control characters")
    return s


def clean_content(value: Any, field: str = "content", max_len: int = MAX_CONTENT, allow_empty: bool = True) -> str:
    s = unicodedata.normalize("NFC", _text(value, field))
    if not allow_empty and not s.strip():
        raise ValidationFailed(f"{field} must not be empty")
    if len(s) > max_len:
        raise ValidationFailed(f"{field} is too long")
    if _CTRL_NO_WS.search(s):
        raise ValidationFailed(f"{field} contains control characters")
    return s


def clean_category(value: Any) -> str:
    s = unicodedata.normalize("NFKC", _text(value, "category")).strip().casefold()
    if not _SLUG.match(s):
        raise ValidationFailed("category must be a short slug (letters, digits, _ . -)")
    return s


def clean_tags(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        raise ValidationFailed("tags must be a list of strings")
    out: set[str] = set()
    for t in value:
        s = unicodedata.normalize("NFKC", _text(t, "tag")).strip().casefold()
        if not s or len(s) > MAX_TAG or _CTRL_ANY.search(s):
            raise ValidationFailed("invalid tag")
        out.add(s)
    if len(out) > MAX_TAGS:
        raise ValidationFailed("too many tags")
    return sorted(out)


def clean_sensitivity(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not (MIN_SENSITIVITY <= value <= MAX_SENSITIVITY):
        raise ValidationFailed("sensitivity must be an integer 0..3")
    return value


def clean_limit(value: Any, default: int = 50) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationFailed("limit must be an integer")
    return max(1, min(value, MAX_LIMIT))


def clean_version(value: Any, field: str = "expected_version") -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValidationFailed(f"{field} must be a positive integer")
    return value


def fts_query(q: Any) -> str:
    """Turn free text into a safe FTS5 query: quoted terms (AND), prefix match on the last one.

    User input never reaches the FTS5 query parser unquoted, so FTS syntax injection is impossible.
    """
    s = unicodedata.normalize("NFKC", _text(q, "query"))
    terms = re.findall(r"\w+", s)[:MAX_SEARCH_TERMS]
    if not terms:
        raise ValidationFailed("query must contain at least one word")
    parts = ['"%s"' % t[:64] for t in terms]
    parts[-1] += "*"
    return " ".join(parts)
