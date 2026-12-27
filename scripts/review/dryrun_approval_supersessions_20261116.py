"""Print the approval supersession manifest without opening or changing a DB."""
from __future__ import annotations

import argparse
import json


SUPERSESSIONS = (
    {
        "approval_id": 126,
        "approval_ref": "isbs_033790_065510_v1",
        "superseded_by_approval_id": 127,
        "superseded_by_ref": "isbs_033790_065510_v3",
        "reason": "candidate hash mismatch / missing required fields; zero cells applied",
        "source": "research_outputs/sessionAuto_audit2_20261115.md:20,40,107",
    },
)


def superseded_entries():
    """Return the immutable, reviewed supersession entries."""
    return [dict(entry) for entry in SUPERSESSIONS]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    args = parser.parse_args()
    entries = superseded_entries()
    if args.json:
        print(json.dumps({"mode": "dry-run", "db_writes": 0, "entries": entries}, ensure_ascii=False, indent=2))
    else:
        for entry in entries:
            print(
                f"#{entry['approval_id']} {entry['approval_ref']} -> "
                f"#{entry['superseded_by_approval_id']} {entry['superseded_by_ref']}"
            )


if __name__ == "__main__":
    main()
