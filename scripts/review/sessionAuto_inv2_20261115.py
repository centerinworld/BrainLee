#!/usr/bin/env python3
"""INV2: conservative, read-only Open Items inventory.

This intentionally does not edit the source documents.  It extracts only
explicit issue rows/headings, rejects dated history lines, merges repeated
identifiers, and links evidence by exact identifiers plus distinctive terms.
The agent-bus database is opened with SQLite URI mode=ro only.
"""
from __future__ import annotations
import json, re, sqlite3, subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "research_outputs/sessionAuto_inv2_items_20261115.json"
MD = ROOT / "docs/OPEN_ITEMS_INVENTORY_V2_20261115.md"
ROUND = "2026-11-12~15"
SOURCE_DOC = ROOT / "docs/OPEN_ITEMS.md"
EXTRA_DOCS = [ROOT / "docs/Open_Items_AGI.md", ROOT / "docs/CAPEX_REVIEW_20261114.md"]
EVIDENCE_GLOB = "sessionAuto_*_2026111[2-5]*"

def norm(s):
    return re.sub(r"[^0-9a-z가-힣]+", " ", s.lower()).strip()

def ids(s):
    return sorted(set(re.findall(r"\b(?:[a-z]{1,5}[-_]?\d{1,4}|\d{6})\b", s, re.I)))

def keywords(s):
    return {x for x in norm(s).split() if len(x) >= 3 and not x.isdigit()}

def is_history(s):
    # Date/session rows and already-recorded result lines are not current items.
    return bool(re.search(r"(?:^|[| ])20\d\d[-/.]\d\d[-/.]\d\d|(?:^|[| ])20\d\d[-/.]\d\d|세션 기록|자동화 라운드|변경 이력|change log|커밋", s, re.I))

def state(s):
    t = s.lower()
    if re.search(r"~~.*~~|✅|☑|\b(?:종료|해결|완료|resolved|closed|done)\b", s, re.I) and not re.search(r"미(?:해결|완료)|재검토|남은|open", t):
        return "해결·종료"
    if re.search(r"철회|폐기|취소|retired|deprecated", t): return "폐기·철회"
    if re.search(r"결정 대기|사람 결정|정책 결정|human decision", t): return "보류(사람 결정)"
    if re.search(r"증거 부족|원문 없음|원인 불명|검증 불가|insufficient evidence", t): return "보류(증거 부족)"
    return "OPEN"

def area(s):
    t=s.lower()
    if any(x in t for x in ("capex","재무제표","손익","현금흐름","감가상각","fnguide","dart","eps","bps")): return "재무제표"
    if any(x in t for x in ("price","가격","주가","기업행위","etf")): return "가격·기업행위"
    if any(x in t for x in ("수주","backlog","order backlog")): return "수주잔고"
    if any(x in t for x in ("전략","백테스트","signal","후보")): return "전략·백테스트"
    if any(x in t for x in ("agi","telegram","research")): return "AGI"
    if any(x in t for x in ("운영","scheduler","재시작","서비스","api/")): return "오케스트레이터·운영"
    return "문서"

def extract(p):
    out=[]
    for ln,raw in enumerate(p.read_text(encoding="utf-8",errors="replace").splitlines(),1):
        s=raw.strip()
        if not s or s.startswith("<!--") or is_history(s): continue
        title=""
        if s.startswith("|") and s.count("|")>=3 and not re.match(r"^\|\s*[-: ]+\|",s):
            cells=[x.strip() for x in s.strip("|").split("|")]
            if not cells or cells[0].lower() in {"항목","분류","상태","최종 분류","검토 id","key"}: continue
            title=cells[0]; body=" | ".join(cells[1:])
        elif re.match(r"^#{1,4}\s",s) and re.search(r"미결|미해결|보류|open|pending|잔여|재검토",s,re.I):
            title=s.lstrip("# "); body=""
        else: continue
        if len(norm(title))<4: continue
        out.append({"title":title,"body":body,"source":str(p.relative_to(ROOT)),"line":ln,"state":state(title+" "+body),"area":area(title+" "+body),"ids":ids(title+" "+body),"keywords":sorted(keywords(title))})
    return out

def merge(rows):
    groups=[]
    for r in rows:
        rn=norm(r["title"]); ri=set(r["ids"])
        hit=None
        for g in groups:
            gi=set(g["ids"]); gn=norm(g["title"])
            overlap=len(set(rn.split()) & set(gn.split()))
            shared=ri & gi
            code_shared=any(x.isdigit() and len(x)==6 for x in shared)
            topic_overlap=len(set(rn.split()) & set(gn.split()))
            if ((shared and not code_shared) or (code_shared and topic_overlap>=1) or (not ri and not gi and overlap>=max(2,min(4,len(set(rn.split())))))): hit=g; break
        if hit is None: groups.append(r.copy()); groups[-1]["sources"]=[{"file":r["source"],"line":r["line"]}]
        else:
            hit["sources"].append({"file":r["source"],"line":r["line"]})
            if hit["state"]=="OPEN" and r["state"]!="OPEN": hit["state"]=r["state"]
            hit["title"] = hit["title"] if len(hit["title"])<=len(r["title"]) else r["title"]
            hit["ids"]=sorted(set(hit["ids"])|set(r["ids"]))
    for i,g in enumerate(groups,1): g["item_id"]=f"INV2-{i:04d}"
    return groups

def git():
    try: return subprocess.check_output(["git","log","--since=2026-11-11 00:00","--until=2026-11-16 00:00","--pretty=%H\t%s"],cwd=ROOT,text=True).splitlines()
    except Exception as e: return [f"ERROR:{type(e).__name__}"]

def db():
    p=Path("/Volumes/Realtek_NVME/stock_dashboard/agent_orchestrator/agent_bus.db")
    try:
        con=sqlite3.connect(f"file:{p}?mode=ro",uri=True); tables=[x[0] for x in con.execute("select name from sqlite_master where type='table'")]
        rows=[]
        for t in tables:
            if "approv" in t.lower(): rows += [list(x) for x in con.execute(f' select * from "{t}" where 1 limit 500')]
        con.close(); return {"path":str(p),"read_only":True,"tables":tables,"approval_rows":rows,"error":None}
    except Exception as e: return {"path":str(p),"read_only":True,"tables":[],"approval_rows":[],"error":f"{type(e).__name__}: {e}"}

def main():
    rows=extract(SOURCE_DOC)
    # CAPEX_REVIEW is evidence, not an independent Open Item inventory.
    # Reading it below for evidence avoids counting its table cells/headers.
    for p in EXTRA_DOCS[:1]:
        if p.exists(): rows += extract(p)
    records=merge(rows); files=sorted(str(p.relative_to(ROOT)) for p in (ROOT/"research_outputs").glob(EVIDENCE_GLOB))
    # Evidence matching is intentionally bounded: output files are often large
    # machine dumps, while their headers/summaries contain the review keys.
    texts={f:(ROOT/f).read_text(encoding="utf-8",errors="replace")[:120000] for f in files}
    commits=git(); bus=db()
    for r in records:
        terms=set(r["ids"]) | set(r["keywords"]); evidence=[]
        for f,t in texts.items():
            if sum(1 for q in terms if len(q)>=3 and q.lower() in t.lower()) >= (1 if r["ids"] else 2): evidence.append(f)
        for c in commits:
            if sum(1 for q in terms if len(q)>=3 and q.lower() in c.lower()) >= 1: evidence.append("git:"+c.split("\t",1)[0])
        for n in range(110,130):
            if re.search(rf"(?:approval|승인)\s*#?\s*{n}\b", r["title"]+" "+r["body"], re.I): evidence.append(f"approval:#{n}")
        r["review_evidence"]=sorted(set(evidence)); r["review"]="reviewed" if r["review_evidence"] else "not_reviewed_this_round"
        r.pop("keywords",None)
    records.sort(key=lambda x:(x["area"],x["state"],x["item_id"]))
    counts=Counter((r["area"],r["state"]) for r in records); reviews=Counter(r["review"] for r in records)
    tri=Counter((r["area"],r["state"],r["review"]) for r in records)
    priority=[r for r in records if r["state"]=="OPEN" and r["review"]=="not_reviewed_this_round"][:30]
    payload={"generated_at":"2026-11-15","round":ROUND,"read_only":True,"rules":{"exclude_history":"날짜별 세션/변경 이력/커밋 줄 제외","resolved":"취소선·✅·종료·해결·완료는 해결·종료, 철회·폐기·취소는 폐기·철회","merge":"항목 ID/종목코드가 같거나 식별자 없는 제목 핵심어 2개 이상 겹치면 병합; 모든 원 출처 보존","evidence":"sessionAuto 산출물 본문·git log·승인 표기를 ID/키워드로 매칭; 무매칭은 not_reviewed","limits":"의미 동등성은 자동 확정하지 않으며 DB 접근 실패는 근거 없음으로 기록"},"records":records,"summary":{"total":len(records),"area_state":{f"{a}|{s}":n for (a,s),n in sorted(counts.items())},"area_state_review":{f"{a}|{s}|{v}":n for (a,s,v),n in sorted(tri.items())},"review":dict(reviews),"priority_top30_ids":[r["item_id"] for r in priority]},"evidence_meta":{"session_outputs":files,"git_commits":commits,"agent_bus":bus}}
    OUT.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    lines=["# Open Item 인벤토리 V2 (2026-11-15)","","> 규칙: 날짜별 세션/변경 이력 줄은 OPEN에서 제외한다. 취소선·✅·‘종료/해결/완료’는 해결·종료, ‘철회/폐기/취소’는 폐기·철회로 분류한다. 같은 항목 ID·종목코드 또는 식별자 없는 핵심어 2개 이상이 겹치면 병합하며 원 출처 줄을 모두 보존한다. 승인·산출물·커밋은 제목/본문의 항목 ID·종목코드·핵심어가 실제 매칭될 때만 검토 근거로 연결한다. 자동 의미판정의 한계와 DB 접근 상태는 JSON에 기록한다.","",f"생성기: `scripts/review/sessionAuto_inv2_20261115.py` · 병합 후 항목: **{len(records)}**", "", "## 최종 집계", "", "|영역|상태|개수|","|---|---|---:|"]
    lines += [f"|{a}|{s}|{n}|" for (a,s),n in sorted(counts.items())] + ["","|검토 판정|개수|","|---|---:|"] + [f"|{k}|{v}|" for k,v in sorted(reviews.items())] + ["","|영역|상태|검토 판정|개수|","|---|---|---|---:|"] + [f"|{a}|{s}|{v}|{n}|" for (a,s,v),n in sorted(tri.items())]
    lines += ["","## 이번 라운드 미검토 OPEN 우선순위 상위 30개","","|순위|ID|영역|제목|원 출처|","|---:|---|---|---|---|"]
    lines += [f"|{i}|{r['item_id']}|{r['area']}|{r['title']}|{', '.join(x['file']+':'+str(x['line']) for x in r['sources'])}|" for i,r in enumerate(priority,1)]
    lines += ["","## 병합 결과 및 근거 상태","",f"- 병합 전 추출 행: **{len(rows)}**, 병합 후: **{len(records)}**",f"- 승인 DB: `{bus['path']}` (읽기 전용), 상태: **{'읽음' if not bus['error'] else '접근 실패 — 근거 없음'}**",f"- 세션 산출물: **{len(files)}개**, git 커밋: **{len(commits)}개**","", "DONE: docs/OPEN_ITEMS_INVENTORY_V2_20261115.md, research_outputs/sessionAuto_inv2_items_20261115.json, scripts/review/sessionAuto_inv2_20261115.py"]
    MD.write_text("\n".join(lines)+"\n",encoding="utf-8")
    print(json.dumps({"extracted":len(rows),"merged":len(records),"not_reviewed_open":len(priority),"db_error":bus["error"]},ensure_ascii=False))
if __name__=="__main__": main()
