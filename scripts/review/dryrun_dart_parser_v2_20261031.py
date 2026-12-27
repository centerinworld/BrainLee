"""Read-only full parser v2 dry-run with checkpoint logging."""
import ast, json, sys
from pathlib import Path
from datetime import datetime
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from collectors.dart_insider_collector import parse_insider_item
from scripts.collect_dart_dividends import parse_items
OUT=ROOT/'research_outputs'; LOG=OUT/'dart_parser_v2_dryrun_20261031.log'; RESULT=OUT/'dart_parser_v2_dryrun_20261031.json'
def log(s):
    with LOG.open('a') as f: f.write(datetime.now().isoformat()+' '+s+'\n')
def main():
    c=connect_primary_db(); out={'read_only':True,'parser_versions':{'insider':'insider_v2_raw_semantics','dividend':'dividend_v2_stock_kind_normalized'},'started_at':datetime.now().isoformat()}
    ir=c.execute('select rcept_no,stock_code,sp_stock_lmp_cnt,sp_stock_lmp_irds_cnt,sp_stock_lmp_irds_rate,raw_json from dart_insider_holdings').fetchall(); ic={'rows':len(ir),'changed_rows':0,'changed_stocks':set(),'parse_status':{'ok':0,'partial':0,'failed':0},'samples':[]}
    for i,r in enumerate(ir,1):
        d=dict(zip(['rcept_no','stock_code','sp_stock_lmp_cnt','sp_stock_lmp_irds_cnt','sp_stock_lmp_irds_rate','raw_json'],r))
        try: raw=ast.literal_eval(d['raw_json']); p=parse_insider_item(raw if isinstance(raw,dict) else d)
        except Exception: ic['parse_status']['failed']+=1; continue
        ic['parse_status']['ok']+=1
        old=d['sp_stock_lmp_irds_rate']; new=p['change_rate_pct']
        try: diff=old is not None and new is not None and abs(float(str(old).replace('%','').replace(',',''))-new)>0.005
        except Exception: diff=True
        if diff:
            ic['changed_rows']+=1; ic['changed_stocks'].add(d['stock_code'])
            if len(ic['samples'])<5: ic['samples'].append({'rcept_no':d['rcept_no'],'stock_code':d['stock_code'],'old':old,'new':new})
        if i%1000==0: log(f'insider {i}/{len(ir)} changed={ic["changed_rows"]}')
    dr=c.execute('select stock_code,fiscal_year,corp_code,raw_json,dps_krw,div_payout_pct,div_yield_pct from dart_dividends').fetchall(); dc={'rows':len(dr),'changed_rows':0,'changed_stocks':set(),'parse_status':{'ok':0,'partial':0,'failed':0},'samples':[]}
    for i,r in enumerate(dr,1):
        d=dict(zip(['stock_code','fiscal_year','corp_code','raw_json','dps_krw','div_payout_pct','div_yield_pct'],r))
        try: arr=json.loads(d['raw_json']); p=parse_items(arr,d['corp_code'],str(d['fiscal_year']))
        except Exception: dc['parse_status']['failed']+=1; continue
        status=p.get('parse_status','partial'); dc['parse_status'][status]=dc['parse_status'].get(status,0)+1
        if p.get('dps_krw') != d['dps_krw'] or p.get('div_payout_pct') != d['div_payout_pct'] or p.get('div_yield_pct') != d['div_yield_pct']:
            dc['changed_rows']+=1; dc['changed_stocks'].add(d['stock_code'])
            if len(dc['samples'])<5: dc['samples'].append({'stock_code':d['stock_code'],'year':d['fiscal_year'],'old':{'dps':d['dps_krw'],'payout':d['div_payout_pct'],'yield':d['div_yield_pct']},'new':{'dps':p.get('dps_krw'),'payout':p.get('div_payout_pct'),'yield':p.get('div_yield_pct')}})
        if i%500==0: log(f'dividend {i}/{len(dr)} changed={dc["changed_rows"]}')
    ic['changed_stocks']=len(ic['changed_stocks']); dc['changed_stocks']=len(dc['changed_stocks']); out.update({'insider':ic,'dividend':dc,'finished_at':datetime.now().isoformat()}); RESULT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); log('complete '+json.dumps({'insider':ic['changed_rows'],'dividend':dc['changed_rows']})); print(json.dumps(out,ensure_ascii=False))
if __name__=='__main__': main()
