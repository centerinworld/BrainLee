from scripts.fix import fix_report_files_message_dates_20261121 as f


def test_prefix_and_epoch_dates():
    assert f.prefix_date("20251102_482_1762043256") == "2025-11-02"
    assert f.prefix_date("bad") is None and f.prefix_date("20251340_x") is None
    assert f.epoch_date("482_1762043256") == "2025-11-02"
    assert f.epoch_date("report.pdf") is None


def test_future_caption_date_is_corrected():
    r = {"id": 8096, "report_date": "2027-07-01", "saved_name": "20251102_482_1762043256", "file_name": "482_1762043256"}
    assert f.plan_row(r) == {"id": 8096, "old": "2027-07-01", "new": "2025-11-02", "evidence": "epoch"}


def test_already_correct_row_untouched():
    r = {"id": 1, "report_date": "2026-11-15", "saved_name": "20261115_x.pdf", "file_name": "x.pdf"}
    assert f.plan_row(r) is None


def test_prefix_epoch_disagreement_is_not_fixed():
    r = {"id": 2, "report_date": "2026-01-01", "saved_name": "20251102_1_1772000000", "file_name": "1_1772000000"}
    p = f.plan_row(r)
    assert p["new"] is None and "disagree" in p["evidence"]


def test_non_image_uses_prefix():
    r = {"id": 3, "report_date": "2025-04-01", "saved_name": "20260206_Memory.pptx", "file_name": "Memory.pptx"}
    assert f.plan_row(r)["new"] == "2026-02-06"


def test_main_requires_approval(monkeypatch):
    monkeypatch.setattr("sys.argv", ["x", "--apply"])
    assert f.main() == 2
