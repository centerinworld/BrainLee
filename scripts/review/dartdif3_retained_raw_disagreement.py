#!/usr/bin/env python3
"""Read-only DART-vs-PG investigation for retained raw disagreements."""
import argparse, collections, csv, gzip, hashlib, json, re, sys
import struct
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db

CAUSE = "retained raw disagreement"
FIELDS = {"revenue":"ifrs-full_Revenue", "total_assets":"ifrs-full_Assets",
          "total_liabilities":"ifrs-full_Liabilities", "total_equity":"ifrs-full_Equity",
          "net_income":"ifrs-full_ProfitLoss", "operating_profit":"ifrs-full_ProfitLossFromOperatingActivities"}
FLOAT4_FIELDS = {"gross_profit", "cost_of_sales", "pretax_income", "tax_expense",
                 "discontinued_ops_income", "interest_expense"}

def float32(v):
    return struct.unpack("f", struct.pack("f", float(v)))[0]

def precision_loss_unit(pg, dart, field=None):
    """Return the retained DART rounding unit represented by PG, if any."""
    pg, dart = num(pg), num(dart)
    if pg is None or dart is None:
        return None
    pg_cmp = float32(pg) if field in FLOAT4_FIELDS else pg
    for unit in (1e8, 1e6, 1e3):
        rounded = round(dart / unit) * unit
        rounded_cmp = float32(rounded) if field in FLOAT4_FIELDS else rounded
        if pg_cmp == rounded_cmp:
            return unit
    return None

def num(v):
    try: return float(v) if v is not None else None
    except (TypeError, ValueError): return None

def close(a, b):
    return a is not None and b is not None and abs(a-b) <= max(2_000_000.0, abs(b)*0.005)

def raw_evidence(row):
    path = Path(row.get("raw_path", ""))
    if not path.exists(): return {"file": str(path), "status":"missing", "matches":[]}
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh: payload = json.load(fh)
    except (OSError, ValueError):
        return {"file":str(path), "status":"unreadable", "matches":[]}
    rows = payload if isinstance(payload, list) else payload.get("list", payload.get("data", []))
    wanted = row.get("account_id_used")
    matches = []
    for i, x in enumerate(rows if isinstance(rows, list) else []):
        if x.get("account_id") == wanted:
            cols = {k:v for k,v in x.items() if k.endswith("_amount") or k in ("thstrm_nm","rcept_no","reprt_code")}
            matches.append({"line":i+1,"account_id":x.get("account_id"),"account_nm":x.get("account_nm"),"columns":cols})
    return {"file":str(path), "status":"ok", "matches":matches}

def basis_matches(report_type, evidence):
    """Require the raw evidence to use the same CFS/OFS basis as the row."""
    expected = str(report_type or "CFS").upper()
    if expected not in {"CFS", "OFS"}:
        return False
    for match in evidence.get("matches", []):
        code = str(match.get("columns", {}).get("reprt_code", ""))
        # OpenDART's report code does not encode FS basis; the saved raw path
        # does, and is the authoritative basis marker for this investigation.
    return f"_{expected}." in evidence.get("file", "") or f"_{expected}_" in evidence.get("file", "")

def fn_closer_to_dart(before, after, dart):
    """An owner overwrite is useful only when FnGuide agrees more with DART."""
    before, after, dart = map(num, (before, after, dart))
    return None not in (before, after, dart) and abs(after - dart) < abs(before - dart)

def raw_account_matches(row, value_key):
    """Return true when the retained raw row for the selected account supports a value."""
    account = row.get("account_id_used") or FIELDS.get(row.get("field"))
    value = num(row.get(value_key))
    if not account or value is None:
        return False
    candidates = [x for x in row.get("raw_values", []) if isinstance(x, dict) and x.get("account_id") == account]
    if not candidates and not row.get("account_id_used"):
        candidates = [x for x in row.get("raw_values", []) if isinstance(x, dict)]
    return any(close(num(x.get("thstrm_amount")), value) for x in candidates)

def raw_account_match_kind(row):
    """Classify disagreements that are resolved by the retained raw account value."""
    dart = raw_account_matches(row, "dart_value")
    pg = raw_account_matches(row, "pg_value")
    if dart and not pg:
        return "DART raw confirmed"
    if pg and not dart:
        return "PG raw confirmed"
    return None

def raw_account_value(row):
    account = row.get("account_id_used") or FIELDS.get(row.get("field"))
    candidates = [x for x in row.get("raw_values", []) if isinstance(x, dict) and x.get("account_id") == account]
    if not candidates and not row.get("account_id_used"):
        target = num(row.get("dart_value"))
        candidates = [x for x in row.get("raw_values", []) if isinstance(x, dict) and num(x.get("thstrm_amount")) == target]
    for x in candidates:
        if x.get("thstrm_amount") not in (None, ""):
            return x.get("thstrm_amount")
    return None

def ratio_bucket(row):
    ratio = num(row.get("ratio_pg_over_dart"))
    if ratio is None:
        return "missing"
    if abs(ratio) >= 5e7:
        return "1e8-scale"
    if abs(ratio) >= 5e5:
        return "1e6-scale"
    if abs(ratio + 1) <= 0.01:
        return "-1-sign"
    if abs(ratio - 1) <= 0.01:
        return "~1"
    return "other"

def choose_sample(rows, n=60):
    groups = collections.defaultdict(list)
    for r in rows: groups[(r["field"], r["year"], r["quarter"])].append(r)
    chosen=[]
    for key in sorted(groups):
        pool=groups[key]
        i=int(hashlib.sha256(json.dumps(key).encode()).hexdigest()[:12],16)%len(pool)
        chosen.append(pool[i])
    if len(chosen)>n:
        chosen=sorted(chosen,key=lambda r: hashlib.sha256(json.dumps(r,sort_keys=True).encode()).hexdigest())[:n]
    return chosen

def classify(row, fg, pg_source_rcept, with_raw=False):
    db=num(row.get("pg_value")); dart=num(row.get("dart_value")); fgv=num(fg)
    ev=raw_evidence(row) if with_raw else {"file":row.get("raw_path"),"status":"deferred","matches":[]}
    raw_kind = raw_account_match_kind(row)
    unit = precision_loss_unit(db, dart, row.get("field"))
    if unit is not None and abs(db - dart) > 2_000_000:
        cls="PG precision loss"
    elif unit is not None:
        cls="verified-equivalent"
    elif close(dart, fgv): cls="PG wrong"
    elif row.get("account_id_used") and row.get("account_id_used") != FIELDS.get(row.get("field")) and close(db,dart):
        cls="comparator wrong"
    elif pg_source_rcept and any(m.get("columns",{}).get("rcept_no") and str(m["columns"]["rcept_no"]) > str(pg_source_rcept) for m in ev["matches"]):
        cls="PG from a later restated report"
    elif close(db, dart) and fgv is not None:
        cls="FnGuide basis"
    elif raw_kind:
        cls=raw_kind
    else: cls="unresolved"
    return cls, ev

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("input",type=Path); ap.add_argument("--out",type=Path,required=True); args=ap.parse_args()
    rows=[]
    with args.input.open() as fh:
        for line in fh:
            r=json.loads(line)
            if r.get("cause")==CAUSE: rows.append(r)
    conn=connect_primary_db(readonly=True, timeout=900)
    fg={tuple(r[:5]):r[5] for r in conn.execute("SELECT stock_code,year,quarter,report_type,field,fnguide_value FROM financial_field_verification WHERE fnguide_value IS NOT NULL").fetchall()}
    src={tuple(r[:4]):(re.findall(r"\d{10,}", str(r[4])) or [None])[-1] for r in conn.execute("SELECT stock_code,year,quarter,report_type,data_source FROM financial_data WHERE data_source IS NOT NULL").fetchall()}
    ids={(str(r[1]), int(r[2]), int(r[3]), bool(r[4]), str(r[5])):r[0] for r in conn.execute("SELECT id,stock_code,year,quarter,is_annual,report_type FROM financial_data WHERE quarter IS NOT NULL AND report_type IS NOT NULL").fetchall()}
    conn.close()
    counts=collections.Counter(); details=[]; overwrites=[]; buckets=collections.Counter(); bucket_examples=collections.defaultdict(list)
    sample_ids={id(x) for x in choose_sample(rows)}
    for r in rows:
        k=(str(r["stock_code"]),int(r["year"]),int(r["quarter"]),str(r["report_type"]),str(r["field"]))
        is_sample=id(r) in sample_ids
        cls,ev=classify(r,fg.get(k),src.get(k[:4]),with_raw=is_sample)
        counts[cls]+=1
        if cls == "unresolved":
            bucket=(str(r.get("field")), str(r.get("quarter")), str(r.get("report_type")), str(r.get("year")), ratio_bucket(r), "fnguide" if fg.get(k) is not None else "no-fnguide", str(r.get("account_id_used")))
            buckets[bucket]+=1
            if len(bucket_examples[bucket]) < 3: bucket_examples[bucket].append({"stock_code":r.get("stock_code"),"year":r.get("year"),"quarter":r.get("quarter"),"field":r.get("field"),"report_type":r.get("report_type"),"raw_path":r.get("raw_path"),"account_id":r.get("account_id_used"),"pg_value":r.get("pg_value"),"dart_value":r.get("dart_value")})
        if len(details)<60 and is_sample:
            details.append({"key":k,"pg_value":r.get("pg_value"),"dart_value":r.get("dart_value"),"fnguide_value":fg.get(k),"raw":ev,"account_id_used":r.get("account_id_used"),"pg_source_rcept_no":src.get(k[:4]),"classification":cls})
        if cls in {"PG wrong", "PG precision loss"} and (cls == "PG precision loss" or (fg.get(k) is not None and fn_closer_to_dart(r.get("pg_value"), fg[k], r.get("dart_value")))):
            evidence = raw_evidence(r)
            if not basis_matches(r.get("report_type"), evidence):
                raise ValueError(f"evidence basis mismatch for {k}: {evidence.get('file')}")
            raw_value = raw_account_value(r)
            if raw_value is None:
                raise ValueError(f"missing retained raw amount for owner candidate {k}")
            annual = int(r["quarter"]) == 0
            row_id = ids.get((str(r["stock_code"]), int(r["year"]), int(r["quarter"]), annual, str(r["report_type"])))
            if row_id is None:
                raise ValueError(f"missing financial_data row for owner candidate {k}")
            overwrites.append({"op":"UPDATE_GUARDED","table":"financial_data","row_id":row_id,"stock_code":r["stock_code"],"year":r["year"],"quarter":r["quarter"],"is_annual":annual,"report_type":r["report_type"],"field":r["field"],"before":r.get("pg_value"),"after":raw_value,"reason":f"{cls}: DART retained raw exact value","raw_path":r.get("raw_path"),"account_id":r.get("account_id_used")})
    args.out.mkdir(parents=True,exist_ok=True)
    (args.out/"sample_60.json").write_text(json.dumps(details,ensure_ascii=False,indent=2))
    owner_path=args.out/"owner_overwrites.csv"
    with owner_path.open("w", newline="") as fh:
        w=csv.DictWriter(fh, fieldnames=(list(overwrites[0]) if overwrites else ["stock_code","year","quarter","report_type","field","before","after","reason","raw_path","account_id"]))
        w.writeheader(); w.writerows(overwrites)
    report={"input":str(args.input),"population":len(rows),"sample":len(details),"class_counts":counts,"owner_overwrites":len(overwrites),"db_writes":0}
    (args.out/"classification_summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2,default=dict))
    ranked=sorted(buckets.items(), key=lambda kv:(-kv[1], kv[0]))
    (args.out/"unresolved_buckets.json").write_text(json.dumps([{"bucket":list(k),"count":v,"examples":bucket_examples[k]} for k,v in ranked],ensure_ascii=False,indent=2))
    traces=[]
    for k,v in ranked[:5]:
        for ex in bucket_examples[k][:3]:
            rr=next(x for x in rows if x.get("stock_code")==ex["stock_code"] and x.get("year")==ex["year"] and x.get("quarter")==ex["quarter"] and x.get("field")==ex["field"] and x.get("report_type")==ex["report_type"])
            traces.append({"bucket":list(k),"count":v,"cell":ex,"raw":raw_evidence(rr),"policy":"2016-2022 restated basis; 2023+ first-reported Q1-Q3 and restated annual; total_equity=ifrs-full_Equity; net_income=attributable-to-owners"})
    (args.out/"top5_traces.json").write_text(json.dumps(traces,ensure_ascii=False,indent=2))
    print(json.dumps(report,ensure_ascii=False,default=dict))

if __name__ == "__main__": main()
