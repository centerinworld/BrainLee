"""Create the immutable invalidation journal and mark the known v1 ledger invalid."""
from __future__ import annotations

import argparse
import json
from db_compat import connect_primary_db


DDL = [
"""
CREATE TABLE IF NOT EXISTS paper_engine_v1_account_events (
    account_event_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id BIGINT NOT NULL REFERENCES paper_engine_v1_accounts(account_id),
    event_type TEXT NOT NULL CHECK (event_type IN ('INVALID_LEDGER','ACCOUNT_ENABLED','ACCOUNT_DISABLED')),
    detail_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);""",
"""
CREATE OR REPLACE FUNCTION paper_engine_v1_reject_account_event_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'paper_engine_v1 account events are append-only';
END $$;""",
"DROP TRIGGER IF EXISTS account_events_reject_update_delete ON paper_engine_v1_account_events",
"""CREATE TRIGGER account_events_reject_update_delete BEFORE UPDATE OR DELETE ON paper_engine_v1_account_events
FOR EACH ROW EXECUTE FUNCTION paper_engine_v1_reject_account_event_mutation()""",
"DROP TRIGGER IF EXISTS account_events_reject_truncate ON paper_engine_v1_account_events",
"""CREATE TRIGGER account_events_reject_truncate BEFORE TRUNCATE ON paper_engine_v1_account_events
FOR EACH STATEMENT EXECUTE FUNCTION paper_engine_v1_reject_account_event_mutation()""",
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--account-id', type=int, action='append', required=True)
    parser.add_argument('--reason', required=True)
    args = parser.parse_args()
    conn = connect_primary_db(timeout=60)
    try:
        for statement in DDL:
            conn.execute(statement)
        rows = conn.execute("SELECT account_id FROM paper_engine_v1_accounts WHERE account_id = ANY(?)", (args.account_id,)).fetchall()
        for (account_id,) in rows:
            exists = conn.execute("SELECT 1 FROM paper_engine_v1_account_events WHERE account_id=? AND event_type='INVALID_LEDGER'", (account_id,)).fetchone()
            if not exists:
                conn.execute("INSERT INTO paper_engine_v1_account_events(account_id,event_type,detail_json) VALUES(?, 'INVALID_LEDGER', CAST(? AS jsonb))", (account_id, json.dumps({'reason': args.reason}, ensure_ascii=False)))
        conn.commit()
        print({'account_events_created': len(rows), 'invalidated_account_ids': [int(r[0]) for r in rows]})
    finally:
        conn.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
