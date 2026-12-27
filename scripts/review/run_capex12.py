"""CAPEX12 bounded fetch, recomputation, candidate gating, and artifacts."""
from __future__ import annotations

import collections
import gzip
import hashlib
import io
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
# config.py requires the collector key at import time; load the runtime env
# before importing the DB/extractor modules, without printing credentials.
_env_file = Path("/Volumes/Realtek_NVME/stock_dashboard/runtime/.env")
if _env_file.exists():
    for _line in _env_file.read_text(errors="ignore").splitlines():
        if _line and not _line.lstrip().startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))
from db_compat import connect_primary_db
import fin_norm
import fin_truth

BASE = Path("/Volumes/Realtek_NVME/stock_dashboard/runtime/research_outputs/plan_20261120")
OUT = BASE / "CAPEX12"
INPUT = BASE / "CAPEX12_input.json"
CAPEX11 = BASE / "CAPEX11"
SOURCE_RAW = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt")
RAW = OUT / "data_raw/dart_fnltt"
FETCH_DIR = OUT / "dart_fetch_20261125"
AS_OF = "2026-11-25"


def load_dotenv():
    p = Path("/Volumes/Realtek_NVME/stock_dashboard/runtime/.env")
    if not p.exists():
        return
    for line in p.read_text(errors="ignore").splitlines():
        if not line or line.lstrip().startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def raw_path(code, year, quarter, fs):
    by, bq = fin_norm.dart_key_for_fiscal(str(code), int(year), int(quarter))
    return RAW / str(code) / f"{by}_{bq}_{fs}.json.gz"


def link_existing_raw(rows):
    RAW.mkdir(parents=True, exist_ok=True)
    for code in {str(r["stock_code"]) for r in rows}:
        src = SOURCE_RAW / code
        dst = RAW / code
        if not src.exists():
            continue
        if dst.is_symlink():
            dst.unlink()
        dst.mkdir(parents=True, exist_ok=True)
        for f in src.glob("*.json.gz"):
            target = dst / f.name
            if not target.exists():
                target.symlink_to(f)


def save_raw(code, year, quarter, fs, rows):
    p = raw_path(code, year, quarter, fs)
    if p.exists():
        return p
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(gzip.compress(json.dumps(rows, ensure_ascii=False).encode()))
    return p


def fetch_missing(rows):
    """Reuse CAPEX11 responses and fetch only remaining keys (<=200 calls)."""
    FETCH_DIR.mkdir(parents=True, exist_ok=True)
    prior = json.loads((CAPEX11 / "dart_fetch_manifest.json").read_text())
    prior_by = {(x.get("stock_code"), x.get("year"), x.get("quarter"), x.get("report_type")): x for x in prior.get("responses", [])}
    needed = set()
    for r in rows:
        code, year, quarter, fs = r["stock_code"], int(r["year"]), int(r["quarter"]), r["report_type"]
        needed.add((code, year, quarter, fs))
        # q3m and D-6 recomputation need the preceding YTD filing as well.
        if quarter in (2, 3):
            needed.add((code, year, quarter - 1, fs))
        elif quarter == 4:
            needed.add((code, year, 3, fs))
            needed.add((code, year, 0, fs))
    missing = [k for k in sorted(needed) if not raw_path(*k).exists()]
    # CAPEX11 response files are evidence and are promoted to canonical raw files.
    for k, item in prior_by.items():
        if k not in needed:
            continue
        if item.get("status") == "000" and not raw_path(*k).exists():
            payload = json.loads(Path(item["response_path"]).read_text())
            save_raw(*k, payload.get("list", []))
    missing = [k for k in missing if not raw_path(*k).exists()]
    load_dotenv()
    key = next((os.environ.get(k) for k in ("DART_API_KEY", "DART_API_KEY2", "DART_API_KEY3", "DART_API_KEY4") if os.environ.get(k)), None)
    manifest = {"calls": 0, "target_count": len(missing), "responses": [], "reused_capex11": len(prior_by)}
    if missing:
        if not key:
            raise RuntimeError("DART_API_KEY missing for remaining CAPEX12 keys")
        resp = requests.get("https://opendart.fss.or.kr/api/corpCode.xml", params={"crtfc_key": key}, timeout=60)
        resp.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(resp.content)) as z:
            root = ET.fromstring(z.read("CORPCODE.xml"))
        corp = {(x.findtext("stock_code") or "").strip(): (x.findtext("corp_code") or "").strip() for x in root.findall("list")}
        manifest["calls"] = 1
        report_code = {0: "11011", 1: "11013", 2: "11012", 3: "11014", 4: "11011"}
        for code, year, quarter, fs in sorted(missing)[:199]:
            cc = corp.get(str(code))
            if not cc:
                manifest["responses"].append({"stock_code": code, "year": year, "quarter": quarter, "report_type": fs, "status": "CORP_CODE_MISSING"})
                continue
            payload = requests.get("https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json", params={"crtfc_key": key, "corp_code": cc, "bsns_year": str(year), "reprt_code": report_code[quarter], "fs_div": fs}, timeout=60).json()
            manifest["calls"] += 1
            path = FETCH_DIR / f"{code}_{year}_{quarter}_{fs}.json"
            path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
            status = str(payload.get("status", ""))
            rec = {"stock_code": code, "year": year, "quarter": quarter, "report_type": fs, "corp_code": cc, "status": status, "response_path": str(path)}
            manifest["responses"].append(rec)
            if status == "000":
                save_raw(code, year, quarter, fs, payload.get("list", []))
                if quarter == 4 and not raw_path(code, year, 0, fs).exists():
                    save_raw(code, year, 0, fs, payload.get("list", []))
            if status == "020":
                break
    (OUT / "dart_fetch_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    return manifest


def close(a, b):
    return a is not None and b is not None and abs(float(a) - float(b)) <= max(2_000_000.0, abs(float(b)) * 0.005)


def ext_gate(before, after, fg, nv):
    comps = []
    for name, value, tol in (("fnguide_value", fg, 1_000_000.0), ("naver_value", nv, 50_000_000.0)):
        if value is None:
            continue
        if abs(float(after) - float(value)) > tol:
            return False, comps
        if before is not None and abs(float(after) - float(value)) >= abs(float(before) - float(value)):
            return False, comps
        comps.append(name)
    return True, comps


def fin_value(r):
    q = int(r["quarter"])
    kind = "annual" if q == 0 else ("derived_q4" if q == 4 else "q3m")
    return fin_truth.expected_krw(r["stock_code"], r["year"], q, r["report_type"], "capex", kind)


def diagnose_recompute(r):
    """Explain a None result using extractor-level evidence, not a guess."""
    code, year, q, fs = r["stock_code"], int(r["year"]), int(r["quarter"]), r["report_type"]
    periods = [0, 3] if q == 4 else ([q, q - 1] if q in (2, 3) else [q])
    out = []
    for p in periods:
        by, bq = fin_norm.dart_key_for_fiscal(str(code), year, p)
        path = RAW / str(code) / f"{by}_{bq}_{fs}.json.gz"
        if not path.exists():
            out.append(f"missing_period_file:q{p}")
            continue
        rows = json.loads(gzip.decompress(path.read_bytes()))
        hit = fin_truth.select_cf_total(rows, "capex")
        if hit is None:
            cf = [x for x in rows if x.get("sj_div") in (None, "CF") and x.get("thstrm_amount") not in (None, "")]
            labels = [str(x.get("account_nm") or "") for x in cf if "취득" in str(x.get("account_nm") or "") or "증가" in str(x.get("account_nm") or "")]
            out.append("no_capex_account:" + (";".join(labels[:4]) or "no_purchase_labels"))
        else:
            out.append(f"period_ok:{p}")
    if fin_truth.source_currency(code, year, 0 if q in (0, 4) else q, fs) is None:
        out.append("missing_currency")
    return out


def main():
    input_doc = json.loads(INPUT.read_text())
    rows = input_doc["groups"]["raw_exists_extractor_failed"] + input_doc["groups"]["raw_file_absent"]
    OUT.mkdir(parents=True, exist_ok=True)
    link_existing_raw(rows)
    manifest = fetch_missing(rows)
    # fin_norm is intentionally pointed at the task-scoped raw tree, which contains
    # symlinks for existing files and normalized payloads for fetched status-000 files.
    fin_norm.RAW_DART = RAW
    fin_truth.fin_norm.RAW_DART = RAW
    fetch_by = {(x.get("stock_code"), x.get("year"), x.get("quarter"), x.get("report_type")): x for x in manifest.get("responses", [])}
    conn = connect_primary_db(readonly=True, timeout=900)
    candidates, details = [], []
    counts = collections.Counter()
    try:
        for r in rows:
            code, year, q, fs = r["stock_code"], int(r["year"]), int(r["quarter"]), r["report_type"]
            field = r["field"]
            dbrows = conn.execute("SELECT id, capex, capex_q FROM cash_flow_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s", (code, year, q, fs)).fetchall()
            vf = conn.execute("SELECT fnguide_value, naver_value FROM financial_field_verification WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND field='capex' ORDER BY verified_at DESC NULLS LAST LIMIT 1", (code, year, q, fs)).fetchone()
            before = dbrows[0][2 if field == "capex_q" else 1] if len(dbrows) == 1 else None
            fg, nv = (vf[0], vf[1]) if vf else (None, None)
            key = (code, year, q, fs)
            path = raw_path(*key)
            fetch = fetch_by.get(key)
            try:
                after = fin_value(r) if path.exists() else None
            except Exception as e:
                after = None
                counts["exception_recompute"] += 1
                r = dict(r); r["recompute_error"] = repr(e)
            d = {"key": {"stock_code": code, "year": year, "quarter": q, "report_type": fs, "field": field}, "before": before, "after": after, "fnguide_value": fg, "naver_value": nv, "raw_path": str(path), "fetch": fetch, "ledger_rows": [list(x) for x in dbrows]}
            if not path.exists():
                counts["raw_absent_after_fetch"] += 1
                d["status"] = "DART_013_NO_DATA" if fetch and fetch.get("status") == "013" else "DART_RAW_MISSING_AFTER_BOUNDED_FETCH"
                if fetch and fetch.get("response_path"): d["raw_response_path"] = fetch["response_path"]
                details.append(d); continue
            if after is None:
                d["recompute_diagnosis"] = diagnose_recompute(r)
                for reason in d["recompute_diagnosis"]:
                    counts["reason:" + reason.split(":", 1)[0]] += 1
                counts["recompute_failed"] += 1; details.append(d); continue
            if len(dbrows) != 1:
                counts["ledger_not_unique"] += 1; details.append(d); continue
            if close(before, after): counts["raw_matches_ledger"] += 1
            else: counts["raw_differs_ledger"] += 1
            ok, comparable = ext_gate(before, after, fg, nv)
            d["comparable_external"] = comparable
            if not comparable: counts["no_comparable_external"] += 1
            if not ok: counts["external_gate_failed"] += 1
            fx = str(code).startswith(("900", "950"))
            d["fx_filer"] = fx
            fx_ok = (not fx) or (fg is not None and abs(float(after) - float(fg)) <= 1_000_000)
            if fx and not fx_ok: counts["fx_fnguide_mismatch_or_missing"] += 1
            if close(before, after) or not ok or not comparable or not fx_ok:
                details.append(d); continue
            c = {"table": "cash_flow_data", "row_id": int(dbrows[0][0]), "field": field, "before": before, "after": float(after), "source": f"DART fin_truth {('annual' if q == 0 else 'derived_q4' if q == 4 else 'q3m')}; external={comparable}; raw={path}", "as_of": AS_OF, "stock_code": code, "year": year, "quarter": q, "report_type": fs, "op": "UPDATE", "verdict": "DART_EXACT_EXTERNAL_AFTER", "rcept_no": None, "evidence_paths": [str(path)], "evidence": {"raw_path": str(path), "fnguide_value": fg, "naver_value": nv, "comparable_external": comparable, "policy": "positive outflow; PP&E + rental/lease asset acquisitions; excludes intangibles/ROU; Q4 D-6; q1-q3 *_q 3-month; OFS separate-only"}, "fnguide_value": fg, "naver_value": nv}
            try:
                raw = json.loads(gzip.decompress(path.read_bytes()))
                c["rcept_no"] = next((x.get("rcept_no") for x in raw if x.get("rcept_no")), None)
            except Exception: pass
            candidates.append(c); details.append(d); counts["candidate"] += 1
    finally:
        conn.close()
    candidate_hash = hashlib.sha256(json.dumps(candidates, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
    (OUT / "apply_cell_fixes_capex12.json").write_text(json.dumps({"summary": {"candidate_count": len(candidates), "candidate_hash": candidate_hash, "schema": "apply_cell_fixes.py", "db_writes": 0}, "candidates": candidates}, ensure_ascii=False, indent=2) + "\n")
    cand_keys = {(c["stock_code"], c["year"], c["quarter"], c["report_type"], c["field"]) for c in candidates}
    exc, unver = [], []
    for d in details:
        k = (*[d["key"][x] for x in ("stock_code", "year", "quarter", "report_type")], d["key"]["field"])
        if d.get("status"):
            ev = {"raw_path": d["raw_path"]}
            if d.get("raw_response_path"): ev["raw_response_path"] = d["raw_response_path"]
            unver.append({**d["key"], "reason_code": d["status"], "reason": "DART status 013 means the filing has no available data; other bounded-fetch failures remain explicitly unresolved.", "evidence": ev})
        elif k not in cand_keys:
            exc.append({**d["key"], "reason_code": "CAPEX12_GATE_NOT_MET", "reason": "DART recomputation was available but the ledger/external/uniqueness gates did not authorize a write.", "evidence": d})
    (OUT / "explained_exceptions_input.json").write_text(json.dumps({"schema": "explained_exception_input_v1", "count": len(exc), "rows": exc}, ensure_ascii=False, indent=2) + "\n")
    (OUT / "unverifiable_input.json").write_text(json.dumps({"schema": "unverifiable_input_v1", "count": len(unver), "rows": unver}, ensure_ascii=False, indent=2) + "\n")
    (OUT / "capex12_audit.json").write_text(json.dumps({"input_count": len(rows), "counts": dict(counts), "candidate_count": len(candidates), "candidate_hash": candidate_hash, "fetch": manifest, "details": details}, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"input_count": len(rows), "counts": dict(counts), "candidate_count": len(candidates), "candidate_hash": candidate_hash, "fetch_calls": manifest.get("calls")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
