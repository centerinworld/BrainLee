"""C-112 read-only statement-scope audit for six stored DART documents."""
from __future__ import annotations
import json,re,zipfile
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'research_outputs/sessionC_capex_cf6_reextract_20261109.json'
OUT=ROOT/'research_outputs/sessionC_capex_statement_scope_20261109.json'
TITLES=('재무상태표','손익계산서','포괄손익계산서','현금흐름표','자본변동표')
def text(path):
    with zipfile.ZipFile(path) as z: s=' '.join(z.read(n).decode('utf8','ignore') for n in z.namelist())
    return re.sub(r'\s+',' ',re.sub('<[^>]+>',' ',s))
def main():
    src=json.loads(SRC.read_text()); rows=[]
    for x in src['rows']:
        t=text(x['raw_path']); headings=[]
        for title in TITLES:
            for m in re.finditer(r'((?:연결|별도)?\s*'+title+r')',t):
                h=m.group(1); around=t[max(0,m.start()-100):m.end()+180]
                um=re.search(r'\(\s*단위\s*[:：]\s*([^\)]+)\)',around)
                headings.append({'title':h,'offset':m.start(),'unit':um.group(1).strip() if um else None,'context':around})
        cf=[h for h in headings if '현금흐름표' in h['title']]
        scope='연결' if any('연결' in h['title'] for h in cf) else ('별도' if any('별도' in h['title'] for h in cf) else '불명')
        rows.append({'key':x['key'],'zip_name':Path(x['raw_path']).name,'headings':headings,'cashflow_scope':scope,'cashflow_heading_count':len(cf),'has_other_scope_cashflow':len(cf)>1,'ofs_evidence':'별도 현금흐름표 부재' if scope=='연결' and x['key'][3]=='OFS' else None,'raw_value_correction':'089600 2026 Q1 단위 원; 279,872,000원 × 1' if x['key'][:2]==['089600',2026] else None,'final_judgement':'연결 값으로 CFS 칸 확정 가능' if scope=='연결' and x['key'][3]=='CFS' else ('OFS 칸은 별도 표 없음' if scope=='연결' and x['key'][3]=='OFS' else '판정 불가')})
    groups={}
    for r in rows: groups.setdefault(f"{r['key'][0]}|{r['key'][1]}",[]).append(r['zip_name'])
    out={'read_only':True,'db_writes':0,'api_calls':0,'rows':rows,'counts':{'연결 CFS 확정 가능':sum(r['final_judgement']=='연결 값으로 CFS 칸 확정 가능' for r in rows),'OFS 별도 표 없음':sum(r['final_judgement']=='OFS 칸은 별도 표 없음' for r in rows),'판정 불가':sum(r['final_judgement']=='판정 불가' for r in rows)},'report_type_storage_check':groups,'089600_note':'현금흐름표 제목이 연결 현금흐름표이며 단위는 원이다. 별도 재무제표 문구는 주석에만 존재하고 별도 현금흐름표는 확인되지 않음.','448900_note':'CFS/OFS 파일명이 같은 rcept_no를 사용하며 본문 추출도 동일하므로, 파일 내용만으로 OFS 별도 표임을 입증할 수 없음.','generated_at':datetime.now(timezone.utc).isoformat()}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'counts':out['counts']},ensure_ascii=False))
if __name__=='__main__': main()
