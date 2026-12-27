import gzip
import json


def test_extract_streams_gzip_json_and_plain_fallback(monkeypatch, tmp_path):
    import fin_norm

    root = tmp_path / "dart"
    filing_dir = root / "000001"
    filing_dir.mkdir(parents=True)
    rows = [{"account_id": "ifrs-full_Revenue", "thstrm_amount": "123"}]
    gz_path = filing_dir / "2025_1_CFS.json.gz"
    with gzip.open(gz_path, "wt", encoding="utf-8") as fh:
        json.dump(rows, fh)
    monkeypatch.setattr(fin_norm, "RAW_DART", root)
    monkeypatch.setattr(fin_norm, "dart_key_for_fiscal", lambda code, y, q: (y, q))
    monkeypatch.setattr("financial_rereview_20261002.extract", lambda payload, col: {"revenue": payload[0][col]})
    fin_norm._extract.cache_clear()
    assert fin_norm._extract("000001", 2025, 1, "CFS", "thstrm_amount") == {"revenue": "123"}

    plain_path = filing_dir / "2025_2_CFS.json.gz"
    plain_path.write_text(json.dumps(rows), encoding="utf-8")
    fin_norm._extract.cache_clear()
    assert fin_norm._extract("000001", 2025, 2, "CFS", "thstrm_amount") == {"revenue": "123"}
