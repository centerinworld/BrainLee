import json, os, subprocess, sys, time, tempfile, importlib.util
ROOT = "/Volumes/Realtek_NVME/stock_dashboard/runtime"
spec = importlib.util.spec_from_file_location("wd", f"{ROOT}/scripts/ops/fetch_watchdog.py"); wd = importlib.util.module_from_spec(spec); spec.loader.exec_module(wd)

def _prog(d, name, status, done, age_min=0):
    os.makedirs(f"{d}/{name}", exist_ok=True); p = f"{d}/{name}/progress.json"
    json.dump({"status": status, "requests_completed": done, "status_020": False}, open(p, "w"))
    t = time.time() - age_min * 60; os.utime(p, (t, t))

def test_stalled_running_detected():
    with tempfile.TemporaryDirectory() as d:
        _prog(d, "request_001", "RUNNING", 50, age_min=30)
        rc, msg = wd.check(d, None, 10); assert rc == 2 and "STALLED" in msg

def test_fresh_running_ok():
    with tempfile.TemporaryDirectory() as d:
        _prog(d, "request_001", "RUNNING", 50, age_min=1)
        assert wd.check(d, None, 10)[0] == 0

def test_dead_runner_after_first_file_detected():
    # the 12-24 incident: file 1 COMPLETE, runner process gone, 10 files never started
    with tempfile.TemporaryDirectory() as d:
        _prog(d, "request_001", "COMPLETE", 1300, age_min=40)
        open(f"{d}/pid", "w").write("999999")
        rc, msg = wd.check(d, f"{d}/pid", 10, expect_files=11)
        assert rc == 2 and "DEAD" in msg and "1/11" in msg

def test_all_complete_ok():
    with tempfile.TemporaryDirectory() as d:
        for i in (1, 2): _prog(d, f"request_00{i}", "COMPLETE", 1300, age_min=40)
        open(f"{d}/pid", "w").write("999999")
        assert wd.check(d, f"{d}/pid", 10, expect_files=2)[0] == 0

def test_zsh_reserved_status_flagged():
    with tempfile.TemporaryDirectory() as d:
        r = f"{d}/r.sh"; open(r, "w").write("#!/bin/zsh\nread -r after status x <<EOF\n1 a 0\nEOF\n")
        m = f"{d}/m.csv"; open(m, "w").write("reprt_code,key_slot,corp_code,stock_code,request_year,request_quarter,api_call_key,request_id\n11013,DART_API_KEY3_OR_KEY4,1,000001,2023,1,a,b\n" * 1)
        out = subprocess.run(["zsh", f"{ROOT}/scripts/ops/runner_preflight.sh", r, m], capture_output=True, text=True)
        assert out.returncode != 0 and "reserved" in out.stdout
