# Product-mix parser contract

`collectors/dart_product_mix_collector.py` is the existing network importer and
writes `company_product_mix` by replacing a company/year slice. Its
`--audit-input <fixture.json>` mode is the read-only audit/import dry-run and
emits one sorted-key JSON object per source row. The review wrapper
`scripts/review/audit_product_mix.py` calls the same classifier. Neither audit
path opens or writes the production database.

Rows are classified deterministically as `product`, `aggregate`, `geography`,
`channel`, or `unknown`. Labels, hierarchy, units, period, scope, and source
identity are considered; numeric equality alone never removes a row. Aggregate,
geography, channel, and unknown rows are never product candidates. Missing
labels/scope/units, conflicting hierarchy, malformed percentages, and mixed
periods fail closed and are held. Duplicate source evidence is retained and
marked `held`; aggregate rows with equal amounts in one scope are held as
`DOUBLE_TOTAL_AMBIGUITY` when their source identity or label differs. Numeric
coincidence alone never classifies a row or deletes/replaces evidence.

Example: `python scripts/review/audit_product_mix.py fixture.json`.
