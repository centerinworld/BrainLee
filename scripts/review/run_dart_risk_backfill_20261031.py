"""Resumable DART risk-signal backfill; KEY3/KEY4 only."""
from __future__ import annotations
import json
import sys
from pathlib import Path
from datetime import datetime
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db
from collectors.dart_risk_signal_collector import collect_from_disclosures
from collectors.dart_backlog_collector import _fetch_document_with_key_rotation

OUT = ROOT / "research_outputs"
MANIFEST = OUT / "dart_risk_backfill_manifest_20261031.json"
STATE = OUT / "dart_risk_backfill_state_20261031.json"
PATTERNS = ("감사의견", "감사인", "횡령", "배임", "소송", "관리종목", "투자주의", "투자경고", "투자위험", "거래정지")

def build_manifest(conn):
    seen = set(); rows = []
    for p in PATTERNS:
        for r in conn.execute("SELECT rcept_no,stock_code,rcept_dt,report_nm FROM dart_disclosures WHERE rcept_dt >= '2021-01-01' AND report_nm ILIKE %s ORDER BY rcept_dt,rcept_no", ('%' + p + '%',)).fetchall():
            d = dict(r)
            if d['rcept_no'] not in seen:
                rows.append(d); seen.add(d['rcept_no'])
    MANIFEST.write_text(json.dumps({'generated_at': datetime.now().isoformat(), 'count': len(rows), 'rows': rows}, ensure_ascii=False, indent=2) + '\n')
    return rows

def main():
    c = connect_primary_db(); rows = build_manifest(c)
    state = {'manifest': str(MANIFEST), 'next_index': 0, 'processed': 0, 'planned': 0, 'errors': 0, 'started_at': datetime.now().isoformat()}
    if STATE.exists(): state.update(json.loads(STATE.read_text()))
    for i in range(int(state.get('next_index', 0)), len(rows)):
        try:
            result = collect_from_disclosures([rows[i]], _fetch_document_with_key_rotation, quota_keys=['KEY3','KEY4'], conn=c, dry_run=False)
            state['planned'] += int(result.get('planned', 0)); state['processed'] += 1
        except Exception as exc:
            state['errors'] += 1; state.setdefault('error_samples', []).append({'index': i, 'rcept_no': rows[i].get('rcept_no'), 'error': str(exc)[:300]})
        state['next_index'] = i + 1
        if state['processed'] % 25 == 0:
            state['updated_at'] = datetime.now().isoformat(); STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + '\n')
    state['finished_at'] = datetime.now().isoformat(); STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + '\n'); c.close()
    print(json.dumps(state, ensure_ascii=False))

if __name__ == '__main__': main()
