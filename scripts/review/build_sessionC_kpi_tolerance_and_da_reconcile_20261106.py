#!/usr/bin/env python3
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
KPI = ROOT / 'research_outputs/kpi_unresolved_keys_field_verif_20261106_after_dedup.json'
RES = ROOT / 'research_outputs/sessionC_da_fnguide_residual_20261106.json'
OUT = ROOT / 'research_outputs/sessionC_kpi_tolerance_and_da_reconcile_20261106.json'

def main():
    d = json.loads(KPI.read_text())
    areas = {}
    for area, spec in d['areas'].items():
        rows = [r for r in spec['keys']
                if r.get('db_value') is not None and r.get('fnguide_value') is not None
                and abs(float(r['db_value']) - float(r['fnguide_value']))
                    <= max(2_000_000, abs(float(r['fnguide_value'])) * 0.005)]
        areas[area] = {'count': len(rows), 'sample': rows[:5],
                       'basis': 'max(abs(diff)<=2,000,000, 0.5% of FnGuide)'}
    res = json.loads(RES.read_text())
    out = {
        'read_only': True,
        'tolerance_definition': {
            'close_fg': 'absolute difference <= 2,000,000 only (build_field_verification_20261003.py:134)',
            'close': 'absolute difference <= max(2,000,000, 0.5% of FnGuide), legacy Naver helper (lines 96,100)',
            'actual_status_gate': 'build_field_verification_20261003.py:356-357 uses close_fg for ordinary rows; foreign rows use close_fx/close_fx_fnguide_match; Naver is supplemental.'
        },
        'within_tolerance_unconfirmed': areas,
        'da_crosswalk': {
            'C28': {'fresh_snapshot_missing': 2607, 'snapshot_has_no_value': 3604, 'snapshot_value_present': 976},
            'current_residual': res['counts'],
            'mapping_note': 'C-28 is the 7,187-cell baseline partition; current categories use the newer snapshot freshness, component and protection checks, so buckets are not numerically identical.'
        },
        'da_final_policy_partition': {
            'snapshot_exists_value_exists_stale_or_currently_unusable': 'current stale_snapshot and component/protection buckets',
            'snapshot_exists_value_missing': 'FnGuide recollection required; no DART fallback',
            'snapshot_missing': 'FnGuide recollection required'
        },
        '005930_2025Q3_depreciation': {
            'db': 14130000000000, 'fnguide': 10961595000000,
            'judgement': 'basis mismatch candidate: DB appears annual/YTD-scale while FnGuide is 3M; verify depreciation versus depreciation+amortization composition before correction.'
        },
        'tolerance_fix': 'diff-only proposal; no KPI rerun and no ledger write',
        'source_run': d.get('run_id')
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps({'output': str(OUT), 'areas': {k:v['count'] for k,v in areas.items()}}, ensure_ascii=False))

if __name__ == '__main__':
    main()
