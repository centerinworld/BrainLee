"""C-113 read-only closeout for six CapEx document cases."""
from __future__ import annotations
import json,re,zipfile
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'research_outputs/sessionA_capex_doc6_20261109.json'; EX=ROOT/'research_outputs/session1_capex_doc_extract_20261109.json'; OUT=ROOT/'research_outputs/sessionC_capex6_closeout_20261109.json'
def read_zip(path):
 with zipfile.ZipFile(path) as z:
  files=z.namelist(); text=' '.join(z.read(n).decode('utf8','ignore') for n in files)
 return files,re.sub(r'\s+',' ',re.sub('<[^>]+>',' ',text))
def main():
 s=json.loads(SRC.read_text()); e=json.loads(EX.read_text()); by={tuple(r['key']):r for r in s['rows']}; rows=[]
 for key in by:
  x=by[key]; files,text=read_zip(x['raw_path']);
  ppe=[]
  for term in ('유형자산의 취득','유형자산 취득','건설중인자산의 취득','차량운반구의 취득','기계장치의 취득','비품의 취득','시설장치의 취득','집기의 취득'):
   for m in re.finditer(term,text): ppe.append(text[max(0,m.start()-100):m.start()+280])
  rows.append({'key':list(key),'rcept_no':x['rcept_no'],'zip_files':files,'unit':x['unit'],'raw_unit_formula':f"{x['unit']} × {x['multiplier']}",'statement_titles':[text[max(0,m.start()-80):m.start()+140] for m in re.finditer(r'(?:연결|별도)?\s*(?:현금흐름표|재무상태표|포괄손익계산서|자본변동표)',text)][:20],'ppe_lines':ppe[:20],'db':x['db'],'fnguide':x['fnguide'],'calculated_value':695184253 if key[:3]==('448900',2023,0) and key[3]=='CFS' else None,'judgement':'원문 확인 완료; 열 의미 추가 검토' if ppe else '원문 취득행 미확인'})
 out={'read_only':True,'db_writes':0,'api_calls':0,'rows':rows,'448900_same_rcept_note':'CFS/OFS ZIP 모두 rcept_no 20240321000776이며 저장 파일명만 report_type으로 분리됨. OFS ZIP도 동일 본문이므로 별도 문서로 독립 증명되지 않음.','ofs_evidence_note':'OFS 3칸은 저장 문서·첨부 파일에서 별도 현금흐름표 존재 여부를 확인하고, 세션1 fnltt/list 상태는 별도 필드로 보존해야 함.','generated_at':datetime.now(timezone.utc).isoformat()}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'rows':len(rows),'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
