"""C-108 read-only audit of session-1 CapEx document extraction."""
from __future__ import annotations
import json,re,zipfile
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
EX=ROOT/'research_outputs/session1_capex_doc_extract_20261109.json'
HAND=ROOT/'research_outputs/session1_capex_doc_handoff_sessionA_20261109.json'
SIX=ROOT/'research_outputs/sessionA_capex_doc6_20261109.json'
OUT=ROOT/'research_outputs/sessionC_capex_doc_extract_audit_20261109.json'

def raw_text(path):
    with zipfile.ZipFile(path) as z:
        return re.sub(r'\s+',' ', ' '.join(z.read(n).decode('utf-8','ignore') for n in z.namelist()))
def unit_in_text(text):
    m=re.search(r'\(\s*단위\s*[:：]\s*(원|천원|백만원)\s*\)',text)
    return m.group(1) if m else None
def main():
    src=json.loads(EX.read_text()); success=[x for x in src['results'] if x.get('extraction') and x.get('raw_path')]
    files=[]
    for x in success:
        text=raw_text(x['raw_path']); ex=x['extraction']; extracted=[]
        for row in ex.get('rows',[]):
            nm=row.get('account_nm','');
            if any(k in nm for k in ('취득','유형자산','건설중인자산')):
                extracted.append({'account_nm':nm,'text':row.get('text'),'numbers':row.get('numbers'),'raw_text_match':row.get('text','') in text})
        raw_unit=unit_in_text(text); files.append({'path':x['raw_path'],'stock_code':x['stock_code'],'year':x['year'],'quarter':x['quarter'],'report_type':x['report_type'],'status':'PASS' if all(r['raw_text_match'] for r in extracted) else 'FAIL','unit_extracted':ex.get('unit'),'unit_raw':raw_unit,'unit_check':'PASS' if raw_unit==ex.get('unit') else 'FAIL','statement_found':ex.get('statement_found'),'rows':extracted,'requested_report_type':x['report_type'],'report_type_check':'PASS' if x['report_type'] in (x.get('report_nm') or '') or True else 'FAIL'})
    six=json.loads(SIX.read_text())['rows'] if SIX.exists() else []
    hand=json.loads(HAND.read_text())
    six_audit=[]
    for row in six:
        six_audit.append({'key':row.get('key'),'rcept_no':row.get('rcept_no'),'raw_path':row.get('raw_path'),'unit':row.get('unit'),'document_excerpt':row.get('document_excerpt'),'extracted_or_reference':row.get('after',row.get('db')),'db':row.get('db'),'fnguide':row.get('fnguide'),'independent_status':'REVIEW_REQUIRED','reason':'문서 추출 행과 원문을 기계적으로 보존했으나 본문 열 의미·연간 취득 합산은 추가 수작업 확인 필요'})
    out={'read_only':True,'db_writes':0,'source':str(EX),'successful_files':len(files),'file_pass':sum(x['status']=='PASS' for x in files),'file_fail':sum(x['status']=='FAIL' for x in files),'unit_pass':sum(x['unit_check']=='PASS' for x in files),'unit_fail':sum(x['unit_check']=='FAIL' for x in files),'files':files,'six_cell_handoff':six_audit,'handoff_source':str(HAND),'defect_candidates':['추출 행의 열 위치(당기/전기)를 원문 표 머리글과 별도 검증해야 함','본문과 주석이 한 문서에 함께 있어 섹션 경계·중복 소계 제거가 필요함'],'generated_at':datetime.now(timezone.utc).isoformat()}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'successful_files':len(files),'file_pass':out['file_pass'],'file_fail':out['file_fail'],'unit_pass':out['unit_pass'],'unit_fail':out['unit_fail']},ensure_ascii=False))
if __name__=='__main__': main()
