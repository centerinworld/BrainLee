#!/usr/bin/env python3
"""Read-only 2016~2022 financial internal checks with explicit missing reasons."""
from __future__ import annotations
import argparse, csv, gzip, json, time
from functools import lru_cache
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db
import fin_truth

@lru_cache(maxsize=20000)
def _cached_raw_rows(path: str):
    p=Path(path)
    if not p.exists(): return None
    try:
        with gzip.open(p, "rt", encoding="utf-8") as f: return json.load(f)
    except gzip.BadGzipFile:
        return json.loads(p.read_text(encoding="utf-8"))

def _rows(value):
    if isinstance(value, list): return value
    if isinstance(value, dict):
        for k in ("list", "data", "rows", "result"):
            if isinstance(value.get(k), list): return value[k]
    return []

_ORIGINAL_RAW_CF = fin_truth._raw_cf
def _cached_raw_cf(code, y, q, fs, field, *, with_meta=False):
    by,bq=fin_truth.fin_norm.dart_key_for_fiscal(str(code), int(y), int(q))
    p=fin_truth.fin_norm.RAW_DART / str(code) / f"{by}_{bq}_{fs}.json.gz"
    rows=_cached_raw_rows(str(p))
    if rows is not None:
        hit=fin_truth.select_cf_total(_rows(rows), field)
        if hit is not None:
            try:
                value=float(str(hit["thstrm_amount"]).replace(",", ""))
                return {"value":value,"source":"account_total"} if with_meta else value
            except (TypeError,ValueError): pass
    return _ORIGINAL_RAW_CF(code,y,q,fs,field,with_meta=with_meta)

def _restated_raw(code, y, q, fs, field):
    by,bq=fin_truth.fin_norm.dart_key_for_fiscal(str(code), int(y)+1, int(q))
    p=fin_truth.fin_norm.RAW_DART / str(code) / f"{by}_{bq}_{fs}.json.gz"
    rows=_cached_raw_rows(str(p))
    if rows is None: return None
    hit=fin_truth.select_cf_total(_rows(rows), field)
    if hit is None: return None
    col="frmtrm_amount" if q in (0,4) else "frmtrm_q_amount"
    try: return float(str(hit.get(col)).replace(",", "")) if hit.get(col) not in (None, "") else None
    except (TypeError,ValueError): return None

def _expected_basis(code,y,q,fs,field,kind,basis):
    fs=fin_truth.fin_norm.effective_fs(str(code), int(y), fs)
    if basis == "original": return fin_truth.expected_krw(code,y,q,fs,field,kind)
    ccy=fin_truth.source_currency(code,y,0 if kind in ("annual","derived_q4") else q,fs)
    if ccy is None: return None
    if kind == "derived_q4":
        a=_expected_basis(code,y,0,fs,field,"annual","restated"); q3=_expected_basis(code,y,3,fs,field,"cumulative","restated")
        return None if a is None or q3 is None else a-q3
    raw=_restated_raw(code,y,0 if kind=="annual" else q,fs,field)
    if raw is None: return None
    end_rate = fin_truth.fx_end(ccy, y, 0 if kind == "annual" else q)
    if end_rate is None: return None
    if kind == "annual": return raw*end_rate
    cur=raw*end_rate
    if kind == "cumulative": return cur
    if q==1: prev=0
    else:
        pv=_restated_raw(code,y,q-1,fs,field); pr=fin_truth.fx_end(fin_truth.source_currency(code,y,q-1,fs),y,q-1)
        if pv is None or pr is None: return None
        prev=pv*pr
    return cur-prev

fin_truth._raw_cf = _cached_raw_cf

OUT = ROOT / "research_outputs"
FIELDS = ("operating_cf", "investing_cf", "financing_cf", "operating_cf_q", "investing_cf_q", "financing_cf_q")
FIN_FIELDS = ("revenue", "operating_profit", "net_income", "total_assets", "total_liabilities", "total_equity")

def _inferred_kind(row, field):
    """Temporary data-backed override until fin_truth.column_kind is updated."""
    kind=fin_truth.column_kind(row, field)
    if row.get("value_type") is None and not bool(row.get("is_annual")) and row.get("quarter") in (1,2,3):
        return "q3m" if field.endswith("_q") else "cumulative"
    return kind

def _classify_failure(db, expected, code, fx, prev=None):
    if db is None: return "DB_NULL"
    if expected is None: return "OTHER"
    ratio = abs(float(db) / float(expected)) if expected else None
    if float(db) * float(expected) < 0: return "SIGN"
    if ratio is not None and (abs(ratio-10) < .1 or abs(ratio-100) < 1 or abs(ratio-1000) < 10 or abs(ratio-1000000) < 10000): return "SCALE_10^n"
    if code in fx and ratio is not None and abs(ratio-1) > .05 and abs(ratio-1) < 2000: return "FX_SCALE"
    if ratio is not None and .9 <= ratio <= 1.1: return "NEAR_1X"
    return "OTHER"

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--dry-run", action="store_true", default=True); ap.add_argument("--year", type=int); ap.add_argument("--limit", type=int); ap.add_argument("--batch-size", type=int, default=200); ap.add_argument("--resume", action="store_true")
    args = ap.parse_args()
    conn = connect_primary_db(timeout=600, readonly=True)
    fx = {str(r[0]) for r in conn.execute("SELECT stock_code FROM stock_collection_config WHERE config_key='fs_quirk:reporting_currency'").fetchall()}
    financial_sector={str(r[0]) for r in conn.execute("SELECT DISTINCT stock_code FROM stock_universe WHERE COALESCE(sector_large,'') LIKE '%금융%' OR COALESCE(sector_large,'') LIKE '%보험%' OR COALESCE(sector_large,'') LIKE '%은행%'").fetchall()}
    where = "year BETWEEN 2016 AND 2022"; params=[]
    if args.year: where="year=?"; params=[args.year]
    if args.limit:
        codes = [r[0] for r in conn.execute("SELECT DISTINCT stock_code FROM cash_flow_data WHERE " + where + " ORDER BY stock_code LIMIT ?", params+[args.limit]).fetchall()]
        marks=','.join('?' for _ in codes); where += f" AND stock_code IN ({marks})"; params += codes
    t0=time.monotonic(); rows = conn.execute("SELECT * FROM cash_flow_data WHERE " + where + " ORDER BY stock_code,year,quarter,id", params).fetchall(); db_seconds=time.monotonic()-t0
    fin_rows = conn.execute("SELECT * FROM financial_data WHERE " + where + " ORDER BY stock_code,year,quarter,id", params).fetchall()
    codes_checked=len({str(r["stock_code"]) for r in rows}); started=time.monotonic(); failures=[]; fin_failures=[]
    counts = defaultdict(Counter); detail=[]; missing=Counter(); domain=defaultdict(Counter)
    log_path = OUT / (f"internal_checks_v2_sample_{args.limit}.log" if args.limit else "internal_checks_v2_full_20261027.log")
    for idx,row in enumerate(rows,1):
        d = dict(row); code=str(d.get("stock_code")); y=int(d["year"]); q=d.get("quarter") or 0; fs=d.get("report_type") or "CFS"; fs_effective=fin_truth.fin_norm.effective_fs(code,y,fs)
        d["fs_effective"]=fs_effective
        for field in FIELDS:
            db=d.get(field)
            kind=_inferred_kind(d, field)
            bucket=("cash_flow",y, "q" if field.endswith("_q") else "base")
            domain[bucket]["cells"] += 1
            if kind is None:
                domain[("cash_flow",y, "q" if field.endswith("_q") else "base")]["KIND_UNSUPPORTED"] += 1
                continue
            base_field=field.removesuffix("_q")
            expected=_expected_basis(code,y,q,fs,base_field,kind,"original")
            restated=_expected_basis(code,y,q,fs,base_field,kind,"restated")
            if expected is None:
                raw_q=0 if q in (0,4) else q
                path=ROOT.parent / "data_raw" / "dart_fnltt" / code / f"{y}_{raw_q}_{fs_effective}.json.gz"
                reason="FILE_MISSING" if not path.exists() else "ACCOUNT_NOT_FOUND"
                missing[reason]+=1; domain[bucket][reason]+=1
                if code in fx: domain[bucket]["unverified_fx"] += 1
                detail.append({"stock_code":code,"year":y,"quarter":q,"fs":fs,"fs_effective":fs_effective,"field":field,"reason":reason,"path":str(path)})
                continue
            domain[bucket]["matched"] += 1
            tol=abs(float(expected))*.01 if code in fx else 2_000_000
            orig_ok=db is not None and abs(float(db)-float(expected)) <= tol
            rest_ok=restated is not None and db is not None and abs(float(db)-float(restated)) <= (abs(float(restated))*.01 if code in fx else 2_000_000)
            if orig_ok:
                domain[bucket]["original_pass"] += 1
            if rest_ok:
                domain[bucket]["restated_pass"] += 1
            if orig_ok and rest_ok:
                domain[bucket]["both_pass"] += 1
            if orig_ok or rest_ok:
                domain[bucket]["passed"] += 1
            else:
                domain[bucket]["failed"] += 1
                ratio=None if not expected or db is None else abs(float(db)/float(expected))
                prev=None
                if field.endswith("_q") and q not in (0,1,4):
                    prev=fin_truth._raw_cf(code,y,q-1,fs,field.removesuffix("_q"))
                typ=_classify_failure(db, expected, code, fx, prev)
                failures.append({"id":d.get("id"),"stock_code":code,"year":y,"quarter":q,"fs":fs,"fs_effective":fs_effective,"field":field,"kind":kind,"db":db,"expected":expected,"restated":restated,"basis":"none","difference":None if db is None else float(db)-float(expected),"failure_type":typ})
        if idx % 200 == 0:
            with log_path.open("a") as log:
                log.write(f"processed rows={idx}/{len(rows)} codes={len({str(r['stock_code']) for r in rows[:idx]})} elapsed={time.monotonic()-started:.1f}s\n")
    for row in fin_rows:
        d=dict(row); code=str(d.get("stock_code")); y=int(d["year"]); q=d.get("quarter") or 0; fs=d.get("report_type") or "CFS"; fs_effective=fin_truth.fin_norm.effective_fs(code,y,fs)
        for field in FIN_FIELDS:
            kind=fin_truth.financial_column_kind(d,field)
            bucket=("financial",y,field)
            domain[bucket]["cells"]+=1
            if kind is None: domain[bucket]["KIND_UNSUPPORTED"]+=1; continue
            expected=fin_truth.expected_financial_krw(code,y,q,fs_effective,field,kind)
            if expected is None:
                reason="CCY_UNKNOWN" if fin_truth.source_currency(code,y,0 if kind in ("is_annual","bs_annual") else q,fs_effective) is None else "ACCOUNT_NOT_FOUND"
                domain[bucket][reason]+=1; continue
            domain[bucket]["matched"]+=1
            db=d.get(field); tol=abs(float(expected))*.01 if code in fx else 2_000_000
            restated=fin_truth.expected_financial_restated_krw(code,y,q,fs_effective,field,kind)
            rest_ok=db is not None and restated is not None and abs(float(db)-float(restated)) <= (abs(float(restated))*.01 if code in fx else 2_000_000)
            orig_ok=db is not None and abs(float(db)-float(expected))<=tol
            if orig_ok: domain[bucket]["original_pass"]+=1
            if rest_ok: domain[bucket]["restated_pass"]+=1
            if orig_ok and rest_ok: domain[bucket]["both_pass"]+=1
            if orig_ok or rest_ok:
                domain[bucket]["passed"]+=1
            else:
                domain[bucket]["failed"]+=1
                fin_failures.append({"id":d.get("id"),"stock_code":code,"year":y,"quarter":q,"fs":fs,"fs_effective":fs_effective,"field":field,"kind":kind,"db":db,"expected":expected,"restated":restated,"data_source":d.get("data_source") or "","failure_type":_classify_failure(db,expected,code,fx)})
    result={"checked_at":datetime.now().astimezone().isoformat(timespec="seconds"),"read_only":True,"db_writes":0,"fx_codes":len(fx),"financial_sector":len(financial_sector),"codes_checked":codes_checked,"rows_checked":len(rows),"financial_rows_checked":len(fin_rows),"db_seconds":db_seconds,"domain_year":{f"{k[0]}_{k[1]}_{k[2]}":dict(v) for k,v in domain.items()},"missing_reasons":dict(missing),"missing_rows":detail,"failures":failures,"financial_failures":fin_failures}
    suffix=f"sample_{args.limit}" if args.limit else "full_20261027"
    out=OUT/("internal_checks_v2_full_is_bs_20261027.json" if not args.limit else f"internal_checks_v2_sample_{args.limit}_is_bs.json"); out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    with (OUT/f"internal_checks_v2_{suffix}.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=["stock_code","year","quarter","fs","fs_effective","field","reason","path"]); w.writeheader(); w.writerows(detail)
    print(json.dumps({"output":str(out),"fx_codes":len(fx),"missing":dict(missing),"db_writes":0},ensure_ascii=False))
if __name__ == "__main__": main()
