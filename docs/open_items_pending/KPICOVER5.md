# KPICOVER5 — annual-row period identity

Runtime HEAD: `0d8e1695018b4cdf0d0d616de44be3b018accf86`.

Coverage identity now maps every `is_annual=true` row to period `A`, including
quarter 4, while `is_annual=false, quarter=4` remains `Q4`. Annual quarter 0
and quarter 4 copies are deduplicated by stock/year/report type/field using the
financial-table API's source preference documented at
`routes/dart_excel.py:1233-1263`.

The fixture test in `tests/test_kpi_display_coverage.py` covers both annual
copies and the real quarterly Q4 row. Read-only rerun outputs and the annual
duplicate-pair CSV are kept beside this note in the KPICOVER5 research output.
