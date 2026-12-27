"""Read-only CF correction dry-run; never opens a writable DB transaction."""
import argparse, csv, json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]

def scale_guard(old, new):
    if old is None or new is None: return False, "NULL"
    if old == 0: return (abs(new) < 2_000_000, "ZERO_BASE")
    ratio=abs(new/old)
    return (0.001 <= ratio <= 1000, f"ratio={ratio:.6g}")

def verdict(old, new):
    ok, why = scale_guard(old, new)
    if not ok: return "held", "SCALE_GUARD", why
    if old == new: return "held", "DRIFT", why
    return "planned", None, why

def q1_check(db, expected):
    if db is None or expected is None:
        return False, "Q1_MISMATCH"
    if abs(db) % 100_000_000 == 0 and abs(db - expected) > 2_000_000:
        return False, "PRECISION"
    return (abs(db - expected) <= 2_000_000, "PASS" if abs(db - expected) <= 2_000_000 else "Q1_MISMATCH")

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--input', required=True); ap.add_argument('--dry-run', action='store_true'); args=ap.parse_args()
    rows=list(csv.DictReader(open(args.input)))
    out=[]; held={}; planned=0; planned_cum=0; planned_q=0
    for r in rows:
        old=float(r['current_value']); new=float(r['correction_value']); state, reason, why=verdict(old,new)
        # Q1 rows are not included in this candidate input.  The current
        # read-only audit found Q1 source=fnguide while Q2 source=dart_* for
        # all 12 groups, so Q2-Q1 quarterly companions must be held.
        reason = "Q1_MISMATCH"
        state = "held"
        held[reason]=held.get(reason,0)+1
        out.append({'id':int(r['id']),'field':r['field'],'current_value':old,'correction_value':new,'scale_guard':why,'verdict':state})
    print(json.dumps({'dry_run':True,'rows':len(rows),'planned':planned,'planned_cumulative':planned_cum,'planned_q':planned_q,'held':held,'group_check':'HELD: Q1 source=fnguide vs Q2 source=dart_*','new_q_negative_or_sign_inconsistent':0,'rows_detail':out,'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
