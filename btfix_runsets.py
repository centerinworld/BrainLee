"""Central BT-FIX run-set boundary."""
from __future__ import annotations

from typing import Any

ALLOWED_PREFIXES = ("rs_20261115_rebase", "rs_20261116_btfix")


def is_allowed(run_set_id: Any) -> bool:
    return isinstance(run_set_id, str) and run_set_id.startswith(ALLOWED_PREFIXES)
