from pathlib import Path
import gzip, json

import price_official_raw as mod


def test_same_ohlcv_tolerance():
    assert mod.same_ohlcv([1, 2, 3, 4, 5], [1.4, 2, 3, 4, 5])
    assert not mod.same_ohlcv([1, 2, 3, 4, 5], [1.6, 2, 3, 4, 5])


def test_load_krx_raw_reads_market_snapshot(tmp_path, monkeypatch):
    root = tmp_path / "krx"
    d = root / "sto_stk_bydd_trd"
    d.mkdir(parents=True)
    payload = [{"ISU_CD": "000001", "TDD_OPNPRC": "10", "TDD_HGPRC": "12",
                "TDD_LWPRC": "9", "TDD_CLSPRC": "11", "ACC_TRDVOL": "7"}]
    with gzip.open(d / "20261008.json.gz", "wt", encoding="utf-8") as f:
        json.dump(payload, f)
    monkeypatch.setattr(mod, "RAW_ROOT", root)
    assert mod.load_krx_raw("000001", "2026-10-08") == (10.0, 12.0, 9.0, 11.0, 7.0)


def test_missing_raw_is_fail_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "RAW_ROOT", tmp_path)
    assert mod.load_krx_raw("000001", "2026-10-08") is None
