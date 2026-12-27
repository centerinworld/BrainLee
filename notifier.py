"""
notifier.py — 텔레그램 알림 공유 모듈

사용법:
    from notifier import send, load_history, purge_old_keys

    load_history()            # 프로세스 시작 시 1회
    send("메시지")            # 즉시 발송
    send("메시지", key="k1") # 중복 방지 (동일 key 재발송 차단)
    purge_old_keys()          # 3일 이상 된 key 정리 (선택)
"""

from __future__ import annotations

import argparse
import json
import fcntl
import logging
import os
import sys
import threading
from datetime import date, timedelta

import requests

import config

logger = logging.getLogger(__name__)

# ── 상수 ──────────────────────────────────────────────────────
_BASE_DIR   = os.path.dirname(os.path.abspath(__file__))
_SENT_FILE  = os.path.join(_BASE_DIR, "telegram_sent.json")
_API_URL    = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage"

# ── 내부 상태 ──────────────────────────────────────────────────
_sent: set[str] = set()
_lock           = threading.Lock()


# ── 공개 API ──────────────────────────────────────────────────

def load_history() -> None:
    """프로세스 시작 시 1회 호출 — 이전 전송 이력 복원."""
    global _sent
    try:
        with open(_SENT_FILE) as f:
            _sent = set(json.load(f))
        logger.info(f"[Notifier] 전송 이력 {len(_sent)}건 로드")
    except FileNotFoundError:
        _sent = set()
    except Exception as e:
        logger.warning(f"[Notifier] 이력 로드 실패: {e}")
        _sent = set()


def import_status() -> dict:
    """Return dependency/import evidence without sending a message."""
    return {
        "ok": True,
        "sent": False,
        "status": "import_ok",
        "interpreter": sys.executable,
        "notifier_path": os.path.abspath(__file__),
        "message_ids": [],
        "error": None,
    }


def _redact(value: object, token: str) -> str:
    """Keep diagnostics useful without ever exposing the bot token."""
    text = str(value)
    if token:
        text = text.replace(token, "[REDACTED]")
    text = text.replace(_API_URL, "[REDACTED_TELEGRAM_URL]")
    return text[-500:]


def _receipt(
    status: str,
    *,
    ok: bool,
    sent: bool = False,
    key: str = "",
    message_ids: list[int] | None = None,
    error: str | None = None,
    http_status: int | None = None,
) -> dict:
    return {
        "ok": bool(ok),
        "sent": bool(sent),
        "status": status,
        "key": key,
        "message_ids": list(message_ids or []),
        "error": error,
        "http_status": http_status,
    }


def send_with_receipt(msg: str, key: str = "") -> dict:
    """Send a Telegram message and verify the API response receipt.

    ``ok`` is the delivery contract: true for a verified send or a deduplicated
    retry. ``sent`` is true only when at least one chunk was accepted by the
    Telegram API in this call. Callers that require a live delivery must check
    both fields and may inspect ``message_ids`` as the receipt readback.
    """
    tok = config.TELEGRAM_BOT_TOKEN
    cid = config.TELEGRAM_CHAT_ID
    if not tok or not cid:
        logger.warning("[Notifier] BOT_TOKEN / CHAT_ID 미설정")
        return _receipt(
            "config_missing",
            ok=False,
            key=key,
            error="TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is not configured",
        )

    with _lock:
        if key:
            # 다른 프로세스(스케줄러 하위 스크립트 등)가 남긴 이력도 중복 판단에 반영한다.
            _sent.update(_read_sent_file())
        if key and key in _sent:
            logger.debug(f"[Notifier] 중복 스킵: {key}")
            return _receipt("deduplicated", ok=True, key=key)

    message_ids: list[int] = []
    try:
        chunks = [msg[i:i + 4000] for i in range(0, len(msg), 4000)] or [""]
        for chunk in chunks:
            r = requests.post(
                _API_URL,
                json={"chat_id": cid, "text": chunk, "parse_mode": "HTML", "disable_web_page_preview": True},
                timeout=10,
            )
            # 트레이스백의 '<module>' 같은 꺾쇠가 섞이면 HTML 파싱 400으로 알림이 통째로 유실된다.
            # 이 경우에만 서식 없이 평문으로 한 번 더 보낸다.
            if getattr(r, "status_code", None) == 400 and "can't parse entities" in str(getattr(r, "text", "")):
                logger.warning("[Notifier] HTML 파싱 400 → 평문 재전송")
                r = requests.post(
                    _API_URL,
                    json={"chat_id": cid, "text": chunk, "disable_web_page_preview": True},
                    timeout=10,
                )
            try:
                payload = r.json()
            except ValueError:
                payload = {}
            if not isinstance(payload, dict):
                payload = {}
            result = payload.get("result") if isinstance(payload, dict) else None
            result = result if isinstance(result, dict) else {}
            message_id = result.get("message_id")
            text_matches = result.get("text", chunk) == chunk
            if not r.ok or not payload.get("ok") or message_id is None or not text_matches:
                description = payload.get("description") if isinstance(payload, dict) else None
                detail = description or (r.text if hasattr(r, "text") else "invalid Telegram response")
                error = _redact(detail, tok)
                logger.warning(f"[Notifier] 전송/영수증 실패 {getattr(r, 'status_code', '?')}: {error}")
                return _receipt(
                    "receipt_invalid" if getattr(r, "ok", False) else "http_error",
                    ok=False,
                    sent=bool(message_ids),
                    key=key,
                    message_ids=message_ids,
                    error=error,
                    http_status=getattr(r, "status_code", None),
                )
            message_ids.append(int(message_id))
    except Exception as e:
        error = _redact(f"{type(e).__name__}: {e}", tok)
        logger.error(f"[Notifier] 오류: {error}")
        return _receipt(
            "exception",
            ok=False,
            sent=bool(message_ids),
            key=key,
            message_ids=message_ids,
            error=error,
        )

    logger.info(f"[Notifier] ✅ {msg[:60].rstrip()}")
    if key:
        with _lock:
            _sent.add(key)
        _persist()
    return _receipt("sent", ok=True, sent=True, key=key, message_ids=message_ids)


def send(msg: str, key: str = "") -> bool:
    """
    텔레그램 HTML 메시지 발송.

    key가 지정되면 동일 key의 중복 발송을 차단한다.
    반환: True=발송, False=중복스킵 또는 오류
    """
    receipt = send_with_receipt(msg, key)
    return bool(receipt["ok"] and receipt["sent"])


def purge_old_keys(days: int = 3) -> None:
    """days일 이상 된 dedup key 제거 (파일 무한 증가 방지)."""
    cutoff = (date.today() - timedelta(days=days)).strftime("%Y-%m-%d")
    with _lock:
        before = len(_sent)
        _sent.update(_read_sent_file())
        before = len(_sent)
        stale = {k for k in _sent if "_20" in k and k.split("_")[-1] < cutoff}
        _sent.difference_update(stale)
        removed = before - len(_sent)
    if removed:
        _persist(drop=stale)
        logger.info(f"[Notifier] 오래된 key {removed}건 정리")


# ── 내부 헬퍼 ─────────────────────────────────────────────────

def _read_sent_file() -> set[str]:
    try:
        with open(_SENT_FILE) as f:
            return set(json.load(f))
    except FileNotFoundError:
        return set()
    except Exception as e:
        logger.warning(f"[Notifier] 이력 읽기 실패: {e}")
        return set()


def _persist(drop: set[str] | None = None) -> None:
    """파일의 기존 키와 합쳐 원자적으로 저장한다.

    2026-12-03: 이력을 읽지 않은 하위 프로세스가 파일을 자기 키 하나로 덮어써
    다른 알림의 중복 차단이 모두 풀리고 같은 실패 알림이 반복 발송됐다.
    """
    try:
        with _lock, open(_SENT_FILE + ".lock", "w") as lock_file:
            fcntl.flock(lock_file, fcntl.LOCK_EX)
            data = (_read_sent_file() | _sent) - (drop or set())
            tmp = f"{_SENT_FILE}.{os.getpid()}.tmp"
            with open(tmp, "w") as f:
                json.dump(sorted(data), f)
            os.replace(tmp, _SENT_FILE)
    except Exception as e:
        logger.warning(f"[Notifier] 이력 저장 실패: {e}")


def _cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Send one Telegram message with a receipt")
    parser.add_argument("--stdin", action="store_true", help="read the message body from stdin")
    parser.add_argument("--message", default="", help="message body when --stdin is not used")
    parser.add_argument("--key", default="", help="optional idempotency key")
    parser.add_argument("--import-check", action="store_true", help="verify imports without sending")
    args = parser.parse_args(argv)

    if args.import_check:
        receipt = import_status()
    else:
        message = sys.stdin.read() if args.stdin else args.message
        if not message:
            receipt = _receipt("message_missing", ok=False, key=args.key,
                               error="message body is empty")
        else:
            receipt = send_with_receipt(message, args.key)
    print(json.dumps(receipt, ensure_ascii=False))
    return 0 if receipt["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(_cli())
