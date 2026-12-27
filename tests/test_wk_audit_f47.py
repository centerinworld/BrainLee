import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_apply_cell_fixes_run_ids_are_uuid_scoped_and_distinct():
    from scripts.review.apply_cell_fixes import new_run_id

    first = new_run_id()
    second = new_run_id()
    assert first != second
    assert first.startswith("apply_cell_fixes_")
    assert second.startswith("apply_cell_fixes_")
    assert len(first.rsplit("_", 1)[-1]) == 36
    assert len(second.rsplit("_", 1)[-1]) == 36


def test_supersession_dry_run_lists_exactly_the_reviewed_entry():
    script = ROOT / "scripts/review/dryrun_approval_supersessions_20261116.py"
    result = subprocess.run(
        [sys.executable, str(script), "--json"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(result.stdout)
    assert payload["mode"] == "dry-run"
    assert payload["db_writes"] == 0
    assert payload["entries"] == [
        {
            "approval_id": 126,
            "approval_ref": "isbs_033790_065510_v1",
            "superseded_by_approval_id": 127,
            "superseded_by_ref": "isbs_033790_065510_v3",
            "reason": "candidate hash mismatch / missing required fields; zero cells applied",
            "source": "research_outputs/sessionAuto_audit2_20261115.md:20,40,107",
        }
    ]
