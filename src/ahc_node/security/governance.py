"""Server-side governance classification. The client (human or AI) can only ever make a
classification STRICTER than the server's own verdict; it can never relax it.

Classes (ascending strictness):
  AUTONOMOUS_ALLOWED  an AI actor with the right grant may approve it
  HUMAN_REQUIRED      only a human may approve / reject / revoke
  CONSTITUTIONAL      only a human; AI actors cannot even modify matching memories

The category->class mapping is a policy table, fail-closed: only an explicit allow-list of benign
categories is AUTONOMOUS_ALLOWED; unknown categories need a human. A keyword scan of title and
rationale additionally lifts AUTONOMOUS_ALLOWED to HUMAN_REQUIRED. This is a heuristic, not a
semantic guarantee (see docs/KNOWN_LIMITATIONS.md).
"""
from __future__ import annotations

import re
import unicodedata

AUTONOMOUS_ALLOWED = "AUTONOMOUS_ALLOWED"
HUMAN_REQUIRED = "HUMAN_REQUIRED"
CONSTITUTIONAL = "CONSTITUTIONAL"
CLASSES = (AUTONOMOUS_ALLOWED, HUMAN_REQUIRED, CONSTITUTIONAL)
CLASS_ORDER = {c: i for i, c in enumerate(CLASSES)}

_CONSTITUTIONAL = {
    "constitution", "constitutional", "alkotmany", "governance", "permissions", "permission",
    "safety", "identity", "values", "rights", "jogosultsag", "ertekek",
}
_HUMAN_REQUIRED = {
    "security", "privacy", "data", "finance", "financial", "legal", "health", "medical",
    "credentials", "secrets", "biztonsag", "adatvedelem", "penzugy", "jog", "egeszseg",
}
_AUTONOMOUS = {
    "note", "notes", "preference", "preferences", "routine", "routines", "organization",
    "organisation", "reminder", "reminders", "general", "jegyzet", "preferencia",
}
_SPLIT = re.compile(r"[.\-_/\s]+")


def fold(text: str) -> str:
    """casefold + strip diacritics, so 'Alkotmány' and 'alkotmany' are the same word."""
    nfkd = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _words(text: str) -> set[str]:
    return {w for w in _SPLIT.split(fold(text)) if w}


def server_min_class(category: str, text: str = "") -> str:
    if category == "technical-delegated":
        return HUMAN_REQUIRED if _words(text) & (_CONSTITUTIONAL | _HUMAN_REQUIRED) else AUTONOMOUS_ALLOWED
    segs = _words(category)
    if segs & _CONSTITUTIONAL:
        return CONSTITUTIONAL
    if segs & _HUMAN_REQUIRED or not segs or not segs <= _AUTONOMOUS:
        return HUMAN_REQUIRED
    if text and (_words(text) & (_CONSTITUTIONAL | _HUMAN_REQUIRED)):
        return HUMAN_REQUIRED
    return AUTONOMOUS_ALLOWED


def effective_class(category: str, requested: str | None = None, existing: str | None = None, text: str = "") -> str:
    """max(server verdict, what the client asked for, what is already stored): never lower."""
    candidates = [server_min_class(category, text)]
    for c in (requested, existing):
        if c is not None:
            candidates.append(c)
    return max(candidates, key=lambda c: CLASS_ORDER[c])

# Compatibility mapping: legacy storage classes remain intact; delegated is explicit policy category.
AUTONOMOUS = "AUTONOMOUS"
DELEGATED_DOCUMENTED = "DELEGATED_DOCUMENTED"
HUMAN_APPROVAL_REQUIRED = "HUMAN_APPROVAL_REQUIRED"
def level(cls, category=""):
    if cls != AUTONOMOUS_ALLOWED: return HUMAN_APPROVAL_REQUIRED
    return DELEGATED_DOCUMENTED if category == "technical-delegated" else AUTONOMOUS
