"""Delivery failures must be terminal and successful sends must expose a receipt."""

import json
import os
import sys
from pathlib import Path

import pytest


for _key in (
    "DART_API_KEY", "KIS_APP_KEY", "KIS_APP_SECRET", "KIS_ACCOUNT_NO",
    "TELEGRAM_API_ID", "TELEGRAM_API_HASH", "TELEGRAM_PHONE",
):
    os.environ.setdefault(_key, "delivery-contract-test")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "delivery-contract-test-token")
os.environ.setdefault("TELEGRAM_CHAT_ID", "delivery-contract-test-chat")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import notifier
from scripts.review import da_nightly_auto_apply_20261107 as da_nightly


class _Response:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code
        self.ok = 200 <= status_code < 300
        self.text = json.dumps(payload)

    def json(self):
        return self._payload


def _configure_sender(monkeypatch):
    monkeypatch.setattr(notifier.config, "TELEGRAM_BOT_TOKEN", "delivery-contract-test-token")
    monkeypatch.setattr(notifier.config, "TELEGRAM_CHAT_ID", "delivery-contract-test-chat")
    monkeypatch.setattr(notifier, "_sent", set())


def test_send_with_receipt_reads_back_message_id(monkeypatch):
    _configure_sender(monkeypatch)
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return _Response({
            "ok": True,
            "result": {
                "message_id": 91234,
                "text": kwargs["json"]["text"],
                "chat": {"id": 77},
            },
        })

    monkeypatch.setattr(notifier.requests, "post", post)
    receipt = notifier.send_with_receipt("receipt body", key="receipt-key")

    assert receipt["ok"] is True
    assert receipt["sent"] is True
    assert receipt["status"] == "sent"
    assert receipt["message_ids"] == [91234]
    assert calls[0][1]["json"]["text"] == "receipt body"
    assert "delivery-contract-test-token" not in json.dumps(receipt)


def test_http_failure_is_a_failed_receipt(monkeypatch):
    _configure_sender(monkeypatch)
    monkeypatch.setattr(
        notifier.requests, "post",
        lambda *a, **k: _Response({"ok": False, "description": "Bad Request"}, 400),
    )

    receipt = notifier.send_with_receipt("body")

    assert receipt["ok"] is False
    assert receipt["sent"] is False
    assert receipt["status"] == "http_error"
    assert receipt["http_status"] == 400


def test_success_without_message_id_fails_receipt_readback(monkeypatch):
    _configure_sender(monkeypatch)
    monkeypatch.setattr(
        notifier.requests, "post",
        lambda *a, **k: _Response({"ok": True, "result": {"text": "body"}}),
    )

    receipt = notifier.send_with_receipt("body")

    assert receipt["ok"] is False
    assert receipt["status"] == "receipt_invalid"
    assert receipt["message_ids"] == []


def test_duplicate_is_ok_but_not_a_new_send(monkeypatch):
    _configure_sender(monkeypatch)
    monkeypatch.setattr(notifier, "_sent", {"same-key"})

    receipt = notifier.send_with_receipt("body", key="same-key")

    assert receipt["ok"] is True
    assert receipt["sent"] is False
    assert receipt["status"] == "deduplicated"


def test_da_dry_run_imports_without_sending(monkeypatch):
    _configure_sender(monkeypatch)
    monkeypatch.setattr(
        notifier, "send_with_receipt",
        lambda *a, **k: pytest.fail("dry-run must not call the sender"),
    )
    gate = {"eligible": [], "held": [], "deferred": []}

    result = da_nightly.telegram_delivery(gate, dry_run=True, requested_send=False)

    assert result["ok"] is True
    assert result["sent"] is False
    assert result["status"] == "dry_run_import_ok"
    assert result["import"]["status"] == "import_ok"


def test_da_delivery_copies_verified_send_receipt(monkeypatch):
    _configure_sender(monkeypatch)
    monkeypatch.setattr(
        notifier, "send_with_receipt",
        lambda *a, **k: {
            "ok": True, "sent": True, "status": "sent", "key": "k",
            "message_ids": [321], "error": None, "http_status": 200,
        },
    )
    gate = {"eligible": [], "held": [], "deferred": []}

    result = da_nightly.telegram_delivery(gate, dry_run=False, requested_send=True)

    assert result["ok"] is True
    assert result["sent"] is True
    assert result["status"] == "sent"
    assert result["message_ids"] == [321]
    assert result["receipt"]["http_status"] == 200


def test_da_telegram_sent_tracks_receipt_and_main_exits_failed(tmp_path, monkeypatch):
    failure = {
        "dry_run": False,
        "requested_send": True,
        "message": "summary",
        "sent": False,
        "ok": False,
        "status": "http_error",
        "message_ids": [],
        "receipt": None,
        "error": "HTTP 400",
        "import": None,
    }
    ledger = {}
    candidate = tmp_path / "candidate.json"
    candidate.write_text('{"rows": []}', encoding="utf-8")
    monkeypatch.setattr(da_nightly, "ROOT", tmp_path)
    monkeypatch.setattr(da_nightly, "telegram_delivery", lambda *a, **k: failure)
    monkeypatch.setattr(
        da_nightly, "record_collection_outcome",
        lambda *a, **k: ledger.update(k) or 1,
    )
    monkeypatch.setattr(sys, "argv", [
        "da_nightly_auto_apply_20261107.py", str(candidate),
        "--mode", "report", "--telegram-send", "--output", "report.json",
    ])

    with pytest.raises(SystemExit) as exc:
        da_nightly.main()

    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert exc.value.code == 1
    assert report["telegram"]["sent"] is False
    assert report["telegram"]["status"] == "http_error"
    assert ledger["status"] == "failed"
    assert ledger["exit_code"] == 1
    assert ledger["details"]["telegram_sent"] is False


def test_da_partial_chunk_failure_is_not_reported_as_sent(monkeypatch):
    monkeypatch.setattr(
        notifier, "send_with_receipt",
        lambda *a, **k: {
            "ok": False, "sent": True, "status": "receipt_invalid",
            "key": "k", "message_ids": [11], "error": "chunk 2 failed",
            "http_status": 200,
        },
    )
    gate = {"eligible": [], "held": [], "deferred": []}

    result = da_nightly.telegram_delivery(gate, dry_run=False, requested_send=True)

    assert result["ok"] is False
    assert result["sent"] is False
    assert result["message_ids"] == [11]
    assert result["status"] == "receipt_invalid"
