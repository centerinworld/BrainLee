-- NEWS GOV 2: korea.kr RSS and Biz한국 RSS retirement. NOT applied by this patch.
-- Before: SELECT COUNT(*) FROM news_source WHERE name LIKE '정부_%' OR url ILIKE '%bizhankook%';
-- After:  SELECT COUNT(*) FROM news_source WHERE active AND (name LIKE '정부_%' OR url ILIKE '%bizhankook%');
-- Current read-only run: 7 matching rows, 0 equivalent korea-gov category mappings confirmed; deactivate all.
-- Keep this migration standalone when rehearsed without the base news migration.
ALTER TABLE news_source ADD COLUMN IF NOT EXISTS failure_reason TEXT;
ALTER TABLE news_source ADD COLUMN IF NOT EXISTS failure_at TIMESTAMPTZ;
ALTER TABLE news_source ADD COLUMN IF NOT EXISTS retry_after TIMESTAMPTZ;

UPDATE news_source
SET active = FALSE, failure_reason = 'retired_source: legacy RSS endpoint unavailable; no equivalent category mapping confirmed',
    failure_at = COALESCE(failure_at, now()), retry_after = NULL
WHERE name LIKE '정부_%' OR url ILIKE '%bizhankook%';

-- Rollback (owner-reviewed; restores only rows targeted by this migration):
-- UPDATE news_source SET active=TRUE, failure_reason=NULL, failure_at=NULL, retry_after=NULL
-- WHERE name LIKE '정부_%' OR url ILIKE '%bizhankook%';
