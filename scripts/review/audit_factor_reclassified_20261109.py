"""Read-only C-104 audit of factor rows against local DART major-report evidence."""
from __future__ import annotations

import hashlib, json, random, re, sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from db_compat import connect_primary_db

ROOT = Path('/Volumes/Realtek_NVME/stock_dashboard')
INPUT = ROOT / 'runtime/research_outputs/session1_factor_reclassified_20261109.json'
OUT = ROOT / 'runtime/research_outputs/sessionC_factor_reclassified_audit_20261109.json'
RAW = ROOT / 'data_raw/dart_major_reports'
SEED = 20261109
REQUIRED = {
    ('000300','2024-10-25'), ('001260','2012-03-16'), ('001260','2013-02-15'),
    ('001260','2015-03-20'), ('001440','2012-11-08'), ('001470','2016-05-13'),
    ('001510','2026-04-27'),
}

def norm_num(v):
    if v in (None, '', '-'): return None
    try: return float(str(v).replace(',', '').replace('주','').strip())
    except ValueError: return None

def parse_date(v):
    if not v: return None
    m = re.search(r'(20\d{2}|19\d{2}).*?(\d{1,2}).*?(\d{1,2})', str(v))
    return f'{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}' if m else None

def report_evidence(row):
    code, event_date = row['stock_code'], row['event_date']
    paths = sorted(RAW.glob(f'{code}_{event_date}_*.json'))
    # Older files may use the event date embedded in a differently named file.
    if not paths:
        paths = sorted(RAW.glob(f'{code}_*.json'))
    records = []
    for p in paths:
        try:
            data = json.loads(p.read_text())
        except Exception as exc:
            records.append({'path': str(p), 'parse_error': repr(exc)})
            continue
        for item in data.get('list', []) or []:
            text = ' '.join(str(item.get(k, '')) for k in ('cr_mth','cr_rt_ostk','cr_std','crsc_nstkdlprd','crsc_nstklstprd','bddd'))
            ratio = next((norm_num(item.get(k)) for k in ('cr_rt_ostk','cr_rt_estk') if norm_num(item.get(k)) is not None), None)
            method = item.get('cr_mth') or item.get('stk_mg') or item.get('mth')
            factor = None
            old_shares = norm_num(item.get('bfcr_tisstk_ostk'))
            new_shares = norm_num(item.get('atcr_tisstk_ostk'))
            if old_shares and new_shares and new_shares > 0:
                factor = old_shares / new_shares
            if method and re.search(r'(병합|감자)', method):
                if factor is None:
                    nums = re.findall(r'(\d+(?:\.\d+)?)\s*주', method)
                    if nums: factor = float(nums[0])
            elif method and re.search(r'(분할|무상)', method):
                if factor is None:
                    nums = re.findall(r'(\d+(?:\.\d+)?)\s*주', method)
                    if nums: factor = 1 / float(nums[0])
            records.append({'path': str(p), 'rcept_no': item.get('rcept_no'),
                            'event_type_text': item.get('cr_mth') or item.get('stk_mg') or item.get('mth'),
                            'ratio_field': ratio, 'factor_from_text': factor,
                            'effective_or_standard_date': item.get('cr_std'),
                            'record_date': item.get('bddd'),
                            'new_listing_date': item.get('crsc_nstklstprd'),
                            'raw_fields': {k:item.get(k) for k in ('bfcr_tisstk_ostk','atcr_tisstk_ostk','cr_rt_ostk','cr_mth','cr_std','crsc_nstkdlprd','crsc_nstklstprd')}})
    return records

def main():
    data = json.loads(INPUT.read_text())
    assert hashlib.sha256(INPUT.read_bytes()).hexdigest() == '68a6fde2702808e3892e8953564da727f4aeb9b883ff6379a0a16c8b633c2ed8'
    rows = [r for r in data['rows'] if r.get('classification') == '④ 주식 수 이력 오류 의심']
    assert len(rows) == 164
    rng = random.Random(SEED)
    chosen = []
    for key in sorted(REQUIRED):
        match = next((r for r in rows if (r['stock_code'], r['event_date']) == key), None)
        if match: chosen.append(match)
    rest = [r for r in rows if r not in chosen]
    rng.shuffle(rest)
    chosen += rest[:max(0, 30-len(chosen))]
    assert len(chosen) == 30
    conn = connect_primary_db(readonly=True)
    audited=[]
    for r in chosen:
        code, ed = r['stock_code'], r['event_date']
        before_date = (date.fromisoformat(ed)-timedelta(days=10)).isoformat()
        after_date = (date.fromisoformat(ed)+timedelta(days=10)).isoformat()
        prices = conn.execute("""select date, close from price_history where stock_code=%s and date between %s and %s and close>0 order by date""", (code,before_date,after_date)).fetchall()
        p = [(x[0], float(x[1])) for x in prices]
        pre = next(((d,v) for d,v in reversed(p) if d < ed), None)
        post = next(((d,v) for d,v in p if d >= ed), None)
        observed = post[1]/pre[1] if pre and post and pre[1] else None
        hist = conn.execute("""select effective_from, shares_issued, source from security_share_history where stock_code=%s and effective_from <= %s order by effective_from desc limit 3""", (code,ed)).fetchall()
        share_factor = None
        if len(hist)>=2 and hist[1][1] and hist[0][1]: share_factor=float(hist[1][1])/float(hist[0][1])
        ev = report_evidence(r)
        # Never substitute a different report merely because it is the same issuer/year.
        # The input rcept_no is the event identity; absent an exact local match, evidence is missing.
        disclosed = next((x for x in ev if x.get('rcept_no') == r.get('rcept_no')), None)
        disclosed_factor = disclosed.get('factor_from_text') if disclosed else None
        if disclosed_factor is not None and observed is not None:
            close = abs(observed/disclosed_factor-1) <= .15
        else: close = None
        if disclosed_factor is None: verdict='판정 불가'
        elif r['event_type'] in ('stock_split','stock_merge_or_reduction','capital_reduction') and close: verdict='DB 맞음(가격 쪽 문제)'
        elif r['event_type'] in ('third_party_rights_issue','rights_issue'): verdict='이벤트 유형이 가격 조정 대상 아님'
        else: verdict='판정 불가'
        audited.append({**r,'price_window':{'pre':pre,'post':post,'observed_post_over_pre':observed,'raw_closes':p},'share_history':[['%s'%x[0],x[1],x[2]] for x in hist], 'share_history_factor':share_factor,'disclosure':disclosed,'all_local_disclosures':ev,'disclosure_factor':disclosed_factor,'verdict':verdict,'direct_factor_after':r['before']})
    counts={}
    for x in audited: counts[x['verdict']]=counts.get(x['verdict'],0)+1
    out={'read_only':True,'db_writes':0,'input_sha256':hashlib.sha256(INPUT.read_bytes()).hexdigest(),'seed':SEED,'sample_size':len(audited),'required_keys_in_sample':sorted([list(k) for k in REQUIRED if any((x['stock_code'],x['event_date'])==k for x in audited)]),'classification_counts':counts,'events':audited,'full_164_rule_candidates':{'not_created':True,'rules':['공시 원문 유형·비율 우선','효력일/변경상장일과 가격일을 분리','거래정지·기준가·정정주가 구간은 price_gap','가격 조정 대상이 아닌 증자·분할합병은 factor 부적절','공시 factor와 원시 종가 연속성이 모두 확인될 때만 후보']},'apply_candidates':[]}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2))
    print(json.dumps({'output':str(OUT),'sample_size':len(audited),'counts':counts,'apply_candidates':0},ensure_ascii=False))

if __name__=='__main__': main()
