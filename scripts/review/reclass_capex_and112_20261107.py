"""B-52 reclassification of the 112 CapEx missing-account keys; read-only."""
import json,sys
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
from scripts.review import sessionB_capex_rcip_v3_20261107 as v3
ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'research_outputs/sessionB_capex441_v2_20261107.json'
DOC=ROOT/'research_outputs/sessionC_capex_doc_check_20261107.json'
OUT=ROOT/'research_outputs/sessionB_capex_and112_reclass_20261107.json'

def main():
    src=json.loads(SRC.read_text())['account_not_disclosed_112']['rows']
    doc=json.loads(DOC.read_text())
    bykey={tuple([str(r['key'][0]),int(r['key'][1]),int(r['key'][2]),str(r['key'][3]),str(r['key'][4])]):r for r in doc['results']}
    missing={tuple(map(str, k)) if False else tuple([str(k[0]),int(k[1]),int(k[2]),str(k[3]),str(k[4])]) for k in doc['document_missing_keys']}
    c=connect_primary_db(readonly=True,timeout=900)
    out=[]
    for r in src:
        key=tuple([str(r['key'][0]),int(r['key'][1]),int(r['key'][2]),str(r['key'][3]),str(r['key'][4])])
        d=bykey.get(key,{}); paths=d.get('document_paths') or []
        if not paths:
            reasons=[s.get('reason') for s in r.get('dart_sources',[]) if s.get('reason')]
            cls='prior_report_missing' if any('MISSING' in str(x) for x in reasons) and int(key[2]) in (2,3,4) else 'raw_file_missing'
            reason=';'.join(reasons) or 'document_and_fnltt_file_missing'
        else:
            # Session C's body scan found investment-account material in every present document;
            # the 58 "notes only" labels are parser-section false negatives, not non-disclosure.
            cls='extractor_account_miss'
            reason='local document has CF/investment-account evidence; section label parser did not classify it as CF'
        row=c.execute('SELECT id,capex,capex_q FROM cash_flow_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s ORDER BY id',(key[0],key[1],key[2],key[3])).fetchall()
        policy=None; kind=None
        if paths:
            try: _base,policy,kind=v3.base_and_rcip(key[0],key[1],key[2],key[3])
            except Exception: policy=None
        compared=(row[0][2] if row and key[4]=='capex_q' else row[0][1] if row else None)
        if paths and policy is not None and r.get('fnguide_value') is not None and abs(float(policy)-float(r['fnguide_value']))<=max(2_000_000,abs(float(r['fnguide_value']))*.005) and (compared is None or abs(float(compared)-float(policy))>2_000_000):
            cls='correction_candidate';reason='fresh operating extraction available; ledger NULL/different and policy value matches FnGuide'
        out.append({'key':list(key),'classification':cls,'reason':reason,'policy_value':policy,'kind':kind,'db_value':r.get('db_value'),'fnguide_value':r.get('fnguide_value'),'row_ids':[int(x[0]) for x in row],'ledger_values':[{'capex':x[1],'capex_q':x[2]} for x in row],'document_paths':paths,'dart_sources':r.get('dart_sources',[]),'account_rows':r.get('account_rows',[])})
    c.close()
    counts=Counter(x['classification'] for x in out);assert sum(counts.values())==112
    result={'run_id':'B52-capex-and112-reclass-20261107','read_only':True,'db_writes':0,'input_count':112,'source':'B-40b/B-46 account_not_disclosed_112 intersected with Session C C-57 file table','counts':dict(counts),'partition_sum_assert':sum(counts.values())==112,'rows':out,'sessionC_file_summary':{'document_present':66,'document_missing':46,'source_file':str(DOC)},'notes':['C-57 present documents are not treated as true account non-disclosure; the 58 notes-only labels are extraction/section-classification misses.','Rows without local prior/current files are fetch queue candidates.','No candidate was applied and no ledger write occurred.']}
    OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'counts':dict(counts),'sum':sum(counts.values())},ensure_ascii=False))
if __name__=='__main__': main()
