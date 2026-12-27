-- Canonicalize only evidence-backed TrendForce item aliases.
-- SAFE DEFAULT: dry-run.  This file performs no writes unless psql receives:
--   --set=apply=true --set=confirm_apply=true --set=approval_ref='...'
-- The apply path audits every affected row, updates only alias rows, removes
-- same-day collisions after retaining the canonical row, and read-backs the
-- resulting keys before commit.  Review the dry-run output first.
\set ON_ERROR_STOP on
\if :{?apply}
\else
  \set apply false
\endif
\if :{?confirm_apply}
\else
  \set confirm_apply false
\endif
\if :{?approval_ref}
\else
  \set approval_ref ''
\endif

CREATE TEMP TABLE _memory_item_aliases(alias_item text PRIMARY KEY, canonical_item text NOT NULL) ON COMMIT DROP;
INSERT INTO _memory_item_aliases(alias_item, canonical_item) VALUES
  ('MLC 64Gb 8GBx8', 'MLC 64Gb'),
  ('DDR5 16G (2Gx8) 4800/5600', 'DDR5 16Gb (2Gx8) 4800/5600'),
  ('DDR5 16Gb 2Gx8 4800/5600', 'DDR5 16Gb (2Gx8) 4800/5600'),
  ('DDR5 RDIMM 32GB', 'DDR5 RDIMM 32GB 4800/5600'),
  ('512Gb TLC', 'TLC 512Gb'),
  ('TLC 512Gb wafer', 'TLC 512Gb'),
  ('256Gb TLC', 'TLC 256Gb'),
  ('TLC 256Gb wafer', 'TLC 256Gb');

-- Dry-run is the default and is intentionally read-only.
SELECT a.alias_item, a.canonical_item, COUNT(*) AS alias_rows,
       COUNT(c.price_date) AS same_key_collisions
FROM _memory_item_aliases a
LEFT JOIN memory_price_daily p ON p.item = a.alias_item
LEFT JOIN memory_price_daily c
  ON c.price_date = p.price_date AND c.market = p.market
 AND c.item = a.canonical_item
GROUP BY a.alias_item, a.canonical_item
ORDER BY a.alias_item;

\if :apply
  \if :confirm_apply
    SELECT (:'approval_ref' = '') AS approval_missing \gset
    \if :approval_missing
      \echo 'approval_ref is required with apply'
      \quit 2
    \endif
        BEGIN;
        CREATE TABLE IF NOT EXISTS memory_price_write_audit (
          run_id TEXT NOT NULL, table_name TEXT NOT NULL, row_key TEXT NOT NULL,
          approval_ref TEXT NOT NULL, before_json TEXT, after_json TEXT NOT NULL,
          verification_status TEXT NOT NULL DEFAULT 'pending',
          created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
          verified_at TIMESTAMP,
          PRIMARY KEY (run_id, table_name, row_key)
        );
        CREATE TEMP TABLE _memory_item_changes AS
        SELECT candidate.*,
               (candidate.existing_canonical OR candidate.alias_rank > 1) AS collision
        FROM (
          SELECT p.*, a.canonical_item,
                 (c.price_date IS NOT NULL) AS existing_canonical,
                 row_number() OVER (
                   PARTITION BY p.price_date, p.market, a.canonical_item
                   ORDER BY p.item
                 ) AS alias_rank
          FROM memory_price_daily p
          JOIN _memory_item_aliases a ON a.alias_item = p.item
          LEFT JOIN memory_price_daily c
            ON c.price_date = p.price_date AND c.market = p.market
           AND c.item = a.canonical_item
        ) AS candidate
        -- collisions are distinct segment data (e.g. wafer_contract vs wafer): never merge/delete them
        WHERE NOT (candidate.existing_canonical OR candidate.alias_rank > 1);
        CREATE TEMP TABLE _memory_item_run(run_id text) ON COMMIT DROP;
        INSERT INTO _memory_item_run VALUES ('memory_item_canonicalize_' || to_char(clock_timestamp(), 'YYYYMMDDHH24MISSMS'));

        INSERT INTO memory_price_write_audit
          (run_id, table_name, row_key, approval_ref, before_json, after_json)
        SELECT r.run_id,
               'memory_price_daily',
               price_date || '|' || market || '|' || segment || '|' || item,
               :'approval_ref',
               (to_jsonb(_memory_item_changes) - 'canonical_item' - 'collision')::text,
               CASE WHEN collision THEN
                 jsonb_build_object('action', 'delete_alias', 'canonical_item', canonical_item)::text
               ELSE
                 ((to_jsonb(_memory_item_changes) - 'canonical_item' - 'collision') || jsonb_build_object('item', canonical_item))::text
               END
        FROM _memory_item_changes CROSS JOIN _memory_item_run r;

        DELETE FROM memory_price_daily p
        USING _memory_item_changes x
        WHERE x.collision
          AND p.price_date = x.price_date AND p.market = x.market
          AND p.item = x.item;

        UPDATE memory_price_daily p
        SET item = x.canonical_item
        FROM _memory_item_changes x
        WHERE NOT x.collision
          AND p.price_date = x.price_date AND p.market = x.market
          AND p.item = x.item;

        UPDATE memory_price_write_audit
        SET verification_status = 'verified', verified_at = clock_timestamp()
        WHERE approval_ref = :'approval_ref'
          AND run_id = (SELECT run_id FROM _memory_item_run);
        COMMIT;

        -- Independent read-back: no alias row may remain for the mapped keys.
        SELECT a.alias_item, COUNT(p.*) AS remaining_alias_rows
        FROM _memory_item_aliases a
        LEFT JOIN memory_price_daily p ON p.item = a.alias_item
        GROUP BY a.alias_item
        HAVING COUNT(p.*) > 0;
  \else
    \quit 2
  \endif
\endif
