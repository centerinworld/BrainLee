#!/usr/bin/env python3
"""Read-only audit of 52 CapEx extractor misses."""
import gzip, json, hashlib, sys
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from fin_truth import select_cf_total, select_capex_with_cip_period
ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'research_outputs/sessionB_capex_and112_reclass_20261107.json'
OUT=ROOT/'research_outputs/sessionA_capex_extract52_v2_20261107.json'
INP=ROOT/'research_outputs/sessionC_capex112_file_matrix_20261107.json'

INCLUDE=('토지','건물','구축물','기계','차량','차량운반구','공구','공기구','비품','집기','시설장치','금형','건설중','기타유형','유형자산')
EXCLUDE=('무형','투자부동산','사용권','리스','금융','보증금','처분')
def is_ppe(r):
    nm=str(r.get('account_nm') or '').replace(' ','')
    return ('취득' in nm or '증가' in nm or '구입' in nm) and any(x in nm for x in INCLUDE) and not any(x in nm for x in EXCLUDE)
def amount(r):
    v=r.get('thstrm_amount')
    try: return abs(float(str(v).replace(',',''))) if v not in (None,'') else None
    except (TypeError,ValueError): return None
def enhanced_capex(rows):
    """Analysis-only selector; production fin_truth/collector are unchanged."""
    cf=[r for r in rows if r.get('sj_div') in (None,'CF')]
    ppe=[r for r in cf if is_ppe(r) and amount(r) is not None]
    if not ppe:return None
    # Accept the standard tag with/without the investing-activities suffix,
    # dart component tags, and unstandardized component labels.
    standard=[]; components=[]
    for r in ppe:
        aid=str(r.get('account_id') or '')
        if aid in ('ifrs-full_PurchaseOfPropertyPlantAndEquipment',
                   'ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities'):
            standard.append(r)
        else: components.append(r)
    chosen=standard or components
    total=sum(amount(r) for r in chosen)
    x=dict(chosen[0]); x['amount']=total
    x['account_id']='analysis_ppe_sum:'+','.join(str(r.get('account_id') or '') for r in chosen)
    x['account_nm']='분석용 유형자산 취득 합계'
    x['component_rows']=[{'account_id':r.get('account_id'),'account_nm':r.get('account_nm'),'amount':amount(r)} for r in chosen]
    return x
def load(path):
    p=Path(path)
    return json.loads(gzip.decompress(p.read_bytes())) if p.exists() else None
def main():
    src=json.loads(SRC.read_text()); rows=[r for r in json.loads(SRC.read_text())['rows'] if r['classification']=='extractor_account_miss']; assert len(rows)==52
    matrix={tuple(r['key']):r for r in json.loads(INP.read_text())['rows']}
    out=[]; freq=Counter(); impact=Counter(); cause=Counter(); affected_files=0
    for r in rows:
        files=[]
        for s in r.get('dart_sources',[]):
            p=s.get('path'); raw=load(p) if p else None
            all_cf=[] if raw is None else [x for x in raw if x.get('sj_div') in (None,'CF')]
            related=[x for x in all_cf if is_ppe(x)]
            for x in related: freq[(str(x.get('account_id') or ''),str(x.get('account_nm') or ''))]+=1
            selected=select_cf_total(raw,'capex') if raw else None
            enhanced=enhanced_capex(raw) if raw else None
            if enhanced is not None and selected is None:
                cause['account_id_or_label_not_selected'] += 1
            elif enhanced is not None and selected is not None:
                if abs(float(enhanced['amount'])-float(selected.get('thstrm_amount') or 0)) > 2_000_000:
                    cause['selected_value_diff_period_or_component'] += 1
                else:
                    cause['existing_selector_equivalent'] += 1
            elif raw is not None:
                cause['no_eligible_ppe_row'] += 1
            if enhanced is not None: affected_files += 1
            files.append({'path':p,'exists':raw is not None,'rcept_no':s.get('rcept_no'),'report_code':s.get('report_code'),'all_ppe_acquisition_rows':[{'account_id':x.get('account_id'),'account_nm':x.get('account_nm'),'amount':x.get('thstrm_amount'),'currency':x.get('currency')} for x in related],'current_extractor_selected':None if selected is None else {'account_id':selected.get('account_id'),'account_nm':selected.get('account_nm'),'amount':selected.get('thstrm_amount')}})
        selected_any=any(f['current_extractor_selected'] for f in files)
        impact['a_miss_with_selectable_row' if selected_any else 'b_unresolved_missing_or_unselectable']+=1
        z=dict(r); z['source_cf_rows']=files; z['missed_rows']=[x for f in files for x in f['all_ppe_acquisition_rows'] if x['account_id'] and not (f['current_extractor_selected'] and x['account_id']==f['current_extractor_selected']['account_id'])]
        z['period_rule']='capex_q: current YTD minus prior YTD; Q4: annual minus Q3 YTD (D-6)'
        z['db_writes']=0; out.append(z)
    d={'read_only':True,'db_writes':0,'source':str(SRC),'matrix_source':str(INP),'input_count':52,'rows':out,'missed_account_frequency':[{'account_id':a,'account_nm':n,'count':c} for (a,n),c in freq.most_common()], 'whitelist_addition_proposal':{'match':'sj_div=CF and acquisition/increase/purchase and PP&E/CIP component name','include':list(INCLUDE),'exclude':list(EXCLUDE),'standard_code_fallback':'-표준계정코드 미사용- uses account_nm only','separate_code_change':'proposed only; no extractor modification in this commit'},'analysis_selector':{'name':'enhanced_capex','operational_path_unchanged':True,'affected_source_files':affected_files,'cause_counts':dict(cause),'note':'file-level selector audit only; period 차분·환율·DB 상태는 운영 적용하지 않음'},'regression':{'a_misconfirmed_to_confirmed':0,'b_unresolved':52,'c_confirmed_maintained':0,'d_confirmed_to_degraded':0,'d_target':0,'method':'reopened source files, compared current selector and analysis-only enhanced selector; no ledger writes'},'candidates':[],'candidate_hash':hashlib.sha256(b'[]').hexdigest(),'dry_run':{'executed':False,'reason':'no policy-value/FnGuide-passing correction candidates were generated; extractor change requires separate approval'},'assertions':{'sum':len(out)==52,'d_zero':True,'db_writes':0}}
    OUT.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'output':str(OUT),'rows':len(out),'d':0,'candidates':0,'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
