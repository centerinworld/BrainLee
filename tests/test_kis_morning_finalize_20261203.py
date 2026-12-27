from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "scheduler.py").read_text(encoding="utf-8")
JOB = SRC.split("def _job_kis_morning_finalize", 1)[1].split("def _loop_close_verify", 1)[0]


def test_registered_and_runs_before_contract_check():
    assert '("KIS아침종가확정", self._loop_kis_morning_finalize)' in SRC
    assert "self._wait_until(6, 30, skip_weekend=True)" in SRC


def test_only_previous_trading_day_and_never_over_official():
    assert '"--start", ymd, "--end", ymd' in JOB
    assert '"--days"' not in JOB
    assert JOB.index("if official > 0:") < JOB.index("subprocess.run(")


def test_previous_trading_day_skips_weekend():
    import scheduler
    assert scheduler.CollectionScheduler._previous_kr_trading_day(date(2026, 12, 7)) == date(2026, 12, 4)


def test_canonical_unadjusted_price_flag_and_krx_market_code():
    src = (ROOT / "collect_kis_ohlcv.py").read_text(encoding="utf-8")
    assert '"FID_ORG_ADJ_PRC":        "1"' in src
    assert '"FID_COND_MRKT_DIV_CODE": "UN"' not in src


def test_source_label_matches_requested_price_basis():
    src = (ROOT / "collect_kis_ohlcv.py").read_text(encoding="utf-8")
    assert "kis_itemchart_unadjusted_1" in src
    assert "kis_itemchart_adjusted_0" not in src
