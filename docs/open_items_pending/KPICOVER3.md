# KPICOVER3 coverage accounting

The coverage report counts the rows selected by the financial-table API. Its identity is `(stock_code, year, quarter, is_annual, report_type, UI basis)`; the display side is deduplicated with the same preferred-period selection helpers used by `processor.py` (`_filter_preferred_period_rows` and `_pick_one_preferred_period_row`). FnGuide `fnguide_wcomp_raw` values used by the existing scoped KPI are matched by that identity, never by list position and never from `financial_source_snapshot`.

Every field total asserts `cells_total == verified + differ + unverifiable + NULL`, and the overall total asserts the same. `TOLERANCE = 2_000_000` matches the existing `close_fg` policy in `build_field_verification_20261003.py`.
