# PostgreSQL rehearsal

Use `scripts/ops/pg_rehearsal.py --tables financial_data,cash_flow_data,data_fix_log --sample "SELECT * FROM public.financial_data WHERE false" -- module:function` to run a Python owner bundle against `LIKE public.X INCLUDING ALL` TEMP shadows. The entrypoint must accept the rehearsal connection as its first argument (and may accept additional arguments). Shell targets such as `-- bash bundle.sh` are refused with exit 2 because they cannot share the in-process transaction; convert the bundle to a Python `module:function` entrypoint instead.

The runner sets `search_path` to `pg_temp, public`, sets inherited libpq connections read-only with `PGOPTIONS`, blocks SQLAlchemy engines, converts `commit()` to a savepoint, rejects raw `COMMIT`, `END`, and `ROLLBACK TO`, prints readbacks, compares production counts, and rolls back. A sample query is copied only into the listed table(s) it explicitly references.
