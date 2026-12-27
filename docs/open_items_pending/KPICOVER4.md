# KPICOVER4 coverage audit (2026-11-30)

Input: `research_outputs/plan_20261120/KPICOVER4/KPICOVER3_live_input.json`; live source run: `KPICOVER4_20261130_live`, produced by `scripts/review/build_field_verification_20261003.py` with read-only PostgreSQL. Runtime HEAD: `16edf687f71863bad43b6d0483a9a0b998f4cbca`.

The entrypoint now rejects a consolidated FnGuide source as verification for an OFS display row; such a row is `unverifiable`. Candidate mismatches are emitted to `differ_classification.csv` and classified as `precision`, `basis`, `registered exception`, or `real`. Registered exceptions are read from `financial_field_exception` (the same explained-exceptions table used by `build_field_verification_20261003.py`).

Current run output (`KPICOVER4_20261130_live_final.json`): 1,750,440 total = 128,787 verified + 3,840 differ + 1,042,764 unverifiable + 575,049 NULL; coverage 7.3574%. The partition check is exact: `1,750,440 = 128,787 + 3,840 + 1,042,764 + 575,049`.

The 3,840 candidate differ cells in `differ_classification.csv` classify as: precision 255, basis 0, registered exception 327, real 3,258. The complete CSV is the authoritative artifact; the samples below are retained from the prior 1,259-cell audit and are not used for current counts.

## Precision sample (20)

```text
000810 2024Q0 revenue 22657000000000.0 vs 22656968000000.0
000810 2023Q0 revenue 20824700000000.0 vs 20824707000000.0
000810 2025Q0 revenue 24778500000000.0 vs 24778520000000.0
001450 2024Q0 revenue 17324500000000.0 vs 17324474000000.0
001450 2025Q0 revenue 18110400000000.0 vs 18110379000000.0
001450 2025Q3 revenue 4521800000000.0 vs 4521814000000.0
372320 2025Q4 net_income -17500000000.0 vs -17529000000.0
471820 2025Q4 total_equity 46900000000.0 vs 46918000000.0
471820 2026Q1 net_income 1200000000.0 vs 1191000000.0
475830 2025Q3 total_equity 145200000000.0 vs 145185000000.0
382800 2025Q3 total_equity 117800000000.0 vs 117821000000.0
281820 2025Q3 total_equity 510600000000.0 vs 510553000000.0
003690 2025Q3 revenue 1463100000000.0 vs 1463124000000.0
003690 2024Q0 revenue 6957900000000.0 vs 6957850999999.999
003690 2023Q0 revenue 6963300000000.0 vs 6963303999999.999
487580 2025Q3 revenue 18600000000.0 vs 18628000000.0
487580 2025Q3 total_assets 55400000000.0 vs 55434000000.0
487580 2025Q3 total_liabilities 20300000000.0 vs 20349000000.0
487580 2025Q3 total_equity 35100000000.0 vs 35085000000.0
487580 2025Q4 revenue 18200000000.0 vs 18175000000.0
```

## Basis / registered exception samples

```text
(empty in KPICOVER4_20261130_live)
```

## Real sample (20)

```text
288330 2023Q0 net_income -42207762050.0 vs -42321000000.0
288330 2024Q0 net_income -19814472763.0 vs -19756000000.0
033200 2026Q2 net_income 806325449.0 vs -197000000.0
032800 2026Q3 net_income -1865447930.0 vs -2479000000.0
014950 2025Q0 net_income -789104967.0 vs -755000000.0
900120 2026Q3 revenue 7837850436.438644 vs 7518000000.000001
900120 2026Q3 operating_profit -2611430054.592542 vs -2505000000.0
900120 2026Q3 net_income -2824345786.4508476 vs -2709000000.0
026910 2023Q0 net_income -5511473060.0 vs -5140000000.0
900340 2025Q0 revenue 192179592416.90625 vs 192183000000.0
900340 2023Q0 revenue 174887590759.28378 vs 174885000000.0
900340 2024Q0 revenue 196898185038.47495 vs 196903000000.0
900070 2023Q0 revenue 110924018995.59781 vs 110984999999.99998
900070 2023Q0 operating_profit 3605535600.619634 vs 3608000000.0
900070 2025Q3 revenue 32388857590.192932 vs 32382000000.0
367000 2025Q0 operating_profit -4398781277.0 vs -4472000000.0
367000 2025Q0 net_income -4291576944.0 vs -4530000000.0
367000 2025Q0 total_assets 56681937313.0 vs 56516999999.99999
367000 2025Q0 total_equity 32656103806.0 vs 32491000000.000004
487580 2026Q1 net_income 5214836310.0 vs 5212000000.0
```

## Worst-15 field × period work list

`unverifiable + NULL` is tied within each period because every API row contributes one cell per field. The per-field reason is `no FnGuide field at all` for fields absent from the non-null FnGuide source set; otherwise it is `missing for that period`.

| field | period | unresolved | unverifiable | NULL | reason |
|---|---:|---:|---:|---:|---|
| gross_profit | 2025A | 8395 | 4071 | 4324 | no FnGuide field at all |
| cost_of_sales | 2025A | 8395 | 4106 | 4289 | no FnGuide field at all |
| pretax_income | 2025A | 8395 | 4647 | 3748 | no FnGuide field at all |
| tax_expense | 2025A | 8395 | 4464 | 3931 | no FnGuide field at all |
| interest_expense | 2025A | 8395 | 206 | 8189 | no FnGuide field at all |
| cash | 2025A | 8395 | 3542 | 4853 | no FnGuide field at all |
| eps | 2025A | 8395 | 6919 | 1476 | no FnGuide field at all |
| bps | 2025A | 8395 | 8338 | 57 | no FnGuide field at all |
| dps | 2025A | 8395 | 62 | 8333 | no FnGuide field at all |
| gross_profit | 2024A | 7880 | 3020 | 4860 | no FnGuide field at all |
| cost_of_sales | 2024A | 7880 | 3039 | 4841 | no FnGuide field at all |
| pretax_income | 2024A | 7880 | 3356 | 4524 | no FnGuide field at all |
| tax_expense | 2024A | 7880 | 3227 | 4653 | no FnGuide field at all |
| interest_expense | 2024A | 7880 | 161 | 7719 | no FnGuide field at all |
| cash | 2024A | 7880 | 3377 | 4503 | no FnGuide field at all |

VERDICT: PASS
