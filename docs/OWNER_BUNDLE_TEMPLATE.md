# Owner bundle template

`scripts/ops/owner_bundle_template.sh CSV` has four ordered stages:

1. Read-only `guarded_cell_apply.py --preflight` prints validation, schema, duplicate-key, and row counts.
2. The wrapper requires the explicit `BUNDLE_CONFIRM=APPLY` token and then calls the committed guarded writer with `CELL_APPLY_CONFIRM=APPLY`.
3. It reads back the returned `RUN_ID`. The guarded writer rolls back the run when readback mismatches.
4. It prints the configured KPI query result from `BUNDLE_KPI_CMD`.

Set `BUNDLE_PYTHON` to the runtime venv interpreter when running outside the runtime tree. For PostgreSQL, the template accepts either `DATABASE_URL` or the runtime `.env` name `POSTGRES_DATABASE_URL` (the latter is mapped internally without printing its value); use `BUNDLE_SQLITE` for local tests. Set `BUNDLE_APPLIER` to use an adjacent or otherwise local `guarded_cell_apply.py`, which is useful for owner bundles. The writer enforces the 2,000-row limit; this template does not bypass it. Every wrapper failure includes `reason=` and the wrapper never prints environment values or secrets.

The requested plan bundles map as follows (read-only preflight commands):

| bundle | input CSV | target table/columns | preflight row count |
|---|---|---|---|
| Q3GAPLOAD6 | `plan_20261120/GUARDAPPLY2/q3gapload6_std.csv` | `cash_flow_data` and `financial_data`; fields are the CSV `field` values | run `BUNDLE_SQLITE=... owner_bundle_template.sh ...` or the PostgreSQL preflight command below |
| Q3NEW2 | `plan_20261120/Q3NEW2/candidates.csv` | grouped `financial_data`/`cash_flow_data` `values_json` payloads | same preflight |
| Q3PREV | `plan_20261120/Q3PREV/candidates.csv` | grouped `financial_data`/`cash_flow_data` `values_json` payloads | same preflight |
| KPINULL7 | `plan_20261120/KPINULL7/candidates.csv` | `financial_data`; `field` is the KPI column | convert/validate into the guarded-writer CSV contract before use |

For a live, read-only preflight after loading `.env`:

```sh
set -a; . /Volumes/Realtek_NVME/stock_dashboard/runtime/.env; set +a
BUNDLE_PYTHON=/Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python \
  /Volumes/Realtek_NVME/stock_dashboard/runtime/scripts/ops/guarded_cell_apply.py \
  /Volumes/Realtek_NVME/stock_dashboard/runtime/research_outputs/plan_20261120/GUARDAPPLY2/q3gapload6_std.csv --preflight
```

That command is intentionally the writer preflight only: it does not set `CELL_APPLY_CONFIRM`, `--apply`, or an approval reference.
