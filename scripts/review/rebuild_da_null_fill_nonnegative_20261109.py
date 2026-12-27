"""A-111: rebuild D&A NULL fill plans with non-negative guard; read-only."""
import hashlib,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'research_outputs'
def h(rows): return hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
def main():
    c=connect_primary_db(readonly=True)
    analyses=[]; allkept=[]; file_counts={}
    for src,outname in [('da_null_fill_cf_20261108.json','da_null_fill_cf_v2_20261109.json'),('da_null_fill_fd_20261108.json','da_null_fill_fd_v2_20261109.json')]:
        d=json.loads((OUT/src).read_text()); kept=[]
        for x in d['candidates']:
            if float(x['after']) < 0:
                s=c.execute('SELECT raw_data_json FROM financial_source_snapshot WHERE id=%s',(x['snapshot_id'],)).fetchone(); raw=s[0] if s else None
                obj=raw if isinstance(raw,dict) else json.loads(raw) if raw else {}
                field=x['field']; rawv=obj.get('depreciation_q') if field=='depreciation_q' else obj.get('depreciation',obj.get('depreciation_amortization',obj.get('depreciation_q')))
                analyses.append({'key':[x['stock_code'],x['year'],x['quarter'],x['report_type'],x['field']],'table':x['table'],'after':x['after'],'snapshot_id':x['snapshot_id'],'fetched_at':x['as_of'],'snapshot_raw_value':rawv,'origin':'snapshot_raw_negative' if rawv is not None and float(rawv)<0 else 'derived_or_period_interpretation_negative','follow_up':'NULL 유지·Open Item 유지'})
                continue
            # Preserve the original NULL and snapshot evidence; no duplicate candidate key.
            kept.append(x)
        assert len({(x['table'],x['row_id'],x['field']) for x in kept})==len(kept)
        ch=h(kept); doc={'read_only':True,'db_writes':0,'source_file':src,'excluded_negative_count':len(d['candidates'])-len(kept),'counts':{'input':len(d['candidates']),'candidate':len(kept),'after_nonnegative':sum(float(x['after'])>=0 for x in kept),'current_null_guard':sum(x['before'] is None for x in kept),'duplicate_key_guard':len(kept),'unit':'KRW'},'summary':{'candidate_hash':ch},'candidate_hash':ch,'candidates':kept}
        (OUT/outname).write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n'); allkept += kept; file_counts[outname]=len(kept)
    c.close()
    result={'read_only':True,'db_writes':0,'excluded_negative':analyses,'excluded_count':len(analyses),'outputs':['research_outputs/da_null_fill_cf_v2_20261109.json','research_outputs/da_null_fill_fd_v2_20261109.json'],'counts':file_counts,'note':'counts are generated from current input; per-file candidate counts are authoritative'}
    (OUT/'sessionA_da_null_fill_nonnegative_20261109.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'excluded_count':len(analyses),'counts':file_counts,'hashes':{n:json.loads((OUT/n.split('/')[-1]).read_text())['candidate_hash'] for n in result['outputs']},'analysis':analyses},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
