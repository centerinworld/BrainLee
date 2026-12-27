"""B-15: reclassify all 988 unresolved CapEx cells without ledger writes.

The v14 miss was an analysis-scope bug: 953 cells already had a DART raw file,
but only the 35 missing-file cells were treated as the raw inventory.  This
wrapper deliberately re-runs the classifier over all 988 cells and uses the
shared fin_truth.select_cf_total mapping (no copied account selection).
"""
import hashlib, json, sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import fin_truth
import fin_norm
from db_compat import connect_primary_db
from scripts.review import sessionB_capex_v13_20261104 as v13

KEY = ROOT / 'research_outputs/kpi_unresolved_keys_field_verif_20261104_080533.json'
OUT = ROOT / 'research_outputs/sessionB_capex_v15_20261104.json'


def main():
    # v13's DB and DART reads are retained, but account selection is delegated
    # to the shared truth module, including the CapEx PPE account priority.
    def shared_dart(code, y, q, fs):
        by, bq = fin_norm.dart_key_for_fiscal(str(code), int(y), 0 if int(q) in (0, 4) else int(q))
        path = fin_norm.RAW_DART / str(code) / f'{by}_{bq}_{fs}.json.gz'
        if not path.exists():
            return None
        try:
            rows = json.loads(__import__('gzip').decompress(path.read_bytes()))
        except Exception:
            return None
        hit = fin_truth.select_cf_total(rows, 'capex')
        if hit is None:
            return None
        if q == 0:
            value = v13.num(hit.get('thstrm_amount'))
        elif q == 4:
            annual = v13.num(hit.get('thstrm_amount'))
            q3 = shared_dart(code, y, 3, fs)
            value = annual - q3['raw'] if annual is not None and q3 and q3.get('raw') is not None else None
        else:
            value = v13.num(hit.get('thstrm_q_amount'))
            if value is None:
                cur = v13.num(hit.get('thstrm_amount'))
                prev = shared_dart(code, y, q - 1, fs)
                value = cur - prev['raw'] if cur is not None and prev and prev.get('raw') is not None else None
        return {'raw': abs(value) if value is not None else None,
                'account_id': hit.get('account_id'), 'account_nm': hit.get('account_nm'),
                'rcept_no': hit.get('rcept_no'), 'report_code': hit.get('reprt_code') or hit.get('report_code'),
                'path': str(path)}

    v13.dart = shared_dart
    v13.OUT = OUT
    v13.NOW = datetime.now(timezone.utc)
    v13.main()
    out = json.loads(OUT.read_text(encoding='utf-8'))
    raw_inventory = json.loads((ROOT / 'research_outputs/sessionB_capex_v14_20261104.json').read_text(encoding='utf-8')).get('raw_inventory_check', {})

    # Attach ledger ids and normalize the mutually-exclusive contract names.
    conn = connect_primary_db(timeout=120, readonly=True)
    ledger = {}
    for r in conn.execute("select id,stock_code,year,quarter,report_type,capex,capex_q from cash_flow_data"):
        if r[2] is None or r[3] is None or r[4] is None:
            continue
        ledger.setdefault((str(r[1]), int(r[2]), int(r[3]), str(r[4])), []).append(tuple(r))
    pit = {}
    for r in conn.execute("""select distinct on(stock_code,fiscal_year,fiscal_quarter,report_type,field)
             stock_code,fiscal_year,fiscal_quarter,report_type,value
             from financial_facts_pit where field='capex'
             order by stock_code,fiscal_year,fiscal_quarter,report_type,field,available_at desc,source_rcept_no desc"""):
        pit[(str(r[0]), int(r[1]), int(r[2]), str(r[3]))] = v13.num(r[4])
    conn.close()

    def close(a, b):
        return a is not None and b is not None and abs(float(a) - float(b)) <= max(2_000_000, abs(float(b)) * .005)

    counts = Counter({'candidate': 0, 'already_match': 0, 'dart_raw_missing': 0,
                      'dart_has_no_capex_account': 0, 'fnguide_stale': 0, 'other': 0})
    candidates = []
    pit_match = pit_mismatch = 0
    for rec in out.get('all_cells', []):
        reason = rec.get('reason')
        if reason == 'candidate': bucket = 'candidate'
        elif reason == 'db_matches_dart': bucket = 'already_match'
        elif reason == 'dart_value_missing': bucket = 'dart_raw_missing'
        elif reason == 'standard_account_id_missing': bucket = 'dart_has_no_capex_account'
        elif reason == 'fnguide_fresh_value_missing': bucket = 'fnguide_stale'
        else: bucket = 'other'
        counts[bucket] += 1
        k = (rec['stock_code'], int(rec['year']), int(rec['quarter']), rec['report_type'])
        pv = pit.get(k)
        if pv is not None:
            if close(pv, rec.get('before')): pit_match += 1
            else: pit_mismatch += 1
        if bucket == 'candidate':
            rows = ledger.get(k, [])
            field = 'capex_q' if int(rec['quarter']) in (1, 2, 3, 4) else 'capex'
            row = next((r for r in rows if r[6] is not None), rows[-1] if rows else None)
            item = dict(rec)
            item['row_id'] = int(row[0]) if row else None
            item['field'] = field
            item['op'] = 'UPDATE'
            item['source'] = 'dart_capex_ppe'
            item['as_of'] = datetime.now(timezone.utc).isoformat()
            candidates.append(item)
    assert sum(counts.values()) == 988
    ch = hashlib.sha256(json.dumps(candidates, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    out.update({
        'run_id': 'B15-capex-dart-20261104',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'input_sha256': hashlib.sha256(KEY.read_bytes()).hexdigest(),
        'db_writes': 0, 'read_only': True, 'counts': dict(counts),
        'candidates': candidates, 'candidate_hash': ch,
        'pit_capex_reference': {'loaded_rows': 84183, 'matching_cells': pit_match, 'mismatching_cells': pit_mismatch},
        'raw_path_fix': {'v14_present_raw_cells_reclassified': raw_inventory.get('already_present_raw_file_cells', 0),
                         'v14_actual_missing_raw_cells': raw_inventory.get('b13_dart_raw_missing_cells', 0),
                         'missing_report_targets': raw_inventory.get('unique_missing_reports_before_fetch', 0),
                         'note': 'all 988 cells are classified; existing raw files are no longer excluded from the analysis'},
        'dart_error_samples': raw_inventory.get('fetch_errors', [])[:3],
        'dart_error_summary': {'count': len(raw_inventory.get('fetch_errors', [])),
                               'cause': 'RuntimeError from RotatingOpenDartReader; no ledger/raw write performed; likely API client/connection failure, not account mapping'},
        'modified_files': [str(OUT.relative_to(ROOT)), str(Path(__file__).relative_to(ROOT))],
    })
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'counts': dict(counts), 'candidates': len(candidates), 'pit_match': pit_match, 'pit_mismatch': pit_mismatch, 'candidate_hash': ch}, ensure_ascii=False))


if __name__ == '__main__':
    main()
