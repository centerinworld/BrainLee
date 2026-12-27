# OCFPAR1 — operating cash flow basis rule and exception registration

FnGuide's retained quarterly operating cash-flow value is a standalone-quarter value. DART cash-flow rows are cumulative year-to-date values and must be converted to a standalone quarter by subtracting the prior cumulative report. A DART-versus-FnGuide difference alone is therefore a source-basis difference, not evidence that PostgreSQL is wrong.

Register an explained exception only when all of the following are available: stock code and 2026 quarter; the current FnGuide snapshot path and value; DART Q2 and Q3 raw paths and values; the computed DART delta; and the comparison result. Preserve PostgreSQL when it matches FnGuide. Missing FnGuide or DART values are unclassifiable, not mismatches. A PostgreSQL correction requires a direct current FnGuide disagreement, writer-path evidence, and a regression test.
