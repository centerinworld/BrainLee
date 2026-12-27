"""C-123: read-only fin_truth.expected_krw recomputation for 24 CapEx cells."""
import gzip, hashlib, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import fin_truth

ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'research_outputs/sessionF_f25_fixed_baseline_unresolved102_status_20261110.json'
OUT=ROOT/'research_outputs/sessionC_c123_capex_fixed_baseline_20261110.json'
BODY_HOLD={'039010','009310','088290'}

def p(code,y,q,fs): return ROOT.parent/'data_raw/dart_fnltt'/str(code)/f'{y}_{q}_{fs}.json.gz'
def load(path):
    if not path.exists(): return None
    with gzip.open(path,'rt',encoding='utf-8') as f:return json.load(f)
def calc(code,y,q,fs):
    kind='annual' if q==0 else 'derived_q4' if q==4 else 'q3m'
    paths=[p(code,y,0 if q==0 else q,fs)]
    if q in (2,3): paths.append(p(code,y,q-1,fs))
    if q==4: paths.append(p(code,y,3,fs))
    rows=[]
    for path in paths:
        raw=load(path)
        if raw:
            rows.extend([r for r in raw if r.get('sj_div') in (None,'CF') and ('유형자산' in str(r.get('account_nm','')) or 'PurchaseOfPropertyPlantAndEquipment' in str(r.get('account_id','')))])
    def selected(raw):
        return fin_truth.select_cf_total(raw, 'capex', allow_cip_addon=True, allow_capitalized_borrowing_cost=True)
    current=load(paths[0]); cur=selected(current) if current else None
    if not cur: return None,paths,rows,kind
    cur_value=float(str(cur.get('thstrm_amount')).replace(',','')) if cur.get('thstrm_amount') not in (None,'') else None
    if cur_value is None: return None,paths,rows,kind
    if q==0: value=cur_value
    elif q==1: value=cur_value
    else:
        prior=load(paths[1]); prev=selected(prior) if prior else None
        prev_value=float(str(prev.get('thstrm_amount')).replace(',','')) if prev and prev.get('thstrm_amount') not in (None,'') else None
        value=None if prev_value is None else abs(cur_value)-abs(prev_value)
    return value,paths,rows,kind
def main():
    src=json.loads(SRC.read_text()); rows=[r for r in src['rows'] if r.get('classification')=='추가 조사 전혀 없음']
    assert len(rows)==24
    k=[]
    for r in rows:
        code,y,q,fs,field=r['stock_code'],r['year'],r['quarter'],r['report_type'],r['field']
        value,paths,accounts,kind=calc(code,y,q,fs); policy=value; exists=[x.exists() for x in paths]
        body=code in BODY_HOLD
        if body: cls='body_extraction_required'; policy=None; reason='기존 본문 현금흐름표 추출 경로 보류 종목'
        elif not all(exists): cls='policy_unavailable_raw_missing'; policy=None; reason='필요 원문 파일 없음'
        elif value is None: cls='policy_unavailable'; policy=None; reason='fin_truth.expected_krw가 None'
        elif r['db_value'] is None and abs(value-r['fnguide_value'])<=2_000_000: cls='db_null_fill_candidate'; reason='DB NULL, 정책값=FnGuide 허용오차'
        elif abs(value-r['fnguide_value'])<=2_000_000 and r['db_value'] is not None and abs(r['db_value']-value)>2_000_000: cls='db_error'; reason='정책값=FnGuide, DB 불일치'
        elif r['db_value'] is not None and abs(r['db_value']-value)<=2_000_000 and abs(value-r['fnguide_value'])>2_000_000: cls='definition_difference_candidate'; reason='DB=정책값, FnGuide만 불일치'
        else: cls='all_three_differ'; reason='정책값·DB·FnGuide 모두 불일치'
        k.append({'key':[code,y,q,fs,field],'db_value':r['db_value'],'policy_value':policy,'policy_value_raw':value,'fnguide_value':r['fnguide_value'],'policy_kind':kind,'raw_paths':[str(x) for x in paths],'raw_exists':exists,'accounts':accounts,'classification':cls,'reason':reason})
    counts={}
    for r in k:counts[r['classification']]=counts.get(r['classification'],0)+1
    assert len(k)==24 and sum(counts.values())==24
    doc={'task':'C-123','read_only':True,'db_access':False,'api_calls':0,'input':str(SRC.relative_to(ROOT)),'input_count':24,'classification_counts':counts,'rows':k,'candidate_file':None,'approval_request':None}
    doc['result_hash']=hashlib.sha256(json.dumps(k,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest();OUT.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'count':len(k),'counts':counts,'result_hash':doc['result_hash'],'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
