import json
import os
import runpy
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

import api_rate_limiter
import dart_key_manager
import db_compat
from scripts.review import fetch_fiscal_month_acc_mt_20261107 as resolver


FAKE_KEYS = ["DUMMY-KEY-ONE", "DUMMY-KEY-TWO"]
CORP_ROWS = [
    {"stock_code": "000660", "corp_name": "SK하이닉스", "corp_code": "00164779"},
    {"stock_code": "005930", "corp_name": "삼성전자", "corp_code": "00126380"},
]


class FakeResponse:
    def __init__(self, body=None, *, status_code=200, json_error=False):
        self._body = body
        self.status_code = status_code
        self._json_error = json_error

    def json(self):
        if self._json_error:
            raise ValueError("not json")
        return self._body


class FakeTransport:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []
        self.keys_seen = []

    def __call__(self, url, *, params, timeout):
        self.calls.append(params["corp_code"])
        self.keys_seen.append(params["crtfc_key"])
        value = self.responses[params["corp_code"]]
        if isinstance(value, list):
            value = value.pop(0) if len(value) > 1 else value[0]
        if isinstance(value, Exception):
            raise value
        return value


class AllowLimiter:
    def __init__(self):
        self.calls = []

    def wait(self, api, *, quota_key, caller):
        self.calls.append((api, quota_key, caller))
        return True

    def report_block(self, api):
        self.calls.append((api, "blocked"))


class RefusingLimiter:
    def __init__(self):
        self.calls = []

    def wait(self, api, *, quota_key, caller):
        self.calls.append((api, quota_key, caller))
        return False

    def report_block(self, api):
        self.calls.append((api, "blocked"))


def _now():
    return datetime(2026, 11, 17, 12, 0, 0, tzinfo=timezone.utc)


def _run_cli(
    output,
    *,
    targets,
    target_loader=None,
    corp_rows=CORP_ROWS,
    transport,
    limiter=None,
    limit=100,
    offset=0,
    retries=0,
):
    return resolver.main(
        [
            "--limit", str(limit),
            "--offset", str(offset),
            "--output", str(output),
            "--retries", str(retries),
            "--retry-backoff", "0",
        ],
        target_loader=target_loader or (lambda: targets),
        corp_loader=lambda keys: resolver.corp_maps(corp_rows),
        keys=FAKE_KEYS,
        http_get=transport,
        limiter=limiter or AllowLimiter(),
        sleep=lambda _seconds: None,
        now=_now,
    )


def _records(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def test_cli_resume_skips_successful_checkpoint_and_continues(tmp_path):
    output = tmp_path / "checkpoint.jsonl"
    targets = [
        {"stock_code": "000660", "stock_name": "SK하이닉스"},
        {"stock_code": "005930", "stock_name": "삼성전자"},
    ]
    transport = FakeTransport({
        "00164779": FakeResponse({"status": "000", "acc_mt": "06"}),
        "00126380": FakeResponse({"status": "000", "acc_mt": "12"}),
    })

    first = _run_cli(output, targets=targets, transport=transport, limit=1)
    assert first["records_written"] == 1
    assert transport.calls == ["00164779"]

    second = _run_cli(output, targets=targets, transport=transport, limit=1)
    assert second["records_written"] == 1
    assert second["already_checkpointed"] == 1
    assert transport.calls == ["00164779", "00126380"]

    third = _run_cli(output, targets=targets, transport=transport, limit=1)
    assert third["records_written"] == 0
    assert third["api_calls"] == 0
    assert transport.calls == ["00164779", "00126380"]

    records = _records(output)
    assert [record["stock_code"] for record in records] == ["000660", "005930"]
    assert [record["acc_mt"] for record in records] == ["06", "12"]


def test_cli_duplicate_preferred_and_common_resolves_to_one_issuer_call(tmp_path):
    output = tmp_path / "checkpoint.jsonl"
    targets = [
        {"stock_code": "005935", "stock_name": "삼성전자우"},
        {"stock_code": "005930", "stock_name": "삼성전자"},
    ]
    transport = FakeTransport({
        "00126380": FakeResponse({"status": "000", "acc_mt": "12"}),
    })

    summary = _run_cli(output, targets=targets, transport=transport)

    assert summary["api_calls"] == 1
    assert transport.calls == ["00126380"]
    records = _records(output)
    assert [record["stock_code"] for record in records] == ["005930", "005935"]
    assert [record["status"] for record in records] == ["SAVED", "DUPLICATE_CORP"]
    assert records[1]["primary_stock_code"] == "005930"
    assert records[1]["http_attempts"] == 0


def test_cli_duplicate_is_not_closed_when_primary_transient_then_resumes(tmp_path):
    output = tmp_path / "checkpoint.jsonl"
    targets = [
        {"stock_code": "005935", "stock_name": "삼성전자우"},
        {"stock_code": "005930", "stock_name": "삼성전자"},
    ]
    failing_transport = FakeTransport({
        "00126380": [TimeoutError("one"), TimeoutError("two")],
    })

    first = _run_cli(output, targets=targets, transport=failing_transport, retries=0)

    assert first["next_offset"] == 0
    first_records = _records(output)
    assert [record["status"] for record in first_records] == ["TRANSIENT_EXHAUSTED"]
    assert "DUPLICATE_CORP" not in {record["status"] for record in first_records}

    retry_transport = FakeTransport({
        "00126380": FakeResponse({"status": "000", "acc_mt": "12"}),
    })
    second = _run_cli(output, targets=targets, transport=retry_transport, offset=0)

    assert second["api_calls"] == 1
    assert [record["status"] for record in _records(output)[-2:]] == [
        "SAVED",
        "DUPLICATE_CORP",
    ]


def test_legacy_success_without_corp_code_still_blocks_duplicate_call(tmp_path):
    output = tmp_path / "checkpoint.jsonl"
    output.write_text(json.dumps({
        "stock_code": "000660",
        "stock_name": "SK하이닉스",
        "status": "SAVED",
        "acc_mt": "06",
    }) + "\n", encoding="utf-8")
    transport = FakeTransport({})
    corp_rows = CORP_ROWS + [
        {"stock_code": "000665", "corp_name": "SK하이닉스우", "corp_code": "00164779"},
    ]

    summary = _run_cli(
        output,
        targets=[
            {"stock_code": "000660", "stock_name": "SK하이닉스"},
            {"stock_code": "000665", "stock_name": "SK하이닉스우"},
        ],
        corp_rows=corp_rows,
        transport=transport,
    )

    assert summary["api_calls"] == 0
    assert transport.calls == []
    duplicate = _records(output)[-1]
    assert duplicate["status"] == "DUPLICATE_CORP"
    assert duplicate["primary_stock_code"] == "000660"


def test_cli_missing_ambiguous_corp_and_invalid_acc_mt_fail_closed(tmp_path):
    output = tmp_path / "checkpoint.jsonl"
    corp_rows = CORP_ROWS + [
        {"stock_code": "000020", "corp_name": "중복회사", "corp_code": "00000001"},
        {"stock_code": "000020", "corp_name": "중복회사2", "corp_code": "00000002"},
    ]
    targets = [
        {"stock_code": "000010", "stock_name": "미매핑"},
        {"stock_code": "000020", "stock_name": "중복회사"},
        {"stock_code": "000660", "stock_name": "SK하이닉스"},
        {"stock_code": "005930", "stock_name": "삼성전자"},
    ]
    transport = FakeTransport({
        "00164779": FakeResponse({"status": "000", "acc_mt": "13"}),
        "00126380": FakeResponse({"status": "000"}),
    })

    summary = _run_cli(output, targets=targets, corp_rows=corp_rows, transport=transport)

    records = _records(output)
    assert [record["status"] for record in records] == [
        "CORP_CODE_MISSING",
        "CORP_CODE_AMBIGUOUS",
        "INVALID_ACC_MT",
        "INVALID_ACC_MT",
    ]
    assert [record["stock_code"] for record in records] == ["000010", "000020", "000660", "005930"]
    assert records[2]["reason"] == "acc_mt_invalid"
    assert records[3]["reason"] == "acc_mt_missing"
    assert all("acc_mt" not in record for record in records)
    assert transport.calls == ["00164779", "00126380"]
    assert summary["api_calls"] == 2


def test_cli_limiter_refusal_records_no_call_and_no_month(tmp_path):
    output = tmp_path / "checkpoint.jsonl"
    targets = [{"stock_code": "005930", "stock_name": "삼성전자"}]
    transport = FakeTransport({})
    limiter = RefusingLimiter()

    summary = _run_cli(output, targets=targets, transport=transport, limiter=limiter)

    record = _records(output)[0]
    assert record["status"] == "LIMITER_BLOCKED"
    assert record["retryable"] is True
    assert record["http_attempts"] == 0
    assert "acc_mt" not in record
    assert transport.calls == []
    assert summary["api_calls"] == 0
    assert summary["stopped_reason"] == "limiter_blocked"
    assert [call[1] for call in limiter.calls] == ["KEY1", "KEY2"]


def test_cli_transient_exhaustion_and_malformed_response_fail_closed(tmp_path):
    output = tmp_path / "checkpoint.jsonl"
    targets = [
        {"stock_code": "000660", "stock_name": "SK하이닉스"},
        {"stock_code": "005930", "stock_name": "삼성전자"},
    ]
    transport = FakeTransport({
        "00164779": FakeResponse(json_error=True),
        "00126380": [TimeoutError("one"), TimeoutError("two"), TimeoutError("three"), TimeoutError("four")],
    })

    summary = _run_cli(output, targets=targets, transport=transport, retries=1)

    records = _records(output)
    assert [record["status"] for record in records] == ["INVALID_RESPONSE", "TRANSIENT_EXHAUSTED"]
    assert records[0]["reason"] == "invalid_json"
    assert records[1]["reason"] == "transport_TimeoutError"
    assert records[1]["http_attempts"] == 4
    assert all("acc_mt" not in record for record in records)
    assert summary["api_calls"] == 5


class FakeReadConnection:
    def __init__(self, rows):
        self.rows = rows
        self.statements = []
        self.closed = False

    def execute(self, sql, params=None):
        text = str(sql).lstrip().upper()
        assert text.startswith("SELECT"), sql
        assert "INSERT" not in text and "UPDATE" not in text and "DELETE" not in text
        self.statements.append(str(sql))
        return self

    def fetchall(self):
        return self.rows

    def close(self):
        self.closed = True


def test_cli_reads_targets_read_only_and_never_prints_keys(tmp_path):
    output = tmp_path / "checkpoint.jsonl"
    connection = FakeReadConnection([("005930", "삼성전자")])
    connect_kwargs = []

    def connect(**kwargs):
        connect_kwargs.append(kwargs)
        return connection

    transport = FakeTransport({
        "00126380": FakeResponse({"status": "000", "acc_mt": "12"}),
    })
    summary = _run_cli(
        output,
        targets=[],
        target_loader=lambda: resolver.targets(connect=connect),
        transport=transport,
        limit=1,
    )

    assert connect_kwargs == [{"readonly": True}]
    assert connection.closed is True
    assert len(connection.statements) == 1
    assert "LEFT JOIN stock_collection_config" in connection.statements[0]

    record = _records(output)[0]
    assert record["db_writes"] == 0
    assert record["read_only"] is True
    serialized = output.read_text() + json.dumps(summary, ensure_ascii=False)
    assert all(key not in serialized for key in FAKE_KEYS)


def test_cli_redacts_key_from_dart_error_message(tmp_path):
    output = tmp_path / "checkpoint.jsonl"
    transport = FakeTransport({
        "00126380": FakeResponse({
            "status": "999",
            "message": f"bad request {FAKE_KEYS[0]}",
        }),
    })

    _run_cli(
        output,
        targets=[{"stock_code": "005930", "stock_name": "삼성전자"}],
        transport=transport,
    )

    record = _records(output)[0]
    assert record["status"] == "DART_ERROR"
    assert FAKE_KEYS[0] not in output.read_text()
    assert "[REDACTED]" in record["message"]


def test_real_cli_help_entrypoint_runs_without_secrets(tmp_path):
    env = {key: value for key, value in os.environ.items() if not key.startswith("DART_API_KEY")}
    result = subprocess.run(
        [sys.executable, str(Path(resolver.__file__)), "--help"],
        cwd=tmp_path,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "--limit" in result.stdout
    assert "--offset" in result.stdout
    assert "--output" in result.stdout


def test_cli_refetches_legacy_saved_record_with_invalid_month(tmp_path):
    output = tmp_path / "checkpoint.jsonl"
    output.write_text(
        json.dumps({
            "stock_code": "005930",
            "stock_name": "삼성전자",
            "status": "SAVED",
            "acc_mt": "00",
            "corp_code": "00126380",
        }) + "\n",
        encoding="utf-8",
    )
    transport = FakeTransport({
        "00126380": FakeResponse({"status": "000", "acc_mt": "12"}),
    })

    summary = _run_cli(
        output,
        targets=[{"stock_code": "005930", "stock_name": "삼성전자"}],
        transport=transport,
    )

    assert transport.calls == ["00126380"]
    assert summary["already_checkpointed"] == 0
    assert summary["records_written"] == 1
    records = _records(output)
    assert records[-1]["status"] == "SAVED"
    assert records[-1]["acc_mt"] == "12"


def test_cli_next_offset_points_at_retryable_record(tmp_path):
    output = tmp_path / "checkpoint.jsonl"
    targets = [
        {"stock_code": "000660", "stock_name": "SK하이닉스"},
        {"stock_code": "005930", "stock_name": "삼성전자"},
    ]
    transport = FakeTransport({
        "00164779": FakeResponse(json_error=True),
        "00126380": [TimeoutError("one"), TimeoutError("two")],
    })

    summary = _run_cli(output, targets=targets, transport=transport, retries=0)

    assert [record["status"] for record in _records(output)] == [
        "INVALID_RESPONSE",
        "TRANSIENT_EXHAUSTED",
    ]
    assert summary["next_offset"] == 1

    retry_transport = FakeTransport({
        "00126380": FakeResponse({"status": "000", "acc_mt": "12"}),
    })
    second = _run_cli(
        output,
        targets=targets,
        transport=retry_transport,
        offset=summary["next_offset"],
    )

    assert retry_transport.calls == ["00126380"]
    assert second["records_written"] == 1
    assert _records(output)[-1]["acc_mt"] == "12"


def test_cli_append_separates_checkpoint_without_final_newline(tmp_path):
    output = tmp_path / "checkpoint.jsonl"
    output.write_text(json.dumps({
        "stock_code": "000660",
        "stock_name": "SK하이닉스",
        "status": "SAVED",
        "acc_mt": "06",
        "corp_code": "00164779",
    }), encoding="utf-8")
    transport = FakeTransport({
        "00126380": FakeResponse({"status": "000", "acc_mt": "12"}),
    })

    summary = _run_cli(
        output,
        targets=[{"stock_code": "005930", "stock_name": "삼성전자"}],
        transport=transport,
    )

    assert summary["records_written"] == 1
    assert [record["stock_code"] for record in _records(output)] == ["000660", "005930"]
    assert output.read_bytes().endswith(b"\n")


def test_real_cli_main_entrypoint_with_fixture_transport(tmp_path, monkeypatch, capsys):
    output = tmp_path / "checkpoint.jsonl"
    transport = FakeTransport({
        "00126380": FakeResponse({"status": "000", "acc_mt": "12"}),
    })

    class FakeCorpCodes:
        stock_code = [row["stock_code"] for row in CORP_ROWS]
        corp_name = [row["corp_name"] for row in CORP_ROWS]
        corp_code = [row["corp_code"] for row in CORP_ROWS]

    class FakeReader:
        def __init__(self, *args, **kwargs):
            self.corp_codes = FakeCorpCodes()

    monkeypatch.setattr(requests, "get", transport)
    monkeypatch.setattr(api_rate_limiter, "api_limiter", AllowLimiter())
    monkeypatch.setattr(dart_key_manager, "get_dart_api_keys", lambda: FAKE_KEYS)
    monkeypatch.setattr(dart_key_manager, "RotatingOpenDartReader", FakeReader)
    monkeypatch.setattr(
        db_compat,
        "connect_primary_db",
        lambda **kwargs: FakeReadConnection([("005930", "삼성전자")]),
    )
    monkeypatch.setattr(sys, "argv", [
        str(Path(resolver.__file__)),
        "--limit", "1",
        "--offset", "0",
        "--output", str(output),
        "--retries", "0",
    ])

    runpy.run_path(str(Path(resolver.__file__)), run_name="__main__")

    stdout = capsys.readouterr().out
    summary = json.loads(stdout.strip().splitlines()[-1])
    assert summary["records_written"] == 1
    assert summary["api_calls"] == 1
    assert transport.calls == ["00126380"]
    assert _records(output)[0]["acc_mt"] == "12"
    assert all(key not in stdout + output.read_text() for key in FAKE_KEYS)


def test_fully_checkpointed_slice_skips_key_and_corp_loading(tmp_path, monkeypatch):
    output = tmp_path / "checkpoint.jsonl"
    output.write_text(json.dumps({
        "stock_code": "005930",
        "stock_name": "삼성전자",
        "status": "SAVED",
        "acc_mt": "12",
        "corp_code": "00126380",
    }) + "\n", encoding="utf-8")
    transport = FakeTransport({})

    monkeypatch.setattr(
        resolver,
        "configured_keys",
        lambda: (_ for _ in ()).throw(AssertionError("keys must not load")),
    )

    summary = resolver.main(
        [
            "--limit", "1",
            "--offset", "0",
            "--output", str(output),
        ],
        target_loader=lambda: [{"stock_code": "005930", "stock_name": "삼성전자"}],
        corp_loader=lambda keys: (_ for _ in ()).throw(AssertionError("corp map must not load")),
        http_get=transport,
        limiter=AllowLimiter(),
        sleep=lambda _seconds: None,
        now=_now,
    )

    assert summary["records_written"] == 0
    assert summary["already_checkpointed"] == 1
    assert summary["api_calls"] == 0
    assert transport.calls == []
    assert len(_records(output)) == 1
