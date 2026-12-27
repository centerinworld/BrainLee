"""Scheduled wrapper for the NPS workplace monthly updater."""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta
from typing import Any

logger = logging.getLogger(__name__)

JOB_NAME = "NPS근무지업데이트"
RUNTIME_ROOT = "/Volumes/Realtek_NVME/stock_dashboard/runtime"
RUN_AT = (6, 20)
RUN_TIMEOUT_SECONDS = 7200
STOP_GRACE_SECONDS = 5


def _run_once(stop_event: Any | None = None) -> str | None:
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as output_file:
        process = subprocess.Popen(
            [sys.executable, "employment_monitor/update_nps_daily.py"],
            stdout=output_file,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            cwd=RUNTIME_ROOT,
        )
        started_at = time.monotonic()
        stopped = False
        timed_out = False

        def stop_process(signal: int) -> None:
            os.killpg(os.getpgid(process.pid), signal)

        while process.poll() is None:
            if stop_event is not None and stop_event.is_set():
                stopped = True
                stop_process(15)
                grace_deadline = time.monotonic() + STOP_GRACE_SECONDS
                while process.poll() is None and time.monotonic() < grace_deadline:
                    time.sleep(0.2)
                if process.poll() is None:
                    stop_process(9)
                break
            if time.monotonic() - started_at >= RUN_TIMEOUT_SECONDS:
                timed_out = True
                stop_process(15)
                grace_deadline = time.monotonic() + STOP_GRACE_SECONDS
                while process.poll() is None and time.monotonic() < grace_deadline:
                    time.sleep(min(1.0, max(0.0, grace_deadline - time.monotonic())))
                if process.poll() is None:
                    stop_process(9)
                break
            if stop_event is not None:
                stop_event.wait(1.0)
            else:
                time.sleep(1.0)

        process.wait()
        output_file.seek(0)
        output = output_file.read()
    tail = output[-500:]
    latest = re.findall(r"(?:현재 DB 최신 수집월|target_ym|수집월)[: ]+([0-9]{6})", output)
    inserted = re.findall(r"(?:총\s*)?([0-9,]+)건\s*(?:추가|inserted)|inserted(?:_rows)?\s*[:= ]\s*([0-9,]+)", output, re.IGNORECASE)
    if stopped:
        logger.info("[%s] 중지됨(returncode=%s, tail=%s)", JOB_NAME, process.returncode, tail)
        return "stopped"
    if timed_out:
        logger.error("[%s] 시간 초과(returncode=%s): %s", JOB_NAME, process.returncode, tail)
        raise RuntimeError(f"{JOB_NAME} 시간 초과(returncode={process.returncode}): {tail}")
    if process.returncode != 0:
        logger.error("[%s] 실패(returncode=%s): %s", JOB_NAME, process.returncode, tail)
        raise RuntimeError(f"{JOB_NAME} 실패(returncode={process.returncode}): {tail}")
    logger.info(
        "[%s] 완료: latest_ym=%s inserted_rows=%s",
        JOB_NAME,
        latest[-1] if latest else "unknown",
        next((part for match in inserted for part in match if part), "unknown").replace(",", ""),
    )
    return "completed"


def _seconds_until_run(now: datetime) -> float:
    target = now.replace(hour=RUN_AT[0], minute=RUN_AT[1], second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return max(0.0, (target - now).total_seconds())


def run_scheduler_loop(stop_event: Any) -> None:
    """Run once daily when explicitly enabled; remain idle by default."""
    while not stop_event.is_set():
        if os.environ.get("NPS_WORKPLACE_JOB_ENABLED") != "1":
            stop_event.wait(300)
            continue
        if stop_event.wait(_seconds_until_run(datetime.now())):
            return
        try:
            _run_once(stop_event)
        except Exception:
            logger.exception("[%s] scheduled run failed", JOB_NAME)

