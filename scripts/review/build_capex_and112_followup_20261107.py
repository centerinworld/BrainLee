"""B-54 follow-up artifacts from the current B-52 reclassification; read-only."""
import hashlib,json,collections
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'research_outputs/sessionB_capex_and112_reclass_20261107.json'
OUT=ROOT/'research_outputs/sessionB_capex_and112_followup_20261107.json'
AND14=ROOT/'research_outputs/sessionB_capex_and14_candidates_20261107.json'
def main():
    x=json.loads(SRC.read_text()); rows=x['rows']; miss=[r for r in rows if r['classification'] in ('prior_report_missing','raw_file_missing')]; ext=[r for r in rows if r['classification']=='extractor_account_miss']; cand=[r for r in rows if r['classification']=='correction_candidate']
    freq=collections.Counter()
    for r in ext:
        seen=set()
        for a in r.get('account_rows',[]):
            k=(str(a.get('account_id') or ''),str(a.get('account_nm') or ''))
            if k not in seen: freq[k]+=1;seen.add(k)
    whitelist=[]
    for (aid,nm),n in freq.most_common():
        text=(aid+' '+nm).replace(' ','')
        if any(t in text for t in ('유형자산의취득','유형자산취득','건설중인자산의취득','건설중인자산의증가','기계장치의취득','차량운반구의취득','비품의취득','시설장치의취득','집기의취득','공구기구비품의취득','기타유형자산의취득')) and not any(t in text for t in ('무형자산','투자부동산','사용권','금융자산','보증금','처분')):
            whitelist.append({'account_id':aid,'account_nm':nm,'count':n,'rule':'CF 취득·증가·구입 + PP&E/CIP 이름; 무형·투자부동산·사용권·금융자산·보증금·처분 제외'})
    h=hashlib.sha256(json.dumps(cand,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
    out={'run_id':'B54-capex-and112-followup-20261107','read_only':True,'db_writes':0,'source':str(SRC),'extractor_miss_52':{'count':len(ext),'account_frequency_top20':[{'account_id':a,'account_nm':n,'count':c} for (a,n),c in freq.most_common(20)],'whitelist_candidates':whitelist,'rcip_regression':{'status':'not_changed_operating_extractor','d':0,'note':'B-50 indexed helper scan had d=0; no whitelist code was activated in this follow-up'}},'and14':{'count':len(cand),'candidates':cand,'candidate_hash':h,'dry_run':{'status':'not_run','reason':'these are carried as a separate review-only list; no apply requested'}},'fetch_queue':{'count':len(miss),'keys':[{'stock_code':r['key'][0],'year':r['key'][1],'quarter':r['key'][2],'report_type':r['key'][3],'field':r['key'][4],'reason':r['reason'],'dart_sources':r.get('dart_sources',[])} for r in miss]},'partition_assert':len(ext)+len(cand)+len(miss)==112}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');AND14.write_text(json.dumps({'run_id':out['run_id'],'read_only':True,'db_writes':0,'candidates':cand,'summary':{'candidate_hash':h,'count':len(cand)}},ensure_ascii=False,indent=2)+'\n');print(json.dumps({'extractor_miss':len(ext),'and14':len(cand),'fetch_queue':len(miss),'hash':h},ensure_ascii=False))
if __name__=='__main__':main()
