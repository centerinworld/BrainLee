"""Single contract for structurally unverifiable financial fields.

Unverifiable rows are evidence-backed exclusions, never resolved exceptions.
Unknown or malformed categories fail closed at every boundary.
"""
from collections import Counter

UNVERIFIABLE_CATEGORIES = frozenset({
    "UNVERIFIABLE_DART_013",
    "UNVERIFIABLE_FOREIGN_UNIT",
    "UNVERIFIABLE_ACCOUNT_NOT_DISCLOSED",
})
LEGACY_UNVERIFIABLE_CATEGORIES = frozenset({
    "UNVERIFIABLE_FX_BASIS", "UNVERIFIABLE_SOURCE_INCONSISTENT",
})
KNOWN_UNVERIFIABLE_CATEGORIES = UNVERIFIABLE_CATEGORIES | LEGACY_UNVERIFIABLE_CATEGORIES

def validate_category(category):
    if not isinstance(category, str) or category not in KNOWN_UNVERIFIABLE_CATEGORIES:
        raise ValueError(f"UNKNOWN_UNVERIFIABLE_CATEGORY: {category!r}")
    return category

def classify_row(row):
    """Return unverifiable/resolved/invalid without allowing fall-through."""
    category = row.get("reason_code")
    if category in KNOWN_UNVERIFIABLE_CATEGORIES:
        if not isinstance(row.get("evidence"), dict) or not row.get("evidence"):
            raise ValueError("MALFORMED_UNVERIFIABLE_EVIDENCE")
        return "unverifiable"
    if category is None and row.get("resolved") is True:
        return "resolved_exception"
    raise ValueError(f"UNKNOWN_OR_MALFORMED_CATEGORY: {category!r}")

def summarize(rows):
    counts = Counter()
    for row in rows:
        state = classify_row(row)
        counts[state] += 1
        if state == "unverifiable":
            counts[row["reason_code"]] += 1
    return dict(counts)
