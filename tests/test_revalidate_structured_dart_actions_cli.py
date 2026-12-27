import json, sqlite3, subprocess, sys

def test_public_cli_fails_closed_and_is_deterministic(tmp_path):
    db = tmp_path / "fixture.db"; c = sqlite3.connect(db)
    c.executescript("""CREATE TABLE corporate_action_events(id INTEGER PRIMARY KEY,stock_code TEXT,event_date TEXT,event_type TEXT,old_shares REAL,new_shares REAL,share_ratio REAL,backward_price_factor REAL,evidence_report_name TEXT,evidence_rcept_no TEXT,evidence_url TEXT,adjustment_status TEXT); CREATE TABLE dart_equity_issue_events(rcept_no TEXT PRIMARY KEY,report_nm TEXT);""")
    c.execute("INSERT INTO corporate_action_events VALUES (1,'000001','2026-01-02','bonus_issue',100,200,2,.5,'무상증자 결정','R1','https://dart/R1','factor_confirmed')")
    c.execute("INSERT INTO corporate_action_events VALUES (2,'000002','2026-02-30','bonus_issue',100,200,3,.333,'무상증자 결정','R2','https://dart/R2','factor_confirmed')")
    c.execute("INSERT INTO dart_equity_issue_events VALUES ('R1','무상증자 결정')"); c.execute("INSERT INTO dart_equity_issue_events VALUES ('R2','무상증자 결정')"); c.commit(); c.close()
    script = "scripts/revalidate_structured_dart_actions.py"; j1=tmp_path/'a.json'; x1=tmp_path/'a.csv'; j2=tmp_path/'b.json'; x2=tmp_path/'b.csv'
    cmd=[sys.executable,script,"--db",str(db),"--json",str(j1),"--csv",str(x1)]
    cmd.append("--fixture-dry-run"); out=subprocess.check_output(cmd,text=True); assert '"db_writes": 0' in out and 'fixture-dry-run' in out
    cmd=[sys.executable,script,"--db",str(db),"--json",str(j2),"--csv",str(x2),"--fixture-dry-run"]; subprocess.check_output(cmd,text=True)
    a=json.loads(j1.read_text()); b=json.loads(j2.read_text()); assert a["audit_sha256"] == b["audit_sha256"]
    assert a["counts"] == {"total":2,"verified":1,"review_required":1}; assert "malformed_event_date" in a["rejection_reasons"]
    assert json.loads(j1.read_text())["rows"][1]["promotable_factor"] is False
    assert json.loads(j1.read_text())["rows"][0]["evidence_report_name"] == "무상증자 결정"
