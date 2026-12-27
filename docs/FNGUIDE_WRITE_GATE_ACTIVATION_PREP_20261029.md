# FnGuide write-gate activation preparation

Status: review-only. No active path is changed by this document.

## Activation contract

`FNGUIDE_WRITE_GATE=1` enables the gate; unset/`0` keeps the current behavior.
When enabled, each candidate financial value is checked immediately before the write:

| Path | Current write site | Planned gate call |
|---|---|---|
| wcomp collector | `collectors/fnguide_financial_collector.py:949-1029` | `gate_financial_row(..., enforce_fnguide=True)` for each financial payload |
| integrity filler | `check_financial_integrity.py:638-665` | build a field payload and call the same gate before each direct UPDATE |
| integrity sync | `scripts/fnguide_integrity_sync.py:108-171` | build a field payload and call the same gate before each unit-error UPDATE |

The gate must remain opt-in until R1 approval. A rejection must not enter `data_fix_log`; it must append a structured record to the dedicated write-gate rejection log with `path`, stock key, field, source unit, reason code and timestamp. The caller then skips only that cell and continues the batch.

## Dry-run contract

Replay recent seven-day input rows without writing financial tables. Report `path × decision × reason_code`, and retain ten passing examples where the source is already normalized to KRW and no DART raw candidate exists. A live rerun of external FnGuide/DART collection is not part of this preparation.

## Unit endpoint check

The current wcomp endpoint is documented at `collectors/fnguide_financial_collector.py:720` as KRW hundred-million units converted with `×1e8`. No alternate 백만원 endpoint was confirmed in the local code; keep the conversion explicit and reject unnormalized `억원` payloads at the gate.

## Required tests before activation

Each of the three callers needs one rejection and one pass case. The shared gate already covers the 042700-style DART-raw rejection and normalized no-raw pass cases; caller-specific tests must be added when the R1 connection is approved.
