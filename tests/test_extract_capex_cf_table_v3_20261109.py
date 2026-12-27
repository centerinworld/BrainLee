from pathlib import Path
from scripts.review.extract_capex_cf_table_v3_20261109 import parse_zip
RAW=Path(__file__).resolve().parents[2]/'data_raw/dart_major_reports/session1_capex_doc_20261109'
def find(prefix):
 p=sorted(RAW.glob(prefix+'*.zip')); assert p; return p[0]
def test_039010_unit_is_thousand_won():
 r=parse_zip(find('039010_2024_0_CFS')); assert any(t['unit']=='천원' for t in r['tables'])
def test_089600_values_and_headers():
 r=parse_zip(find('089600_2026_1_OFS')); rows=[x for t in r['tables'] for x in t['rows']]; vals=[v for x in rows for v in x['normalized_values']]
 assert 279872000 in vals and 113091391 in vals; assert any(t['headers'] for t in r['tables'])
def test_target_documents_call_real_parser():
 prefixes=['039010_2024_0_CFS','065650_2023_0_CFS','448900_2023_0_CFS','448900_2023_0_OFS','089600_2025_0_OFS','089600_2026_1_OFS']
 assert all(isinstance(parse_zip(find(p))['tables'],list) for p in prefixes)
def test_scope_is_explicit_or_unknown_not_guessed():
 for p in ['039010_2024_0_CFS','065650_2023_0_CFS','448900_2023_0_CFS','448900_2023_0_OFS']:
  assert all(t['scope'] in {'CFS','OFS','scope_unknown'} for t in parse_zip(find(p))['tables'])
