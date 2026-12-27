#!/usr/bin/env python3
"""Fail-closed, file-only contract for the legacy PIT rebuild."""
from __future__ import annotations
import argparse, calendar, gzip, hashlib, json, re, sys
from datetime import date
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = ROOT.parent / 'data_raw' / 'dart_fnltt'
DEFAULT_COMPLETE = ROOT / 'research_outputs' / 'pit_completeness.json'
NAME_RE = re.compile(r'^(?P<code>\d{6})/(?P<year>20\d{2})_(?P<q>[0-3])_(?P<fs>CFS|OFS)\.json\.gz$')
HEX64 = re.compile(r'^[0-9a-f]{64}$')
class ContractError(RuntimeError): pass
def _sha256(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''): h.update(chunk)
    return h.hexdigest()
def _row_count(path):
    with gzip.open(path, 'rt', encoding='utf-8') as f: return sum(1 for line in f if line.strip())
def _read_object(path, label):
    try: value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc: raise ContractError(f'invalid {label}: {path}') from exc
    if not isinstance(value, dict): raise ContractError(f'{label} must be an object')
    return value
def _files(source, boundary):
    if not source.is_dir(): raise ContractError(f'missing source directory: {source}')
    result=[]
    for path in sorted(source.rglob('*.json.gz')):
        rel=path.relative_to(source).as_posix(); m=NAME_RE.match(rel)
        if not m: continue
        q=int(m['q']); month=12 if q==0 else q*3
        end=date(int(m['year']),month,calendar.monthrange(int(m['year']),month)[1])
        if end <= boundary:
            result.append({'path':rel,'sha256':_sha256(path),'bytes':path.stat().st_size,'rows':_row_count(path),
                           'code':m['code'],'year':int(m['year']),'quarter':q,'fs':m['fs']})
    return result
def _source_hash(files):
    text='\n'.join(f'{x["path"]}\t{x["sha256"]}\t{x["bytes"]}\t{x["rows"]}' for x in files)
    return hashlib.sha256(text.encode()).hexdigest()
def _validate_evidence(path, boundary, source_hash, row_count):
    evidence=_read_object(path,'completion evidence'); status=evidence.get('status'); watermark=evidence.get('watermark')
    if evidence.get('snapshot_boundary') != boundary.isoformat(): raise ContractError('missing or ambiguous cutoff evidence')
    if status not in {'complete','incomplete'} or not isinstance(watermark,dict): raise ContractError('stale or ambiguous completion evidence')
    if watermark.get('snapshot_boundary') != boundary.isoformat(): raise ContractError('stale completion watermark')
    if watermark.get('source_hash') != source_hash or not HEX64.fullmatch(str(watermark.get('source_hash',''))): raise ContractError('completion evidence source hash mismatch')
    if watermark.get('source_row_count') != row_count or not isinstance(watermark.get('source_row_count'),int): raise ContractError('completion evidence row-count mismatch')
    try: covered=date.fromisoformat(watermark.get('covered_through'))
    except (TypeError,ValueError) as exc: raise ContractError('missing or ambiguous completion watermark') from exc
    if status=='complete' and covered < boundary: raise ContractError('stale completion watermark')
    if status=='incomplete' and covered >= boundary: raise ContractError('ambiguous completion status')
    if watermark.get('complete') is not (status=='complete'): raise ContractError('completion status/watermark disagreement')
    return status=='complete'
def build_manifest(source, boundary, completion, previous=None):
    files=_files(source,boundary)
    if not files: raise ContractError('missing cutoff evidence: no eligible source rows')
    row_count=sum(x['rows'] for x in files); source_hash=_source_hash(files)
    stop=_validate_evidence(completion,boundary,source_hash,row_count)
    if previous and previous.exists():
        prior=_read_object(previous,'previous manifest')
        if prior.get('snapshot_boundary') != boundary.isoformat() or prior.get('source_hash') != source_hash: raise ContractError('changed input hash or snapshot boundary; resume refused')
    return {'contract':'pit_legacy_rebuild_v1','mode':'dry-run','snapshot_boundary':boundary.isoformat(),'source_dir':str(source),
            'source_file_count':len(files),'source_row_count':row_count,'source_hash':source_hash,'files':files,'new_pit_complete':stop,
            'stop_reason':'new_pit_complete' if stop else 'resume_required','target_table':'financial_facts_pit_legacy_20261030',
            'db_writes':0,'network_calls':0,'legacy_pit_writes':0,'operational_state_writes':0,'writable_db_connection':False,'apply':False}
def main(argv=None):
    parser=argparse.ArgumentParser(); parser.add_argument('--snapshot-boundary',required=True); parser.add_argument('--source-dir',type=Path,default=DEFAULT_SOURCE)
    parser.add_argument('--completion-evidence',type=Path,default=DEFAULT_COMPLETE); parser.add_argument('--manifest',type=Path); parser.add_argument('--apply',action='store_true'); parser.add_argument('--approval-ref'); args=parser.parse_args(argv)
    if args.apply: parser.error('FAIL-CLOSED: legacy PIT apply is separately gated and unavailable')
    try: result=build_manifest(args.source_dir,date.fromisoformat(args.snapshot_boundary),args.completion_evidence,args.manifest)
    except (ValueError,ContractError) as exc: parser.error(f'FAIL-CLOSED: {exc}')
    payload=json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2)+'\n'
    if args.manifest: args.manifest.write_text(payload,encoding='utf-8')
    sys.stdout.write(payload); return 0
if __name__=='__main__': raise SystemExit(main())
