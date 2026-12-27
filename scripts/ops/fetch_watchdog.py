#!/usr/bin/env python3
"""Fetch progress watchdog (2026-12-24: a runner died after file 1 and nobody noticed for 55 minutes).
usage: fetch_watchdog.py OUT_DIR [--pid-file F] [--stale-min 10] [--alert-file F]
Exit 0 ok/finished, 2 stalled or dead before completion. Reads request_*/progress.json only (no network)."""
import argparse, glob, json, os, sys, time

def check(out_dir, pid_file=None, stale_min=10, now=None, expect_files=None):
    now = now or time.time()
    prog = sorted(glob.glob(os.path.join(out_dir, "request_*", "progress.json")))
    if not prog:
        return 2, "no progress files yet"
    done = 0; newest = 0; st020 = False; running = False; complete = 0
    for p in prog:
        d = json.load(open(p))
        done += int(d.get("requests_completed", 0)); newest = max(newest, os.path.getmtime(p))
        st020 |= bool(d.get("status_020")); running |= d.get("status") == "RUNNING"; complete += d.get("status") == "COMPLETE"
    alive = None
    if pid_file and os.path.exists(pid_file):
        try:
            os.kill(int(open(pid_file).read().strip()), 0); alive = True
        except Exception:
            alive = False
    age = (now - newest) / 60
    msg = f"requests_completed={done} files={len(prog)} complete={complete} newest_progress_age_min={age:.1f} status_020={st020} pid_alive={alive}"
    if st020:
        return 0, "STATUS_020 stop (expected): " + msg
    if running and age > stale_min:
        return 2, "STALLED: " + msg
    total = expect_files or len(prog)
    if alive is False and complete < total:
        return 2, f"RUNNER DEAD with unfinished files ({complete}/{total} complete): " + msg
    if complete >= total:
        return 0, "all files complete: " + msg
    return 0, "ok: " + msg

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("out_dir"); ap.add_argument("--pid-file"); ap.add_argument("--stale-min", type=float, default=10); ap.add_argument("--alert-file"); ap.add_argument("--expect-files", type=int)
    a = ap.parse_args(); rc, msg = check(a.out_dir, a.pid_file, a.stale_min, expect_files=a.expect_files)
    print(msg)
    if rc and a.alert_file:
        open(a.alert_file, "a").write(time.strftime("%F %T ") + msg + "\n")
    sys.exit(rc)
