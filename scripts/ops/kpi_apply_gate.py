#!/usr/bin/env python3
"""Pre-apply KPI gate (read-only). Usage: kpi_apply_gate.py FIELD CSV
Substitutes each CSV row's `after` into the displayed cell, recomputes the SAME external-agreement
classification as kpi_display_coverage, and exits 1 if ANY cell goes verified->differ/unverifiable
or the verified total drops. Run before EVERY apply (owner_bundle_template.sh)."""
import os, re, sys, csv, collections
sys.path.insert(0, 'scripts/review'); sys.path.insert(0, '.')
import psycopg
from psycopg.rows import dict_row
import kpi_display_coverage as K
K.dart_source_rows = lambda *a, **k: []
field, path = sys.argv[1], sys.argv[2]
base = psycopg.connect(re.sub(r'\+\w+', '', os.environ['POSTGRES_DATABASE_URL'], count=1))
base.read_only = True
class Shim:
    def execute(self, q, *a):
        if 'security_share_history' in q:
            c = base.cursor(row_factory=dict_row); c.execute(q, *a); return c
        return base.execute(q, *a)
    def rollback(self): base.rollback()
rows, src, sh = K.rows_from_connection(Shim())
rows = [r for r in rows if r['field'] == field]; src = [s for s in src if s['field'] == field]
by_key, by_period = K._source_index(src)
def status(rs):
    out = {}
    for r in K._dedupe_display(rs):
        if r['value'] is None: continue
        st, _, _ = K.match_cell(r, K._candidates_for(r, by_key, by_period), sh); out[r['id']] = st
    return out
before = status(rows)
new = {int(r['row_id']): float(r['after']) for r in csv.DictReader(open(path))}
rows2 = []
for r in rows:
    if int(r['id']) in new: r = dict(r); r['value'] = new[int(r['id'])]
    rows2.append(r)
after = status(rows2)
c = collections.Counter((before.get(i), after.get(i)) for i in set(before) | set(after) if before.get(i) != after.get(i))
bad = c.get(('verified', 'differ'), 0) + c.get(('verified', 'unverifiable'), 0)
print('GATE', field, 'rows', len(new), 'before', dict(collections.Counter(before.values())), 'after', dict(collections.Counter(after.values())), 'transitions', dict(c))
if bad:
    print('GATE FAIL: %d externally verified cells would break' % bad); sys.exit(1)
print('GATE PASS')
