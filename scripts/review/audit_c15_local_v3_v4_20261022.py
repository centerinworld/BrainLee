#!/usr/bin/env python3
"""Read-only C15 local-source inventory and v3/v4 parser comparison."""
from __future__ import annotations

import importlib.util
import json
import re
import sys
import zipfile
import argparse
import hashlib
import subprocess
from types import SimpleNamespace
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT.parent / "data_raw" / "dart_doc"
OUT = ROOT / "research_outputs" / "backlog_c15_local_v3_v4_compare_20261023.json"
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402
from collectors.dart_backlog_collector import _decode_dart_bytes, _extract_backlog_raw  # noqa: E402


def _load_old_parser(git_ref: str):
    source = subprocess.check_output(
        ["git", "show", f"{git_ref}:collectors/dart_backlog_collector.py"], cwd=ROOT, text=True
    )
    path = ROOT / ".tmp_backlog_v3_for_audit.py"
    path.write_text(source, encoding="utf-8")
    try:
        spec = importlib.util.spec_from_file_location("backlog_v3_audit", path)
        module = importlib.util.module_from_spec(spec)
        assert spec.loader
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        path.unlink(missing_ok=True)


def _old_parser_source(git_ref: str) -> tuple[str, str]:
    source = subprocess.check_output(
        ["git", "show", f"{git_ref}:collectors/dart_backlog_collector.py"], cwd=ROOT, text=True
    )
    return source, hashlib.sha256(source.encode()).hexdigest()


def _separate_process_self_check(git_ref: str, sample_text: str) -> dict:
    """Prove the baseline parser is executed in a fresh interpreter."""
    source, source_sha256 = _old_parser_source(git_ref)
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix="_old_backlog.py", encoding="utf-8", delete=False) as f:
        f.write(source)
        old_path = f.name
    code = (
        "import importlib.util,json,pathlib,sys; "
        "p=pathlib.Path(sys.argv[1]); "
        "s=importlib.util.spec_from_file_location('isolated_old_backlog',p); "
        "m=importlib.util.module_from_spec(s); sys.modules['isolated_old_backlog']=m; s.loader.exec_module(m); "
        "v=m._extract_backlog_raw(sys.stdin.read()); "
        "print(json.dumps({'module_file':str(pathlib.Path(m.__file__).resolve()),'amount_krw':v.backlog_amount_krw,'confidence':v.backlog_confidence}))"
    )
    try:
        proc = subprocess.run([sys.executable, "-c", code, old_path], input=sample_text, text=True, capture_output=True, check=True, cwd=ROOT)
        old_result = json.loads(proc.stdout)
    finally:
        Path(old_path).unlink(missing_ok=True)
    current = _extract_backlog_raw(sample_text)
    if old_result["amount_krw"] != 19_103_000_000 or current.backlog_amount_krw == 5_190_650_000:
        raise AssertionError({"old": old_result, "current": current.__dict__})
    return {"git_ref": git_ref, "source_sha256": source_sha256, "module_file": old_result["module_file"], "old_amount_krw": old_result["amount_krw"], "new_amount_krw": current.backlog_amount_krw, "separate_process": True}


def _start_old_worker(git_ref: str):
    source, _ = _old_parser_source(git_ref)
    import tempfile
    f = tempfile.NamedTemporaryFile("w", suffix="_old_backlog.py", encoding="utf-8", delete=False)
    f.write(source); f.close()
    code = (
        "import importlib.util,json,pathlib,sys; "
        "p=pathlib.Path(sys.argv[1]); s=importlib.util.spec_from_file_location('isolated_old_backlog',p); "
        "m=importlib.util.module_from_spec(s); sys.modules['isolated_old_backlog']=m; s.loader.exec_module(m); "
        "\nfor line in sys.stdin:\n"
        "  t=json.loads(line); v=m._extract_backlog_raw(t); "
        "  print(json.dumps({'backlog_amount_krw':v.backlog_amount_krw,'backlog_confidence':v.backlog_confidence,'source_excerpt':v.source_excerpt or ''}), flush=True)"
    )
    proc = subprocess.Popen([sys.executable, "-u", "-c", code, f.name], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, cwd=ROOT)
    return proc, Path(f.name)


def _doc_text(path: Path) -> str:
    chunks = []
    with zipfile.ZipFile(path) as zf:
        for name in sorted(zf.namelist()):
            raw = zf.read(name)
            text = _decode_dart_bytes(raw)
            text = re.sub(r"<[^>]+>", " ", text)
            text = re.sub(r"&[a-zA-Z#0-9]+;", " ", text)
            chunks.append(re.sub(r"\s+", " ", text).strip())
    return " ".join(chunks)


def _table_type(text: str) -> str:
    """Classify from the actual source excerpt, not parser heuristics."""
    if not text:
        return "unknown"
    if re.search(r"고객과의\s*계약에서\s*생기는\s*수익|수익인식액|기간에\s*걸쳐\s*인식|매출액|제품\s*및\s*상품|임대", text):
        return "revenue_or_sales"
    if re.search(r"수주\s*잔고|수주잔액|계약\s*잔액|계약잔액|수주총액|기납품액|발주처", text):
        return "backlog_or_contract_balance"
    return "unknown"


def _selection_verdict(code: str, year: int, old_type: str, new_type: str) -> str:
    if old_type == "backlog_or_contract_balance" and new_type == "revenue_or_sales":
        return "v4_wrong_table_candidate_backlog_to_sales"
    if old_type == "revenue_or_sales" and new_type == "revenue_or_sales":
        return "v4_wrong_table_candidate_sales_to_sales"
    if code == "001530" and year in (2021, 2022):
        return "v4_known_regression_review"
    return "review"


def _old_pass_new_fail_cause(text: str, old_excerpt: str) -> str:
    """Classify why v4 lost a v3-positive row, without treating policy as fact."""
    evidence = f"{old_excerpt} {text[:12000]}"
    if re.search(r"기말\s*계약\s*잔액|계약\s*잔액|계약잔액", evidence):
        return "contract_balance_policy_candidate"
    if re.search(r"고객과의\s*계약에서\s*생기는\s*수익|수익인식액|기간에\s*걸쳐\s*인식", evidence):
        return "revenue_recognition_table_filter"
    if re.search(r"수주\s*잔고|수주잔고|수주총액|기납품액", evidence):
        return "normal_backlog_filter_or_table_boundary"
    return "other_parser_filter_or_selection"


_AMOUNT_CHANGE_EVIDENCE = {
    ("005250", 2025): ("v3", "원문 수주잔고 표의 Plasma(NSP) 기말 수주잔고 39,913(천USD)가 v3 금액과 일치하고 v4는 뒤의 재무상태표 자본 141,534를 선택했다."),
    ("012030", 2022): ("undetermined", "v3·v4 모두 원문 수주잔고 표를 읽었지만 단위·열 선택이 서로 달라 원문 표만으로 어느 파서 값이 정답인지 확정하지 않는다."),
    ("015860", 2021): ("undetermined", "두 결과 모두 수주잔고 표의 국내·해외·계 합계 문맥에 있으나 선택한 행과 단위가 발췌만으로 분리되지 않는다."),
    ("030190", 2022): ("v3", "원문은 CB사업·기업정보사업 수주잔고 표를 제시하며 v3 값은 해당 표의 수주잔고 열 문맥에 있고 v4 값의 선택 근거가 없다."),
    ("060280", 2021): ("both_wrong", "원문 수주잔고 표의 합계 수주잔고가 '-'인데 두 파서 모두 금액을 반환해 표의 유효값과 일치하지 않는다."),
    ("067390", 2022): ("undetermined", "두 결과 모두 USD 수주잔고 표에서 나왔지만 발췌된 다수 고객행 중 선택 행·통화 단위가 확정되지 않는다."),
    ("069920", 2025): ("v3", "원문 계약잔액 표의 합계 기말 계약잔액 31,359,969,527원이 v3와 일치하고 v4는 별도 수주표의 31,359,971(천원)을 선택했다."),
    ("077970", 2022): ("undetermined", "v3는 계약잔액 변동표, v4는 사업부문 수주잔고 표를 선택했으며 두 표의 단위·기준이 달라 원문만으로 정본을 확정하지 않는다."),
    ("096630", 2021): ("undetermined", "원문 수주잔고 표는 금액 열을 포함하지만 발췌에 실제 선택 숫자가 없어 v3·v4 중 정답을 확정하지 않는다."),
    ("338220", 2022): ("v3", "원문 수주잔고 표의 합계 수주잔고 1,664(백만원) 문맥에서 v4는 개별 행 금액으로 축소되어 v4 선택 오류가 의심된다."),
    ("356860", 2021): ("both_wrong", "원문은 308억원 수주잔고를 명시하지만 v3·v4 값은 2,089억원·4,714억원으로 모두 원문 선택값과 다르다."),
    ("356860", 2022): ("both_wrong", "원문은 175억원 수주잔고를 명시하지만 v3·v4 값은 2,390억원·6,238억원으로 모두 원문 선택값과 다르다."),
    ("356860", 2023): ("both_wrong", "원문은 173억원 수주잔고를 명시하지만 v3·v4 값은 1,886억원·5,892억원으로 모두 원문 선택값과 다르다."),
    ("356860", 2024): ("both_wrong", "원문은 130억원 수주잔고를 명시하지만 v3·v4 값은 1,930억원·8,234억원으로 모두 원문 선택값과 다르다."),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--end", type=int, default=None)
    ap.add_argument("--output", type=Path, default=OUT)
    ap.add_argument("--old-ref", default="d575319^", help="v3 baseline ref; explicit for reproducibility")
    args = ap.parse_args()
    old_source, old_source_sha256 = _old_parser_source(args.old_ref)
    with connect_primary_db(timeout=600, readonly=True) as conn:
        rows = [dict(r) for r in conn.execute(
            """SELECT stock_code, fiscal_year, fiscal_quarter, report_type,
                      source_rcept_no, source_report_nm, backlog_amount_krw,
                      backlog_confidence
                 FROM dart_backlog_quarterly
                WHERE backlog_confidence = 0
                  AND parser_version NOT LIKE 'backlog_v4%'
                ORDER BY stock_code, fiscal_year, fiscal_quarter"""
        ).fetchall()]

    sample_path = sorted((RAW / "001530").glob("2021_*.zip"))[-1]
    self_check = _separate_process_self_check(args.old_ref, _doc_text(sample_path))
    old_worker, old_worker_path = _start_old_worker(args.old_ref)
    local = missing = 0
    compared = old_pass = new_pass = old_pass_new_fail = 0
    reasons = Counter()
    examples = []
    old_pass_new_fail_rows = []
    contract_balance_adopted_rows = []
    amount_changes = []
    regressions = []
    v4_contract_balance_selected = []
    rows = rows[args.start:args.end]
    for row in rows:
        code, year, rcept = row["stock_code"], int(row["fiscal_year"]), row.get("source_rcept_no") or ""
        candidates = list((RAW / str(code)).glob(f"{year}_*.zip"))
        if rcept:
            exact = [p for p in candidates if rcept in p.name]
            if exact:
                candidates = exact
        if not candidates:
            missing += 1
            continue
        local += 1
        path = sorted(candidates)[-1]
        try:
            text = _doc_text(path)
            old_worker.stdin.write(json.dumps(text, ensure_ascii=False) + "\n")
            old_worker.stdin.flush()
            old_payload = json.loads(old_worker.stdout.readline())
            ov = SimpleNamespace(**old_payload)
            nv = _extract_backlog_raw(text)
        except Exception as exc:
            reasons["parse_exception"] += 1
            if len(examples) < 50:
                examples.append({"stock_code": code, "year": year, "error": str(exc)})
            continue
        compared += 1
        old_ok = ov.backlog_amount_krw is not None and ov.backlog_confidence > 0
        new_ok = nv.backlog_amount_krw is not None and nv.backlog_confidence > 0
        old_pass += old_ok
        new_pass += new_ok
        if old_ok and not new_ok:
            old_pass_new_fail += 1
            reasons["old_pass_new_fail"] += 1
            old_text, new_text = ov.source_excerpt or "", nv.source_excerpt or ""
            regressions.append({"stock_code": code, "year": year, "fiscal_quarter": row.get("fiscal_quarter"), "source": str(path), "v3_amount_krw": ov.backlog_amount_krw, "v4_amount_krw": nv.backlog_amount_krw, "v3_excerpt": old_text[:1200], "v4_excerpt": new_text[:1200], "v3_table_type": _table_type(old_text), "v4_table_type": _table_type(new_text), "exclusion_reason": "v4_no_confident_candidate" if not new_text else "v4_candidate_rejected_or_confidence_zero"})
            old_text = ov.source_excerpt or ""
            old_pass_new_fail_rows.append({
                "stock_code": code,
                "year": year,
                "fiscal_quarter": row.get("fiscal_quarter"),
                "source": str(path),
                "source_rcept_no": rcept,
                "old_amount_krw": ov.backlog_amount_krw,
                "old_excerpt": old_text[:1200],
                "new_amount_krw": nv.backlog_amount_krw,
                "new_excerpt": (nv.source_excerpt or "")[:1200],
                "cause": _old_pass_new_fail_cause(text, old_text),
            })
        if new_ok and re.search(r"기말\s*계약\s*잔액|계약\s*잔액|계약잔액", nv.source_excerpt or ""):
            contract_balance_adopted_rows.append({
                "stock_code": code,
                "year": year,
                "fiscal_quarter": row.get("fiscal_quarter"),
                "source": str(path),
                "amount_krw": nv.backlog_amount_krw,
                "source_excerpt": (nv.source_excerpt or "")[:1200],
            })
        elif not old_ok and new_ok:
            reasons["new_pass_old_fail"] += 1
        elif old_ok and new_ok and abs(float(ov.backlog_amount_krw) - float(nv.backlog_amount_krw)) > max(1, abs(float(ov.backlog_amount_krw)) * 0.02):
            reasons["amount_changed_gt_2pct"] += 1
            old_text = ov.source_excerpt or ""
            new_text = nv.source_excerpt or ""
            old_type, new_type = _table_type(old_text), _table_type(new_text)
            amount_changes.append({"stock_code": code, "year": year, "fiscal_quarter": row.get("fiscal_quarter"), "source": str(path), "source_rcept_no": rcept, "old_amount_krw": ov.backlog_amount_krw, "new_amount_krw": nv.backlog_amount_krw, "change_ratio": (float(nv.backlog_amount_krw) / float(ov.backlog_amount_krw)) if ov.backlog_amount_krw else None, "old_excerpt": old_text[:800], "new_excerpt": new_text[:800], "v3_table_type": old_type, "v4_table_type": new_type, "selection_verdict": _selection_verdict(code, year, old_type, new_type)})
        else:
            reasons["same_acceptance"] += 1
        if len(examples) < 50 and (old_ok != new_ok or (old_ok and new_ok and ov.backlog_amount_krw != nv.backlog_amount_krw)):
            examples.append({"stock_code": code, "year": year, "source": str(path), "old": ov.__dict__, "new": nv.__dict__})
        if new_ok and re.search(r"계약\s*잔액|계약잔액", nv.source_excerpt or ""):
            v4_contract_balance_selected.append({"stock_code": code, "year": year, "fiscal_quarter": row.get("fiscal_quarter"), "amount_krw": nv.backlog_amount_krw, "source": str(path), "source_excerpt": (nv.source_excerpt or "")[:1200]})

    old_worker.stdin.close()
    old_worker.wait(timeout=30)
    old_worker_path.unlink(missing_ok=True)

    # One case is the intended grain: (stock_code, year). Preserve all physical
    # observations for auditability, while exposing the deduplicated review list.
    grouped = {}
    for item in amount_changes:
        grouped.setdefault((item["stock_code"], int(item["year"])), []).append(item)
    amount_cases = []
    for key, items in sorted(grouped.items()):
        first = dict(items[0])
        first["observations"] = len(items)
        first.pop("fiscal_quarter", None)
        first["correct_side"], first["evidence_one_line"] = _AMOUNT_CHANGE_EVIDENCE.get(
            key, ("undetermined", "원문 발췌만으로 v3·v4 중 정답을 확정하지 않는다.")
        )
        if key == ("338220", 2022):
            first["selection_verdict"] = "not_v4_sales_table_candidate"
            first["parser_fix_decision"] = "no_parser_change_from_this_case"
            first["parser_fix_reason"] = "v4도 매출 표가 아니라 동일 수주잔고 표에서 값을 골랐으므로, 매출 표 제외 규칙의 수정 대상이 아니다."
        amount_cases.append(first)
    type_counts = Counter((x["v3_table_type"], x["v4_table_type"]) for x in amount_cases)
    verdict_counts = Counter(x["selection_verdict"] for x in amount_cases)
    result = {
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "comparison_baseline": args.old_ref,
        "old_parser_source_sha256": old_source_sha256,
        "old_parser_source_bytes": len(old_source.encode()),
        "old_parser_separate_process_self_check": self_check,
        "read_only": True, "db_writes": 0,
        "target_rows": len(rows), "local_document_rows": local,
        "missing_local_document_rows": missing, "compared_rows": compared,
        "old_pass": old_pass, "new_pass": new_pass,
        "old_pass_current_fail": old_pass_new_fail,
        "old_pass_current_fail_details": regressions,
        "v4_contract_balance_selected_count": len(v4_contract_balance_selected),
        "v4_contract_balance_selected": v4_contract_balance_selected,
        "reason_counts": dict(reasons), "examples": examples,
        "old_pass_current_fail_rows": old_pass_new_fail_rows,
        "old_pass_current_fail_cause_counts": dict(Counter(x["cause"] for x in old_pass_new_fail_rows)),
        "contract_balance_policy": {
            "adopted_count": len(contract_balance_adopted_rows),
            "adopted_rows": contract_balance_adopted_rows,
            "old_pass_current_fail_hold_count": sum(
                x["cause"] == "contract_balance_policy_candidate" for x in old_pass_new_fail_rows
            ),
            "decision": "pending_user_policy; do_not_apply_contract_balance_as_backlog",
        },
        "amount_changes_gt_2pct_physical_rows": len(amount_changes),
        "amount_changes_gt_2pct": amount_cases,
        "amount_changes_gt_2pct_cases": len(amount_cases),
        "amount_change_table_type_counts": {f"{a}->{b}": n for (a, b), n in sorted(type_counts.items())},
        "amount_change_selection_verdict_counts": dict(verdict_counts),
    }
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("target_rows", "local_document_rows", "missing_local_document_rows", "compared_rows", "old_pass_current_fail", "reason_counts")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
