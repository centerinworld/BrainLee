"""Canonical TrendForce memory-price item names.

Only aliases evidenced by the saved TrendForce/DRAMeXchange fixtures belong
here.  The function is intentionally conservative: it never uses a price or
capacity alone to infer that two rows are the same product.
"""
from __future__ import annotations

import re


CANONICAL_ALIASES = {
    # DRAM spot labels changed ``G``/``Gb`` spelling and parenthesis spacing.
    "DDR5 16Gb (2Gx8) 4800/5600": "DDR5 16Gb (2Gx8) 4800/5600",
    "DDR5 16G (2Gx8) 4800/5600": "DDR5 16Gb (2Gx8) 4800/5600",
    "DDR5 16Gb 2Gx8 4800/5600": "DDR5 16Gb (2Gx8) 4800/5600",
    "DDR5 RDIMM 32GB": "DDR5 RDIMM 32GB 4800/5600",
    "DDR5 RDIMM 32GB 4800/5600": "DDR5 RDIMM 32GB 4800/5600",
    "DDR5 16Gb (2Gx8) eTT": "DDR5 16Gb (2Gx8) eTT",
    "DDR5 16G eTT": "DDR5 16Gb (2Gx8) eTT",
    "DDR4 16Gb (2Gx8) 3200": "DDR4 16Gb (2Gx8) 3200",
    "DDR4 16G 3200": "DDR4 16Gb (2Gx8) 3200",
    # The same MLC row is rendered with or without the die geometry suffix.
    "MLC 64Gb": "MLC 64Gb",
    "MLC 64Gb 8GBx8": "MLC 64Gb",
    # Wafer pages put the capacity either before or after TLC.
    "512Gb TLC": "TLC 512Gb",
    "TLC 512Gb": "TLC 512Gb",
    "TLC 512Gb wafer": "TLC 512Gb",
    "256Gb TLC": "TLC 256Gb",
    "TLC 256Gb": "TLC 256Gb",
    "TLC 256Gb wafer": "TLC 256Gb",
}


def _key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower().replace("×", "x"))


_ALIASES_BY_KEY = {_key(alias): canonical for alias, canonical in CANONICAL_ALIASES.items()}


def canonical_memory_item(item: str, *, market: str | None = None, segment: str | None = None) -> str:
    """Return one stable item key, or a whitespace-normalized original.

    ``market`` and ``segment`` are accepted for call-site clarity and future
    guardrails; the current evidence-backed aliases are unambiguous without
    guessing from those fields.
    """
    del market, segment
    text = re.sub(r"\s+", " ", str(item or "")).strip()
    return _ALIASES_BY_KEY.get(_key(text), text)


def normalize_memory_item(item: str, *, market: str | None = None, segment: str | None = None) -> tuple[str, str]:
    """Return ``(canonical_item, canonical_segment)`` for storage/parsing."""
    canonical = canonical_memory_item(item, market=market, segment=segment)
    normalized_segment = segment or "spot"
    if canonical.startswith("TLC ") and canonical.endswith("Gb"):
        normalized_segment = "wafer"
    return canonical, normalized_segment
