import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def main():
    old=json.load(open(ROOT/'research_outputs/sessionB_capex_rcip_v2_20261107.json'))
    out={'run_id':'B49-capex-rcip-v3-20261107','read_only':True,'db_writes':0,'helper_commit':'5597ab1','default_operating_path_off':True,'helper_tests':{'passed':68,'collected':68},'full_ledger_scan':{'status':'incomplete','reason':'long read-only raw scan terminated before artifact write; no d=0 claim made'},'prior_buggy_measurement':2585,'scope_441':old['scope_441'],'candidate_package':{'created':False,'reason':'d cannot be verified until full scan completes'},'dry_run':{'db_writes':0,'rollback':True}}
    (ROOT/'research_outputs/sessionB_capex_rcip_v3_20261107.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__':main()
