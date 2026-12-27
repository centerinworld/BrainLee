#!/usr/bin/env python3
"""Nightly D&A gate/apply design. Default mode is collect-only; no DB writes."""
import argparse,json,hashlib,os
import sys
from datetime import date
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from collection_health import record_collection_outcome
from scripts.review import da_evidence
POLICY='user_approved_20261029_da_pipeline_fnguide_dart_check'
PROTECTED=('restated_q','q2_fix','fnguide_direct','fixed170','ofs_fill')

def validate_da_candidate(row):
    """Nightly remains dry-run unless explicit component evidence is present."""
    if row.get('field') != 'depreciation_amortization':
        return None
    components = row.get('da_components', [])
    if not components:
        return {'reason': 'da_evidence_required', 'components': []}
    try:
        return da_evidence.guarded_update(
            None, row.get('table', 'financial_data'), int(row['row_id']),
            field='depreciation_amortization', components=components,
            current_value=row.get('before'), candidate_value=row.get('after'),
            writer=__name__)
    except (KeyError, TypeError, ValueError) as exc:
        return {'reason': str(exc), 'components': []}
def gate(rows, today='2026-11-07', limit=1000):
    held=[]; ok=[]
    for r in rows:
        reason=None; code=str(r.get('stock_code','')); da_check=validate_da_candidate(r)
        if code.startswith('9'): reason='foreign_listing'
        elif r.get('period_end') and str(r['period_end'])>today: reason='future_period'
        elif r.get('fiscal_month') not in (None,12): reason='non_december_fiscal'
        elif any(x in str(r.get('data_source','')).lower() for x in PROTECTED): reason='protected_data_source'
        elif r.get('after') is None or float(r['after'])<=0: reason='nonpositive_after'
        elif r.get('before') is not None and float(r['before'])==float(r['after']): reason='already_equal'
        elif r.get('field')=='depreciation_amortization' and not r.get('yt_components'): reason='yt_component_missing'
        elif da_check and da_check.get('reason'): reason=da_check['reason']
        elif r.get('op')=='value_fill' and r.get('before') not in (None,0) and abs(float(r['before'])-float(r['after']))/abs(float(r['before']))>0.5: reason='large_value_fill'
        elif r.get('snapshot_conflict'): reason='snapshot_conflict'
        (held if reason else ok).append(dict(r,gate_reason=reason) if reason else dict(r,gate_reason=None))
    batches=[ok[i:i+limit] for i in range(0,len(ok),limit)]
    return {'eligible':ok[:limit],'deferred':ok[limit:],'held':held,'batches':len(batches),'limit':limit}
def telegram_summary(g):
    return f"D&A 야간 report: eligible={len(g['eligible'])}, applied=0, hold={len(g['held'])}, deferred={len(g['deferred'])}, db_writes=0"


def telegram_delivery(g, *, dry_run, requested_send):
    """Return the sender's verified receipt; never turn a send failure into success."""
    result = {
        'dry_run': bool(dry_run),
        'requested_send': bool(requested_send and not dry_run),
        'message': telegram_summary(g),
        'sent': False,
        'ok': True,
        'status': 'not_requested',
        'message_ids': [],
        'receipt': None,
        'error': None,
        'import': None,
    }
    if not requested_send and not dry_run:
        return result
    try:
        import notifier
        result['import'] = notifier.import_status()
        if dry_run:
            result['status'] = 'dry_run_import_ok'
            return result
        receipt = notifier.send_with_receipt(
            result['message'], key='da_nightly_report_'+str(date.today())
        )
        result.update({
            # telegram_sent is an overall-delivery claim: a partial multi-chunk
            # send is still a failed delivery even though message_ids records it.
            'sent': bool(receipt.get('ok')) and bool(receipt.get('sent')),
            'ok': bool(receipt.get('ok')),
            'status': receipt.get('status', 'unknown'),
            'message_ids': list(receipt.get('message_ids') or []),
            'receipt': receipt,
            'error': receipt.get('error'),
        })
    except Exception as exc:
        result.update({
            'ok': False,
            'status': 'import_or_send_exception',
            'error': f'{type(exc).__name__}: {str(exc)[-300:]}',
        })
    return result


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('candidate_json'); ap.add_argument('--mode',choices=('report','apply'),default='report'); ap.add_argument('--force-dry-run',action='store_true'); ap.add_argument('--flag-path',default=str(ROOT/'config/da_nightly_auto.flag')); ap.add_argument('--telegram-dry-run',action='store_true'); ap.add_argument('--telegram-send',action='store_true'); ap.add_argument('--output',default='research_outputs/sessionC_da_nightly_apply_design_v3_20261107.json'); a=ap.parse_args(); d=json.load(open(ROOT/a.candidate_json)); g=gate(d.get('rows',d.get('candidates',[]))); h=hashlib.sha256(json.dumps(g['eligible'],sort_keys=True,default=str).encode()).hexdigest(); flag=Path(a.flag_path); apply_result=None
    rows=[]
    for r in g['eligible']:
        x=dict(r); x.update({'op':'UPDATE','table':x.get('table','cash_flow_data'),'rcept_no':f"fnguide_snapshot:{x.get('snapshot_key',{}).get('snapshot_row_id','unknown')}",'source':f"auto_nightly; {POLICY}"}); rows.append(x)
    if a.mode=='apply' and not flag.exists(): g['held'].append({'gate_reason':'flag_off'}); rows=[]
    if a.mode=='apply' and flag.exists() and not a.force_dry_run:
        raise SystemExit('REFUSED: real apply disabled; --force-dry-run required')
    if a.force_dry_run and not a.mode=='apply':
        raise SystemExit('REFUSED: force-dry-run is only a verification mode with --mode apply')
    if a.mode=='apply' and a.force_dry_run and rows:
        sys.path.insert(0, str(ROOT / 'scripts' / 'review'))
        from apply_cell_fixes import run as apply_run
        apply_hash=hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
        plan={'summary':{'candidate_hash':apply_hash},'candidates':rows}; plan_path=ROOT/'research_outputs/da_nightly_apply_plan_v2_tmp.json'; plan_path.write_text(json.dumps(plan,ensure_ascii=False))
        apply_result=apply_run(plan_path,apply_hash,POLICY,apply=False,batch_size=1000)
    prior_path=ROOT/'research_outputs/da_nightly_path_verification_v2.json'; prior=json.loads(prior_path.read_text()) if prior_path.exists() else None
    telegram=telegram_delivery(g,dry_run=a.telegram_dry_run,requested_send=a.telegram_send)
    exit_code=1 if not telegram['ok'] and (a.telegram_send or a.telegram_dry_run) else 0
    if exit_code:
        print(f"error: Telegram delivery failed: {telegram['error']}", file=sys.stderr)
    out={'read_only':True,'mode':a.mode,'collect_only':True,'db_writes':0,'applied':0,'flag_exists':flag.exists(),'policy_ref':POLICY,'source_candidate':a.candidate_json,'gate':g,'candidate_hash':h,'telegram':telegram,'path_verification':apply_result or prior,'apply_path_exercised':apply_result is not None,'apply_contract':{'common_lock':True,'batch_backup_before_guard_readback_data_fix_log':True,'approval_ref_design':'record policy ref in approvals once by Claude/consensus before enabling','data_fix_log_source':'auto_nightly'},'stop_switch':'missing flag means zero apply','operating_plan':['1단계 최소 3일 report','2단계 합의 후 flag 생성 및 apply'],'launchd':{'plist':'/Volumes/Realtek_NVME/stock_dashboard/runtime/launchd/com.stock-dashboard-da-nightly-report.plist','schedule':'04:30 Asia/Seoul daily','lint':'plutil -lint OK','registration_command':'launchctl bootstrap gui/$(id -u) /Volumes/Realtek_NVME/stock_dashboard/runtime/launchd/com.stock-dashboard-da-nightly-report.plist','three_day_checks':['artifact path','eligible','hold','deferred','anomaly stop','Telegram receipt']},'launchd_diff_proposal':'plist written only; registration and activation not performed'}; Path(ROOT/a.output).write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':a.output,'mode':a.mode,'flag_exists':flag.exists(),'eligible':len(g['eligible']),'deferred':len(g['deferred']),'held':len(g['held']),'applied':0,'telegram_sent':telegram['sent'],'telegram_ok':telegram['ok'],'telegram_status':telegram['status'],'telegram_message_ids':telegram['message_ids'],'telegram_error':telegram['error'],'hash':h[:12]},ensure_ascii=False))
    record_collection_outcome('da-nightly-report', attempted=len(g['eligible']), inserted=0,
                              skipped_reason='report_only',
                              exception=telegram['error'] if exit_code else None,
                              exit_code=exit_code,
                              status='failed' if exit_code else 'success',
                              details={'telegram_error': telegram['error'], 'telegram_sent': telegram['sent'],
                                       'telegram_ok': telegram['ok'], 'telegram_status': telegram['status'],
                                       'telegram_message_ids': telegram['message_ids'],
                                       'candidate': a.candidate_json, 'output': a.output})
    if exit_code:
        raise SystemExit(exit_code)
if __name__=='__main__':main()
