#!/bin/zsh
# Foreground supervisor for launchd. If either server exits, stop both and let
# launchd restart this script.
set -euo pipefail

PROJECT_ROOT="/Volumes/Realtek_NVME/stock_dashboard/runtime"
PG_BOOTSTRAP="$PROJECT_ROOT/runtime_pg_bootstrap"
BACKEND_PORT=8000
FRONTEND_PORT=5173
LOG_DIR="$PROJECT_ROOT/logs"
BACKEND_LOG="$LOG_DIR/backend.launchd.log"
FRONTEND_LOG="$LOG_DIR/frontend.launchd.log"
PEAK_LOG="$LOG_DIR/peak_monitor.launchd.log"
PG_DATA_DIR="/Volumes/Realtek_NVME/stock_dashboard/postgresql16/data"
PG_LOG="/Volumes/Realtek_NVME/stock_dashboard/postgresql16/logs/postgresql.log"
PG_CTL="/opt/homebrew/opt/postgresql@16/bin/pg_ctl"

mkdir -p "$LOG_DIR"

# Every Python process launched by this service (backend, monitors, scheduled
# collectors) routes only the canonical stock.db path to PostgreSQL. Separate
# application databases such as employment.db and hs_trade_lab.db stay SQLite.
export PYTHONPATH="$PG_BOOTSTRAP${PYTHONPATH:+:$PYTHONPATH}"
# Approved fail-closed guard for all backend/scheduler FnGuide callers.
export FNGUIDE_WRITE_GATE=1

cleanup() {
  trap - INT TERM EXIT
  [ -n "${BACKEND_PID:-}" ] && kill -TERM "$BACKEND_PID" 2>/dev/null || true
  [ -n "${FRONTEND_PID:-}" ] && kill -TERM "$FRONTEND_PID" 2>/dev/null || true
  [ -n "${PEAK_PID:-}" ] && kill -TERM "$PEAK_PID" 2>/dev/null || true
  # Do not call stop.sh here. During launchd reload the old supervisor can
  # otherwise kill the replacement supervisor after it has already started.
}

trap cleanup INT TERM EXIT

"$PROJECT_ROOT/stop.sh" --processes-only

cd "$PROJECT_ROOT"
# Give the system LaunchDaemon time to start first. If it is unavailable after
# login, start the same external cluster as the desktop user so the dashboard
# does not remain in a permanent restart loop after a reboot.
for _ in {1..8}; do
  "$PROJECT_ROOT/venv/bin/python" "$PROJECT_ROOT/scripts/check_postgres_ready.py" \
    >> "$BACKEND_LOG" 2>&1 && break
  sleep 2
done
if ! "$PROJECT_ROOT/venv/bin/python" "$PROJECT_ROOT/scripts/check_postgres_ready.py" \
    >> "$BACKEND_LOG" 2>&1; then
  mkdir -p "${PG_LOG:h}"
  if ! "$PG_CTL" -D "$PG_DATA_DIR" status >/dev/null 2>&1; then
    "$PG_CTL" -D "$PG_DATA_DIR" -l "$PG_LOG" start -w -t 60 >> "$BACKEND_LOG" 2>&1
  fi
fi
for _ in {1..90}; do
  "$PROJECT_ROOT/venv/bin/python" "$PROJECT_ROOT/scripts/check_postgres_ready.py" \
    >> "$BACKEND_LOG" 2>&1 && break
  sleep 2
done
"$PROJECT_ROOT/venv/bin/python" "$PROJECT_ROOT/scripts/check_postgres_ready.py" \
  >> "$BACKEND_LOG" 2>&1

# 50MB 초과 시 기존 로그 교체 (rotate)
if [ -f "$BACKEND_LOG" ] && [ "$(stat -f%z "$BACKEND_LOG" 2>/dev/null || echo 0)" -gt 52428800 ]; then
  mv "$BACKEND_LOG" "${BACKEND_LOG%.log}.1.log"
fi
"$PROJECT_ROOT/venv/bin/uvicorn" main:app \
  --host 127.0.0.1 \
  --port "$BACKEND_PORT" \
  --workers 1 \
  --log-level warning \
  --no-access-log \
  >> "$BACKEND_LOG" 2>&1 &
BACKEND_PID=$!
echo "$BACKEND_PID" > "$LOG_DIR/backend.pid"

for _ in {1..40}; do
  curl -fsS "http://127.0.0.1:${BACKEND_PORT}/docs" >/dev/null 2>&1 && break
  sleep 1
done
curl -fsS "http://127.0.0.1:${BACKEND_PORT}/docs" >/dev/null 2>&1

cd "$PROJECT_ROOT/frontend"
rm -rf dist
npm run build >> "$FRONTEND_LOG" 2>&1
npm run preview \
  >> "$FRONTEND_LOG" 2>&1 &
FRONTEND_PID=$!
echo "$FRONTEND_PID" > "$LOG_DIR/frontend.pid"

for _ in {1..40}; do
  curl -fsS "http://127.0.0.1:${FRONTEND_PORT}/" >/dev/null 2>&1 && break
  sleep 1
done
curl -fsS "http://127.0.0.1:${FRONTEND_PORT}/" >/dev/null 2>&1

start_peak_monitor() {
  cd "$PROJECT_ROOT"
  "$PROJECT_ROOT/venv/bin/python" peak_monitor.py \
    >> "$PEAK_LOG" 2>&1 &
  PEAK_PID=$!
  # peak_monitor.py가 자체적으로 pid 파일을 관리하므로 여기서 쓰지 않음
  # (serve_foreground.sh가 먼저 쓰면 peak_monitor가 자기 자신을 중복으로 감지)
}

start_peak_monitor

while true; do
  if ! kill -0 "$BACKEND_PID" 2>/dev/null; then
    echo "[stock-dashboard] backend exited; restarting supervisor"
    exit 1
  fi
  if ! kill -0 "$FRONTEND_PID" 2>/dev/null; then
    echo "[stock-dashboard] frontend exited; restarting supervisor"
    exit 1
  fi
  if ! kill -0 "$PEAK_PID" 2>/dev/null; then
    echo "[stock-dashboard] peak monitor exited; restarting it"
    # 백엔드/프론트엔드는 그대로 두고 peak_monitor만 재시작
    pkill -f "python peak_monitor.py" 2>/dev/null || true
    rm -f "$LOG_DIR/peak_monitor.pid"
    sleep 2
    start_peak_monitor
  fi
  sleep 5
done
