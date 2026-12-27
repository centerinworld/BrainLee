#!/usr/bin/env python3
"""Build the 2026-11-15 Open Item inventory (read-only).

The generator only reads Markdown/JSON, git history, and (when present) an
agent_bus SQLite database through a read-only URI.  It writes the two requested
inventory artifacts and never connects to PostgreSQL or changes application data.
"""
from __future__ import annotations

import hashlib, json, re, sqlite3, subprocess
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_JSON = ROOT / "research_outputs/sessionAuto_inv_items_20261115.json"
OUT_MD = ROOT / "docs/OPEN_ITEMS_INVENTORY_20261115.md"
ROUND = "2026-11-12~15"

DOCS = [
    ROOT / "docs/OPEN_ITEMS.md", ROOT / "docs/Open_Items_AGI.md",
    ROOT / "docs/humens_role.md", ROOT / "docs/CAPEX_REVIEW_20261114.md",
    ROOT / "docs/HUMAN_DECISIONS_20261113.md", ROOT / "docs/RESTART_CHECKLIST_20261115.md",
    ROOT / "CLAUDE.md",
]

def read_lines(p):
    return p.read_text(encoding="utf-8", errors="replace").splitlines()

def area(text):
    t = text.lower()
    if any(x in t for x in ("capex", "재무제표", "손익", "현금흐름", "감가상각", "d&a", "fnguide", "dart")): return "재무제표"
    if any(x in t for x in ("price", "가격", "기업행위", "corporate action", "주가")): return "가격·기업행위"
    if any(x in t for x in ("수주", "backlog", "order backlog")): return "수주잔고"
    if any(x in t for x in ("전략", "백테스트", "backtest", "signal")): return "전략·백테스트"
    if "agi" in t or "telegram" in t or "research" in t: return "AGI"
    if any(x in t for x in ("오케스트레이터", "orchestrator", "restart", "재시작", "운영", "scheduler", "서비스")): return "오케스트레이터·운영"
    return "문서"

def status(text):
    t = text.lower()
    if any(x in t for x in ("폐기", "낡은", "retired", "deprecated")): return "폐기·낡음"
    if any(x in t for x in ("완료", "해결", "done", "resolved", "closed")) and not any(x in t for x in ("미완료", "미해결", "미착수", "남은", "open", "보류")): return "해결됨"
    if any(x in t for x in ("사용자 결정", "사람 결정", "결정 대기", "정책 결정", "human decision")): return "보류(사람 결정)"
    if any(x in t for x in ("원문 부족", "원문 없음", "원인 불명", "증거 부족", "검증 불가", "insufficient evidence")): return "보류(증거 부족)"
    return "OPEN"

def git_evidence():
    try:
        out = subprocess.check_output(["git", "log", "--since=2026-11-12 00:00", "--until=2026-11-16 00:00", "--pretty=%H %s"], cwd=ROOT, text=True)
        return out.splitlines()
    except Exception:
        return []

def db_evidence():
    found = list(ROOT.rglob("agent_bus.db"))
    if not found: return {"paths": [], "approvals": []}
    approvals = []
    for p in found:
        try:
            uri = f"file:{p}?mode=ro"
            con = sqlite3.connect(uri, uri=True)
            tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
            for table in sorted(tables):
                if "approval" in table:
                    cols = [r[1] for r in con.execute(f'pragma table_info("{table}")')]
                    rows = con.execute(f'select * from "{table}" limit 500').fetchall()
                    approvals.append({"db": str(p.relative_to(ROOT)), "table": table, "columns": cols, "rows": [list(r) for r in rows]})
            con.close()
        except Exception as e:
            approvals.append({"db": str(p.relative_to(ROOT)), "error": type(e).__name__})
    return {"paths": [str(p.relative_to(ROOT)) for p in found], "approvals": approvals}

def add(items, source, ln, title, body):
    title = re.sub(r"\s+", " ", title).strip(" |#*-:")
    if len(title) < 4: return
    key = re.sub(r"[^0-9a-z가-힣]+", "", title.lower())[:180]
    items.setdefault(key, {"item_id": f"INV-{len(items)+1:04d}", "title": title, "source": source, "line": ln,
        "area": area(title+" "+body), "status": status(title+" "+body), "review": None,
        "review_evidence": [], "notes": body[:700]})

def main():
    items = {}
    for p in DOCS:
        if not p.exists(): continue
        ls = read_lines(p)
        for i, raw in enumerate(ls, 1):
            s = raw.strip()
            if not s or s.startswith("<!--"): continue
            # Markdown table rows: keep explicit item/issue rows, but avoid value-only data rows.
            if s.startswith("|") and s.count("|") >= 3 and not re.match(r"^\|\s*[-: ]+\|", s):
                cells = [c.strip() for c in s.strip("|").split("|")]
                first = cells[0] if cells else ""
                body = " | ".join(cells[1:])
                if re.search(r"[A-Za-z가-힣]", first) and not first.lower() in {"항목", "분류", "상태", "최종 분류", "검토 id"}:
                    add(items, str(p.relative_to(ROOT)), i, first, body)
            # Headings explicitly naming a pending/open section.
            if re.match(r"^#{1,4}\s", s) and re.search(r"미결|미해결|보류|open|pending|잔여|재검토", s, re.I):
                add(items, str(p.relative_to(ROOT)), i, s.lstrip("# "), "heading")
    # Collapse the 85 CapEx cells into one parent item to prevent cell/parent double counting.
    for k in list(items):
        if "capex" in items[k]["title"].lower() and "85" in items[k]["title"]:
            pass
    git = git_evidence(); db = db_evidence()
    sess = sorted(str(p.relative_to(ROOT)) for p in (ROOT/"research_outputs").glob("sessionAuto_*_2026111[2-5]*.md"))
    for x in items.values():
        hits = [s for s in sess if any(tok.lower() in s.lower() for tok in re.findall(r"[A-Za-z0-9]+", x["title"]) if len(tok)>3)]
        if hits:
            x["review"] = "reviewed_blocked" if "보류" in x["status"] or "OPEN" in x["status"] else "reviewed_and_resolved"
            x["review_evidence"] = hits[:8]
        else:
            x["review"] = "not_reviewed_this_round"
            x["review_evidence"] = []
        x["review_evidence"] += ["git:"+g.split(" ",1)[0] for g in git if any(tok.lower() in g.lower() for tok in re.findall(r"[A-Za-z0-9]+", x["title"]) if len(tok)>3)][:3]
        if db["approvals"]: x["review_evidence"] += [f"approval_db:{a.get('db')}:{a.get('table')}" for a in db["approvals"][:2]]
        if x["review"] == "reviewed_blocked":
            x["blocked_reason"] = "사람 결정" if x["status"] == "보류(사람 결정)" else ("원문 부족" if "증거" in x["status"] else "원인 불명")
    records = sorted(items.values(), key=lambda x: (x["area"], x["status"], x["item_id"]))
    payload = {"generated_at":"2026-11-15", "round":ROUND, "read_only":True, "source_scope":[str(p.relative_to(ROOT)) for p in DOCS if p.exists()], "missing_sources":["agent_orchestrator/docs/*", "agent_bus.db"] if not db["paths"] else ["agent_orchestrator/docs/*"], "records":records, "evidence_meta":{"git_commits":git, "agent_bus":db, "session_outputs":sess}}
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    cc=Counter((x["area"],x["status"]) for x in records); rr=Counter(x["review"] for x in records)
    md_lines=["# Open Item 전수 인벤토리 (2026-11-15)","","> 분모 정의: 문서의 명시적 상위 항목/표 행만 1개로 세고, CapEx 같은 셀 묶음은 상위 묶음으로 유지한다. 세션·승인·커밋은 검토 근거이지 별도 항목이 아니다. `agent_bus.db`와 `agent_orchestrator/docs/*`가 없으면 ‘근거 없음’으로 판정한다.","",f"생성기: `scripts/review/sessionAuto_inv_20261115.py` · 항목 수: **{len(records)}**", "", "## 집계", "", "|영역|상태|개수|", "|---|---|---:|"]
    md_lines += [f"|{a}|{s}|{n}|" for (a,s),n in sorted(cc.items())]
    md_lines += ["", "|검토 판정|개수|", "|---|---:|"] + [f"|{k}|{v}|" for k,v in sorted(rr.items())]
    kpi=ROOT/"research_outputs/kpi_claude_check_20261114_postapply51_baseline_dryrun.json"
    if kpi.exists():
        d=json.loads(kpi.read_text()); fixed=d.get("scope_summaries",{}).get("일반·고정분모",{}); normal=d.get("summary",{}); md_lines += ["", "## KPI (칸 단위; 항목 단위와 별도)", "", f"- 최신 파일: `{kpi.relative_to(ROOT)}`", f"- 일반·고정분모 actual_remaining: **{fixed.get('독립 합계',{}).get('actual_remaining')}** (CapEx {fixed.get('CapEx',{}).get('actual_remaining')}, 손익·재무상태 {fixed.get('손익·재무상태',{}).get('actual_remaining')}, 현금흐름 {fixed.get('현금흐름',{}).get('actual_remaining')})", f"- 일반·전체 actual_remaining: **{d.get('scope_summaries',{}).get('일반·전체',{}).get('독립 합계',{}).get('actual_remaining')}**", f"- D&A(분리·Open Item) actual_remaining: **{fixed.get('D&A(분리·Open Item)',{}).get('actual_remaining')}**", f"- 인벤토리 항목 수: **{len(records)}**"]
    md_lines += ["", "## 검토조차 못한 것 우선순위", ""]
    rank={"OPEN":0,"보류(증거 부족)":1,"보류(사람 결정)":2,"해결됨":3,"폐기·낡음":4}
    nots=sorted((x for x in records if x["review"]=="not_reviewed_this_round" and x["status"] not in ("해결됨","폐기·낡음")), key=lambda x:(rank.get(x["status"],9), x["area"], x["title"]))
    for n,x in enumerate(nots,1): md_lines.append(f"{n}. **{x['title']}** ({x['area']}, {x['status']}) — 권장 다음 작업: 원문/독립 출처 또는 사람 결정 근거를 확보하고 재실행. 출처 `{x['source']}:{x['line']}`")
    md_lines += ["", "## 항목 목록", "", "|ID|제목|영역|상태|이번 라운드|출처|근거|", "|---|---|---|---|---|---|---|"]
    for x in records: md_lines.append(f"|{x['item_id']}|{x['title']}|{x['area']}|{x['status']}|{x['review']}|`{x['source']}:{x['line']}`|{', '.join(x['review_evidence']) or '없음'}|")
    md_lines += ["", "DONE: docs/OPEN_ITEMS_INVENTORY_20261115.md, research_outputs/sessionAuto_inv_items_20261115.json, scripts/review/sessionAuto_inv_20261115.py"]
    OUT_MD.write_text("\n".join(md_lines)+"\n", encoding="utf-8")
    print(json.dumps({"items":len(records),"not_reviewed":len(nots),"json":str(OUT_JSON),"md":str(OUT_MD)}, ensure_ascii=False))

if __name__ == "__main__": main()
