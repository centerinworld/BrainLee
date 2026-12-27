"""Build the v4 candidate from the KPI-row-only v4 writer plan."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
src = json.loads((ROOT / "research_outputs/sessionB_capex_q_null_writer_dryrun_v4_20261109.json").read_text())
rows = [x for x in src["plan"] if x.get("fnguide_value") is not None]
groups = {}
for row in rows:
    groups.setdefault((row["stock_code"], row["year"], row["quarter"], row["report_type"], "capex_q"), []).append(row)
for key, items in groups.items():
    for row in items:
        row["duplicate_group"] = list(key) if len(items) > 1 else None
        row["duplicate_group_rows"] = len(items)
assert all(row["before"] is None and row["after"] >= 0 for row in rows)
assert all(row.get("rcept_no") and row.get("rcept_nos") and row.get("raw_paths") for row in rows)
candidate_hash = hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
out = {
    "read_only": True,
    "db_writes": 0,
    "source": "sessionB_capex_q_null_writer_dryrun_v4_20261109.json",
    "residual_file": "kpi_residual_keys_v5_20261108.json",
    "summary": {"candidate_hash": candidate_hash, "candidate_count": len(rows), "unique_key_count": len(groups), "row_count": len(rows)},
    "candidates": rows,
    "candidate_hash": candidate_hash,
    "candidate_count": len(rows),
    "unique_key_count": len(groups),
}
(ROOT / "research_outputs/sessionB_capex_q_fill_stage1_v4_20261109.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
print(json.dumps({"candidate_count": len(rows), "unique_key_count": len(groups), "candidate_hash": candidate_hash}, ensure_ascii=False))
