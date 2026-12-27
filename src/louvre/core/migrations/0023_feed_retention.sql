-- Each position is good through day 30 after we last handed it out.
ALTER TABLE feed_positions ADD COLUMN kept_on date NOT NULL DEFAULT current_date;
CREATE INDEX feed_positions_by_age ON feed_positions (kept_on);

-- Move the first available number every 30 days, independently of what anyone has read. Prune only below
-- that number so even an unusually busy stream cannot reuse a forgotten cursor. Four billion numbers a
-- month per stream leave thousands of years within JSON's exact integers. Keep base for pre-0020 cursors.
ALTER TABLE feed_start ADD COLUMN started_on date NOT NULL DEFAULT current_date;
CREATE VIEW feed_floor AS
SELECT base + ((current_date - started_on) / 30)::bigint * 4294967296 AS first FROM feed_start;
