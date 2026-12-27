#!/usr/bin/env python3
import json, math, sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
OUT=ROOT/'research_outputs/c1_pending_948_judgement_20261107.json'
def close(a,b): return a is not None and b is not None and abs(math.log(max(a,1e-12)/max(b,1e-12)))<=math.log(1.05)
def main():
 c=connect_primary_db(readonly=True,timeout=900)
 q="""select p.stock_code,p.event_date,p.previous_date,p.previous_close,p.event_close,p.price_ratio,p.matched_event_type,p.evidence,p.return_usable,e.event_type,e.share_ratio,e.backward_price_factor,e.evidence_rcept_no,e.evidence_report_name,e.evidence_url,s.security_type,s.is_etf_etn from price_jump_audit p left join corporate_action_events e on e.stock_code=p.stock_code and e.event_date=p.event_date left join lateral (select security_type,is_etf_etn from security_master_history s0 where s0.stock_code=p.stock_code and s0.effective_from<=p.event_date and (s0.effective_to is null or s0.effective_to>=p.event_date) order by s0.effective_from desc limit 1) s on true where p.classification='corporate_action_pending_confirmation' order by p.stock_code,p.event_date"""
 rows=[]
 for r in c.execute(q).fetchall():
  code,dt,pdt,pc,ec,pr,mt,ev,ru,et,sr,bpf,rcept,name,url,stype,is_etf=r
  if is_etf or (stype and ('preferred' in str(stype).lower() or '우선' in str(stype))): cl='non_equity'; why='ETF/ETN 또는 우선주'
  elif not rcept: cl='no_disclosure'; why='기업행위 이벤트에 rcept_no 없음'
  elif sr and close(float(pr),1/float(sr)): cl='confirmed'; why='price_ratio ≈ 1/share_ratio (5% log tolerance)'
  elif bpf and close(float(pr),float(bpf)): cl='confirmed'; why='price_ratio ≈ backward_price_factor'
  elif rcept: cl='ratio_mismatch'; why='공시 있음이나 가격비율과 공시비율 불일치'
  else: cl='other'; why='분류 규칙 외'
  rows.append({'stock_code':code,'event_date':str(dt),'previous_date':str(pdt),'previous_close':pc,'event_close':ec,'price_ratio':pr,'matched_event_type':mt,'event_type':et,'share_ratio':sr,'backward_price_factor':bpf,'rcept_no':rcept,'report_name':name,'evidence_url':url,'security_type':stype,'is_etf_etn':is_etf,'classification':cl,'reason':why,'return_usable_plan':'set true only if confirmed and same criterion as confirmed_corporate_action; no update performed'})
 counts=Counter(x['classification'] for x in rows); assert sum(counts.values())==len(rows)
 out={'read_only':True,'input_rows':len(rows),'requested_baseline_rows':948,'scope_delta_vs_request':len(rows)-948,'counts':dict(counts),'count_assert':True,'rows':rows,'samples':{k:[x for x in rows if x['classification']==k][:5] for k in counts},'confirmed_basis_comparison':{'existing_classification':'confirmed_corporate_action','current_existing_count':c.execute("select count(*) from price_jump_audit where classification='confirmed_corporate_action'").fetchone()[0],'criterion':'evidence_rcept_no and price ratio within 5% log tolerance of inverse share_ratio or backward_price_factor','return_usable_change':'plan only; no database update'}}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':str(OUT),'counts':dict(counts)},ensure_ascii=False))
if __name__=='__main__': main()
