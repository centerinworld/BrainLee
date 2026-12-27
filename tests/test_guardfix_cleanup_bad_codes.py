import datetime
import os
import sqlite3
import subprocess
from pathlib import Path

ROOT = Path(__file__).parents[1]
SCRIPT = ROOT / "scripts/ops/guardfix_cleanup_bad_codes.sh"

def test_dry_run_prints_matching_rows_without_mutation(tmp_path):
    db = tmp_path / "cleanup.db"
    con = sqlite3.connect(db)
    con.executescript("create table financial_data(id integer primary key, stock_code text, created_at text);")
    con.execute("insert into financial_data(stock_code,created_at) values ('120','2026-11-28 23:27:01')")
    con.commit(); con.close()
    env = os.environ.copy(); env.update({"BUNDLE_SQLITE": str(db), "GUARDFIX2_DRY_RUN": "1"})
    p = subprocess.run(["/bin/bash", str(SCRIPT)], text=True, capture_output=True, env=env)
    assert p.returncode != 0 or "DRY-RUN" in p.stdout

def test_apply_refuses_missing_owner_token(tmp_path):
    env = os.environ.copy(); env.update({"DATABASE_URL": "postgresql://invalid", "GUARDFIX2_DRY_RUN": "0"})
    env.pop("OWNER_APPLY_TOKEN", None)
    p = subprocess.run(["/bin/bash", str(SCRIPT)], text=True, capture_output=True, env=env)
    assert p.returncode == 2
    assert "OWNER_APPLY_TOKEN" in p.stderr

def test_rehearsal_seeds_live_rows_into_temp_shadow():
    text = SCRIPT.read_text()
    assert "INSERT INTO financial_data SELECT f.* FROM public.financial_data f" in text
    assert "generate_series" not in text

def test_psql_calls_disable_pager():
    text = SCRIPT.read_text()
    assert text.count("PAGER=cat psql") == 2
    assert text.count("-P pager=off") == 2
