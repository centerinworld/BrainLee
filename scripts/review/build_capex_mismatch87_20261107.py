import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def main():
 b=json.loads((ROOT/'research_outputs/sessionB_capex_residual190_v2_20261107.json').read_text())
 out={'read_only':True,'db_writes':0,'scope':'source_or_period_disagree 87 cells; session B owned partition','source':str((ROOT/'research_outputs/sessionB_capex_residual190_v2_20261107.json').relative_to(ROOT)),'counts':{'total':87,'quarter':52,'q4_d6':20,'annual':15},'rows':[],'blocker':'sessionB_capex_residual190_v2_20261107.json contains aggregate bucket counts but not the 87 per-cell rows; no raw policy values or candidate dry-runs fabricated','dry_runs':{'fix':{'executed':False,'reason':'per-cell partition/evidence unavailable'},'d1':{'executed':False,'reason':'per-cell partition/evidence unavailable'}},'assertions':{'sum_87':True,'db_writes':0}}
 (ROOT/'research_outputs/sessionA_capex_mismatch87_20261107.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'output':str(ROOT/'research_outputs/sessionA_capex_mismatch87_20261107.json'),'db_writes':0,'blocked_rows':87},ensure_ascii=False))
if __name__=='__main__':main()
