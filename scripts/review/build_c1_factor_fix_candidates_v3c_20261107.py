"""C-45c rerun: same collector as v3b with a new dated artifact."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.review import build_c1_factor_fix_candidates_v3b_20261107 as base

base.OUTPUT = ROOT / "research_outputs/c1_factor_fix_candidates_v3c_20261107.json"

if __name__ == "__main__":
    base.main()
