import csv
import datetime
import os
import sqlite3
import subprocess
from pathlib import Path

ROOT = Path(__file__).parents[1]
SCRIPT = ROOT / "scripts/ops/owner_bundle_template.sh"
PY = os.environ.get("BUNDLE_TEST_PYTHON", "/Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python")


def make_db(path):
    db = sqlite3.connect(path)
    db.executescript("""
    create table financial_data(id integer primary key, stock_code text, year int,
      quarter int, is_annual int, report_type text, revenue numeric);
    create table cash_flow_data(id integer primary key, stock_code text, year int,
      quarter int, is_annual int, report_type text, capex numeric);
    create table data_fix_log(run_id text, approval_ref text, source_job text, fixed_at text);
    """)
    db.commit(); db.close()


def make_csv(path):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["op", "table", "stock_code", "year", "quarter", "is_annual", "report_type", "field", "row_id", "before", "after"])
        w.writeheader()
        w.writerow(dict(op="INSERT", table="financial_data", stock_code="T1", year="2026", quarter="3", is_annual="0", report_type="OFS", field="revenue", row_id="", before="", after="12"))


def run(csv_path, db, bash="/bin/bash", default_python=False, **extra):
    env = os.environ.copy(); env.update(BUNDLE_SQLITE=str(db), BUNDLE_KPI_CMD="echo KPI_OK"); env.update(extra)
    env.setdefault("OWNER_APPLY_TOKEN", "YES-" + datetime.date.today().strftime("%Y%m%d"))
    if extra.get("NO_BUNDLE_SQLITE"):
        env.pop("BUNDLE_SQLITE", None)
    if extra.get("CLEAR_DSNS"):
        env.pop("DATABASE_URL", None); env.pop("POSTGRES_DATABASE_URL", None)
    if default_python:
        env.pop("BUNDLE_PYTHON", None)
        default = ROOT / "venv/bin/python"
        default.parent.mkdir(parents=True, exist_ok=True)
        if not default.exists():
            default.symlink_to(PY)
    else:
        env["BUNDLE_PYTHON"] = PY
    return subprocess.run([bash, str(SCRIPT), str(csv_path)], text=True, capture_output=True, env=env)


def test_token_refusal_happens_after_preflight(tmp_path):
    db = tmp_path / "x.db"; csv_path = tmp_path / "x.csv"; make_db(db); make_csv(csv_path)
    p = run(csv_path, db, default_python=True)
    assert p.returncode == 0
    assert "STAGE 1 preflight" in p.stdout
    assert "reason=set BUNDLE_CONFIRM=APPLY to write" in p.stdout
    assert "STAGE 2 apply" not in p.stdout


def test_stage_order_and_kpi(tmp_path):
    db = tmp_path / "x.db"; csv_path = tmp_path / "x.csv"; make_db(db); make_csv(csv_path)
    p = run(csv_path, db, bash="/bin/bash", BUNDLE_CONFIRM="APPLY", OWNER_APPLY_TOKEN="YES-" + datetime.date.today().strftime("%Y%m%d"))
    assert p.returncode == 0, p.stdout + p.stderr
    assert [p.stdout.index(x) for x in ("STAGE 1 preflight", "STAGE 2 apply", "STAGE 3 readback", "STAGE 4 KPI query")] == sorted(p.stdout.index(x) for x in ("STAGE 1 preflight", "STAGE 2 apply", "STAGE 3 readback", "STAGE 4 KPI query"))
    assert "KPI_OK" in p.stdout
    db = sqlite3.connect(db)
    assert db.execute("select revenue from financial_data").fetchone()[0] == 12


def test_bash32_empty_db_args_and_default_python(tmp_path):
    db = tmp_path / "x.db"; csv_path = tmp_path / "x.csv"; make_db(db); make_csv(csv_path)
    p = run(csv_path, db, bash="/bin/bash", default_python=True)
    assert p.returncode == 0
    assert "STAGE 1 preflight" in p.stdout
    assert "reason=set BUNDLE_CONFIRM=APPLY to write" in p.stdout

def test_bundle_root_searches_ancestors(tmp_path):
    bundle = tmp_path / "outside" / "research_outputs" / "plan" / "Q3CATCH1"
    bundle.mkdir(parents=True)
    script = Path(__file__).parents[1] / "scripts" / "ops" / "owner_bundle_template.sh"
    copied = bundle / "owner_bundle.sh"
    copied.write_text(script.read_text())
    copied.chmod(0o755)
    assert "while [ \"$probe\" != / ]" in copied.read_text()


def test_postgres_dsn_fallback_is_forwarded_without_printing_value(tmp_path):
    db = tmp_path / "x.db"; csv_path = tmp_path / "x.csv"; make_db(db); make_csv(csv_path)
    applier = tmp_path / "applier.sh"
    applier.write_text("#!/usr/bin/env python3\nimport os\nfrom pathlib import Path\nPath(os.environ['BUNDLE_DSN_CAPTURE']).write_text(os.environ['DATABASE_URL'])\n")
    applier.chmod(0o755)
    capture = tmp_path / "dsn.txt"
    env = {"BUNDLE_APPLIER": str(applier), "BUNDLE_DSN_CAPTURE": str(capture),
           "POSTGRES_DATABASE_URL": "postgresql://secret.example/db"}
    p = run(csv_path, db, **env)
    assert p.returncode == 0
    assert capture.read_text().strip() == "postgresql://secret.example/db"
    assert "secret.example" not in p.stdout + p.stderr


def test_database_url_remains_preferred_when_postgres_dsn_is_absent(tmp_path):
    db = tmp_path / "x.db"; csv_path = tmp_path / "x.csv"; make_db(db); make_csv(csv_path)
    applier = tmp_path / "applier.sh"
    applier.write_text("#!/usr/bin/env python3\nimport os\nfrom pathlib import Path\nPath(os.environ['BUNDLE_DSN_CAPTURE']).write_text(os.environ['DATABASE_URL'])\n")
    applier.chmod(0o755)
    capture = tmp_path / "dsn.txt"
    p = run(csv_path, db, BUNDLE_APPLIER=str(applier), BUNDLE_DSN_CAPTURE=str(capture),
            DATABASE_URL="postgresql://legacy.example/db", POSTGRES_DATABASE_URL="")
    assert p.returncode == 0
    assert capture.read_text().strip() == "postgresql://legacy.example/db"


def test_missing_dsn_has_reason(tmp_path):
    db = tmp_path / "x.db"; csv_path = tmp_path / "x.csv"; make_db(db); make_csv(csv_path)
    applier = tmp_path / "applier.sh"
    applier.write_text("#!/usr/bin/env python3\n")
    applier.chmod(0o755)
    p = run(csv_path, db, BUNDLE_APPLIER=str(applier), BUNDLE_CONFIRM="APPLY", OWNER_APPLY_TOKEN="YES-" + datetime.date.today().strftime("%Y%m%d"), NO_BUNDLE_SQLITE="1", CLEAR_DSNS="1")
    assert p.returncode == 2
    assert "ERROR: reason=DATABASE_URL or BUNDLE_SQLITE required" in p.stderr
