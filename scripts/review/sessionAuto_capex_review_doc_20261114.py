#!/usr/bin/env python3
"""Generate the 2026-11-14 CapEx residual review record (read-only)."""
from __future__ import annotations
import hashlib, json, re, subprocess, glob
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/CAPEX_REVIEW_20261114.md"
RO = ROOT / "research_outputs"
INPUTS = [
    "sessionAuto_p4_classification_20261113.json",
    "sessionAuto_rc0_classification_20261114.json",
    "sessionAuto_rc1_classification_20261114.json",
    "sessionAuto_rc2_classification_20261114.json",
    "sessionAuto_rb_candidates_20261114.json",
    "sessionAuto_rb_classification_20261114.json",
    "sessionAuto_rb2_candidates_20261114.json",
    "sessionAuto_rb2_classification_20261114.json",
    "sessionAuto_rb3_candidates_20261114.json",
    "sessionAuto_rb3_classification_20261114.json",
    "sessionAuto_j5_reinvestigation_20261114.json",
    "sessionAuto_vrb2_verify_20261114.json",
    "sessionC_c124_capex_account_combos_20261110.json",
    "sessionC_c125_capex_33_causes_20261110.json",
    "sessionF_f35_quarter_rollforward_capex_20261110.json",
]
STAGES = {
    INPUTS[0]: (1, "P4", 10), INPUTS[1]: (2, "RC0", 60), INPUTS[2]: (3, "RC1", 60),
    INPUTS[3]: (4, "RC2", 60), INPUTS[4]: (6, "RB", 50), INPUTS[5]: (6, "RB", 50),
    INPUTS[6]: (7, "RB2", 70), INPUTS[7]: (7, "RB2", 70),
    INPUTS[8]: (5, "J5", 90), INPUTS[9]: (8, "RB3", 80), INPUTS[10]: (8, "RB3", 80),
}
J5_PRIORITY = 2
VRB2_PRIORITY = 3
ALLOWED_DART_013 = {
    ("016790", 2025, 3, "OFS", "capex"),
    ("089600", 2025, 0, "OFS", "capex"),
    ("089600", 2025, 4, "OFS", "capex"),
    ("089600", 2026, 1, "OFS", "capex"),
    ("065650", 2023, 0, "CFS", "capex"),
}
HISTORY_GLOBS = ["sessionAuto_*capex*", "sessionC_c124*", "sessionC_c125*", "sessionF_f35*", "session1_capex*"]
APPROVED = {("065650", 2023, 0, "OFS", "capex"): "해결됨(승인 #128; 065650 OFS 2023 CapEx 정정)"}

def load(name):
    return json.loads((RO / name).read_text())

def key_of(r):
    k = r.get("key") or r.get("p4_context", {}).get("key")
    return tuple(k) if k else None

def fmt(v):
    if v is None: return "NULL"
    if isinstance(v, float) and v.is_integer(): return f"{int(v):,}"
    if isinstance(v, (int, float)): return f"{v:,}"
    return str(v).replace("|", "\\|").replace("\n", " ")

def sha(path):
    h = hashlib.sha256(); h.update(path.read_bytes()); return h.hexdigest()

def history(key):
    token = " ".join(map(str, key[:4])) + " " + str(key[4])
    # Filename-only and matching-line evidence; never emits secret values.
    paths = [p for pattern in HISTORY_GLOBS for p in glob.glob(str(RO / pattern))]
    cmd = ["rg", "-l", "-i", "|".join(re.escape(x) for x in [key[0], str(key[1]), str(key[2])]), *paths]
    try:
        files = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True, check=False).stdout.splitlines()
    except Exception:
        files = []
    names = [Path(x).name for x in files if x]
    return ", ".join(names[:12]) if names else "해당 키의 기존 산출물 직접 grep 결과 없음"

def main():
    p4 = load(INPUTS[0])
    rows = {key_of(r): dict(r) for r in p4["rows"] if r.get("classification") not in ("EXCLUDED_REGISTERED", "NOT_IN_BASELINE")}
    # Later runs are evidence layers for the fixed P4 denominator; they never add rows.
    for name in INPUTS[1:]:
        d = load(name)
        seq = d.get("rows") or d.get("candidates") or []
        if isinstance(seq, dict): seq = list(seq.values())
        for r in seq:
            k = key_of(r)
            if k in rows:
                stage_info = STAGES.get(name, (6, "RB", 50))
                rows[k].setdefault("followups", []).append({"file": name, "stage": stage_info[1], "classification": r.get("classification"), "reason": r.get("reason") or r.get("finding") or r.get("verdict"), "raw_paths": r.get("raw_paths"), "policy_value": r.get("policy_value"), "rcept_nos": r.get("rcept_nos")})
    vr = load("sessionAuto_vrb2_verify_20261114.json")
    vr_by_key = {}
    for name, result in vr.items():
        if not isinstance(result, dict) or not name.startswith("cash_flow_data:"):
            continue
        parts = name.split(":")
        vr_by_key[(parts[2], int(parts[3]), int(parts[4]), parts[5], "capex")] = result
    counts = Counter()
    rendered = []
    for k, r in sorted(rows.items()):
        cls = r.get("classification", "C")
        approved = APPROVED.get(k)
        follow = r.get("followups", [])
        evidence = [(1, 10, "P4", cls, r.get("reason", ""))]
        for x in follow:
            stage_info = STAGES.get(x["file"], (6, "RB", 50))
            evidence.append((stage_info[0], stage_info[2], x["stage"], x.get("classification"), x.get("reason", "")))
        vr_result = vr_by_key.get(k)
        if vr_result:
            evidence.append((8, VRB2_PRIORITY, "vrb2", "REJECT" if not vr_result.get("pass") else "PASS", vr_result.get("summary", {}).get("reason", "")))
        evidence.sort(key=lambda x: x[0])
        history_label = " → ".join(f"{stage}:{'반려' if cls0 == 'REJECT' else cls0}" for _, _, stage, cls0, _ in evidence if cls0)
        if approved:
            label = approved
        elif vr_result and not vr_result.get("pass"):
            label = "RB2 후보 반려(vrb2) — 선택 행 기준 재조사 필요"
        else:
            latest = max(evidence, key=lambda x: x[1])
            latest_cls, latest_reason = latest[3], latest[4]
            # RB's old D label was a collection artifact, never a policy decision.
            if latest[2] == "RB" and latest_cls == "D":
                label = "B 원문 부족"
            elif latest_cls == "B" and "013" in str(latest_reason) and k in ALLOWED_DART_013:
                label = "원문 없음(DART 013)"
            else:
                label = {"D":"D 정책 결정", "B":"B 원문 부족", "C":"C 원인 불명", "A":"A 후보 검증중"}.get(latest_cls, latest_cls)
        counts[label] += 1
        ev = r.get("evidence", {})
        rb3 = next((x for x in reversed(follow) if x.get("stage") == "RB3"), None)
        raw = (rb3 or {}).get("raw_paths", [None])[0] if rb3 and (rb3.get("raw_paths") or []) else (ev.get("raw_path") or (r.get("raw_evidence") or [{}])[0].get("path") or r.get("raw_path") or "")
        rcepts = ev.get("rcept_nos") or r.get("rcept_nos") or ([r.get("rcept_no")] if r.get("rcept_no") else [])
        next_ev = r.get("period_policy") or r.get("reason") or "동일 CFS/OFS 원문·정정공시·XBRL을 다시 확인"
        blocker = r.get("reason") or "정책값·DB·FnGuide 간 차이의 원인 미확정"
        if rb3:
            blocker = rb3.get("reason") or blocker
            next_ev = "RB3 원문 수집·정책 재계산 결과; CFS/OFS·기간·계정·FnGuide 차이를 추가 대조"
        if vr_result and not vr_result.get("pass"):
            blocker += "; 독립검증 REJECT: 선택 행 기준 재계산/row_id 불일치"
            next_ev = "ledger_reader 선택 행 기준 재조사"
        rendered.append(f"| {k[0]}·{k[1]}·Q{k[2]}·{k[3]}·{k[4]} | {fmt(r.get('db_value'))} | {fmt(r.get('policy_value'))} | {fmt(r.get('fnguide_value'))} | {label} | {history_label} | {blocker} | {next_ev}; rcept 추정 {','.join(map(str,rcepts)) or '미확인'}; 원문 {raw or '없음'} | {raw or '해당 없음'} |")
    assert len(rendered) == 85, f"fixed denominator changed: {len(rendered)}"
    assert sum(counts.values()) == 85, f"classification sum changed: {sum(counts.values())}"
    lines = ["# CapEx 미해소 85칸 전수 검토 기록", "", "생성일: 2026-11-14. 고정분모는 P4 분류에서 `EXCLUDED_REGISTERED`/`NOT_IN_BASELINE`을 제외한 85칸이며, 이후 산출물은 이 분모에 대한 후속 증거로만 병합했다. DB는 SELECT/read-only 경로만 사용했다.", "", "## 분류별 개수", "", "| 최종 분류 | 개수 |", "|---|---:|"]
    lines += [f"| {k} | {v} |" for k,v in counts.items()] + ["", "## 칸별 기록", "", "| 키(종목·연도·분기·보고서유형·필드) | DB 값 | 정책 재계산값 | FnGuide 값 | 최종 분류 | 검토 이력 | 막힌 이유 | 다음 재검토 증거 | 근거 파일 |", "|---|---:|---:|---:|---|---|---|---|---|"] + rendered
    lines += ["", "## 재현성", "", "생성 명령: `python3 scripts/review/sessionAuto_capex_review_doc_20261114.py`", "", "입력 파일 SHA-256:"]
    for n in INPUTS:
        p = RO / n
        if p.exists(): lines.append(f"- `{n}`: `{sha(p)}`")
    lines += ["", "분류 규칙: 칸별 최종 분류 우선순위는 적용 완료 > J5 > vrb2 > RB3 > RB2 > RC0~2 > RB > P4이며, RB:D는 어떤 경우에도 D 정책 결정이 아니라 B 원문 부족으로 해석한다(RB2/RB3로 해소된 경우 그 결과 우선). DART_013은 해당 수집 결과에만 원문 없음(DART 013)으로 기록한다. 승인된 실제 적용 칸은 본 분모에 존재할 경우 해당 승인 번호를 원장/산출물에서 추가 확인해야 하며, 이 생성기는 승인 번호를 추정하지 않는다.", ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {OUT} rows={len(rendered)} counts={dict(counts)}")

if __name__ == "__main__": main()
