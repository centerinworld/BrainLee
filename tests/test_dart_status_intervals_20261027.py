from scripts.review.dart_status_intervals_20261027 import build_intervals, classify_official_first, _load_dart_status_intervals

def test_084180_halt_interval():
    intervals,current=build_intervals([{'rcept_no':'20260916900675','rcept_dt':'2026-09-16','report_nm':'주권매매거래정지 (상장폐지 사유발생)'}])
    assert current == 'HALTED'; assert intervals[-1]['start_date']=='2026-09-16'

def test_196490_liquidation_interval():
    intervals,current=build_intervals([{'rcept_no':'20260921900630','rcept_dt':'2026-09-21','report_nm':'주권매매거래정지해제 (상장폐지에 따른 정리매매 개시)'}])
    assert current == 'LIQUIDATION_TRADING'; assert intervals[-1]['status']=='LIQUIDATION_TRADING'

def test_normal_stock_without_status_disclosures_remains_trading():
    intervals,current=build_intervals([])
    assert current == 'TRADING'; assert intervals == []

def test_contract_name_is_bound_to_read_only_loader():
    assert _load_dart_status_intervals.__name__ == 'load_dart_status_intervals'

def test_official_rows_override_old_short_halt_disclosure():
    rows=[{'bas_dt':'2026-10-20','volume':100},{'bas_dt':'2026-10-21','volume':100},{'bas_dt':'2026-10-22','volume':100}]
    status,_=classify_official_first(rows,['2026-10-20','2026-10-21','2026-10-22'],[{'rcept_dt':'2020-09-22','report_nm':'주권매매거래정지(무상증자)'}])
    assert status == 'TRADING'

def test_official_gap_is_halted_but_liquidation_is_special():
    rows=[{'bas_dt':'2026-09-30','volume':100}]
    status,_=classify_official_first(rows,['2026-10-20','2026-10-21','2026-10-22','2026-10-23'],[{'rcept_dt':'2026-09-16','report_nm':'주권매매거래정지'}])
    assert status == 'HALTED'
    status,_=classify_official_first(rows,['2026-10-20','2026-10-21','2026-10-22','2026-10-23'],[{'rcept_dt':'2026-09-21','report_nm':'주권매매거래정지해제(상장폐지에 따른 정리매매 개시)'}])
    assert status == 'LIQUIDATION_TRADING'

def test_compact_krx_dates_are_normalized():
    status,_=classify_official_first([{'bas_dt':'20260930','volume':100}],['20261020','20261021','20261022','20261023'],[{'rcept_dt':'2026-09-16','report_nm':'주권매매거래정지'}])
    assert status == 'HALTED'
