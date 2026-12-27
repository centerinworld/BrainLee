"""Read-only loader for KRX Open API stock OHLCV raw snapshots."""
from __future__ import annotations

import gzip
import json
from pathlib import Path

RAW_ROOT = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/krx_openapi")
MARKETS = ("sto_stk_bydd_trd", "sto_ksq_bydd_trd")


def load_krx_raw(code: str, day: str):
    """Return ``(open, high, low, close, volume)`` or None for a code/day."""
    code = str(code)
    day8 = str(day)[:10].replace("-", "")
    for market in MARKETS:
        path = RAW_ROOT / market / f"{day8}.json.gz"
        if not path.exists():
            continue
        try:
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                rows = json.load(fh)
        except (OSError, ValueError, TypeError):
            continue
        for row in rows:
            if str(row.get("ISU_CD", "")).strip() != code:
                continue
            def number(key):
                value = row.get(key)
                if value in (None, "", "-"):
                    return 0.0
                return float(str(value).replace(",", ""))
            return tuple(number(k) for k in (
                "TDD_OPNPRC", "TDD_HGPRC", "TDD_LWPRC", "TDD_CLSPRC", "ACC_TRDVOL"
            ))
    return None


def same_ohlcv(left, right, tolerance=0.5):
    return bool(left and right) and all(
        abs(float(a or 0) - float(b or 0)) <= tolerance
        for a, b in zip(left[:5], right[:5])
    )
