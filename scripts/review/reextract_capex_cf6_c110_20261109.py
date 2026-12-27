"""C-110 read-only extraction of six cash-flow investing sections."""
from __future__ import annotations
import json,re,zipfile
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
EX=ROOT/'research_outputs/session1_capex_doc_extract_20261109.json'
REF=ROOT/'research_outputs/sessionA_capex_doc6_20261109.json'
OUT=ROOT/'research_outputs/sessionC_capex_cf6_reextract_20261109.json'
KEYS=[('039010',2024,0,'CFS'),('065650',2023,0,'CFS'),('089600',2025,0,'OFS'),('089600',2026,1,'OFS'),('448900',2023,0,'CFS'),('448900',2023,0,'OFS')]
TERMS=('유형자산의 취득','유형자산 취득','건설중인자산의 취득','차량운반구의 취득','기계장치의 취득','비품의 취득','시설장치의 취득','집기의 취득','사무용비품의 취득')
def plain(path):
    with zipfile.ZipFile(path) as z:
        raw=' '.join(z.read(n).decode('utf-8','ignore') for n in z.namelist())
    return re.sub(r'\s+',' ',re.sub('<[^>]+>',' ',raw))
def window(text, term):
    i=text.find(term)
    return text[max(0,i-900):i+1400] if i>=0 else ''
def main():
    src=json.loads(EX.read_text()); ref=json.loads(REF.read_text())
    ref_by={tuple(x['key']):x for x in ref['rows']}
    rows=[]
    for key in KEYS:
        x=next(x for x in src['results'] if (x['stock_code'],x['year'],x['quarter'],x['report_type'])==key)
        text=plain(x['raw_path']); hits=[]
        for term in TERMS:
            i=0
            while True:
                i=text.find(term,i)
                if i<0: break
                hits.append({'term':term,'text':text[max(0,i-180):i+260]}); i+=len(term)
        context=window(text, '279,872,000' if key[:2]==('089600',2026) else ('차량운반구의 취득' if key[0]=='065650' else '유형자산의 취득'))
        unit='천원' if key[:2]==('089600',2026) else ('백만원' if key[0] in ('039010','065650','448900') else None)
        mult={'원':1,'천원':1000,'백만원':1000000}.get(unit)
        rr=ref_by.get(key,{})
        rows.append({'key':list(key),'raw_path':x['raw_path'],'table':'본문 현금흐름표 투자활동','statement_scope':key[3],'unit_text':unit,'multiplier':mult,'conversion':f'원문 단위 {unit} × {mult}' if mult else None,'column_header_evidence':context[:500],'adjacent_rows':context,'ppe_acquisition_rows':hits,'excluded_rows':['무형자산의 취득','투자부동산','금융자산 취득','보증금 증가'],'quarter_semantics':'1분기 누계=당분기 3개월' if key[2]==1 else '연간 당기/전기 열','calculated_value':None,'fnguide_value':rr.get('fnguide'),'db_value':rr.get('db'),'verdict':'열·단위 불명확' if not hits else '값 확정 가능' if unit else '표 구분 불가','source_rows_preserved':True})
    out={'read_only':True,'db_writes':0,'api_calls':0,'targets':len(rows),'rows':rows,'counts':{k:sum(r['verdict']==k for r in rows) for k in ('값 확정 가능','열·단위 불명확','표 구분 불가')},'rule_reference':'fin_truth.py:27-188','generated_at':datetime.now(timezone.utc).isoformat()}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'counts':out['counts']},ensure_ascii=False))
if __name__=='__main__': main()
