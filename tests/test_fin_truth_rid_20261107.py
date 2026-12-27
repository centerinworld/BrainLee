import gzip,json
from pathlib import Path
import fin_truth

def _rows(code, year, report):
    p=Path('/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt')/code/f'{year}_{report}_CFS.json.gz'
    return json.loads(gzip.decompress(p.read_bytes()))

def test_rid_072770_components_sum():
    rows=_rows('072770',2026,1)
    got=fin_truth.select_cf_total(rows,'capex',allow_component_id_reclassification=True)
    assert got and abs(float(got['thstrm_amount'])-13437272)<1

def test_rid_off_keeps_legacy_standard_id_behavior():
    rows=_rows('072770',2026,1)
    got=fin_truth.select_cf_total(rows,'capex')
    assert got and abs(float(got['thstrm_amount'])-10700000)<1

def test_rid_real_aggregate_still_wins():
    rows=[{'sj_div':'CF','sj_nm':'현금흐름표','account_id':'ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities','account_nm':'유형자산의 취득','thstrm_amount':'100'}, {'sj_div':'CF','sj_nm':'현금흐름표','account_id':'dart_PurchaseOfOfficeEquipment','account_nm':'비품의 취득','thstrm_amount':'20'}]
    got=fin_truth.select_cf_total(rows,'capex',allow_component_id_reclassification=True)
    assert got and float(got['thstrm_amount'])==100

def test_rid_059090_real_aggregate_and_capitalized_cost_do_not_double_count():
    rows=_rows('059090',2026,1)
    off=fin_truth.select_cf_total(rows,'capex')
    on=fin_truth.select_cf_total(rows,'capex',allow_component_id_reclassification=True)
    assert off and on
    assert float(off['thstrm_amount'])==float(on['thstrm_amount'])
    assert float(on['thstrm_amount'])==87558570464.0

def test_rcapint_059090_adds_separate_capitalized_cost():
    rows=_rows('059090',2026,1)
    got=fin_truth.select_cf_total(rows,'capex',allow_capitalized_borrowing_cost=True)
    assert got and float(got['thstrm_amount'])==89120723026.0
