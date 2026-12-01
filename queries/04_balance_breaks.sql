-- Reconciliation: every row must continue the row before it (previous balance + delta = balance).
-- A row that does not is a "break": the balance moved without a booked change.
-- Two kinds of rows are skipped: statement rows (they carry the balance of the statement moment, not of the moment
-- they were written) and rows from the main menu (game day 0).
-- likely_cause sorts the breaks, so that only the unexplained ones need a closer look:
--   new launch           first row after the game was started again (another save may be loaded)
--   game time went back  an earlier save was loaded during the same launch
--   unexplained          none of the above
WITH chain AS (
    SELECT
        id, launch, game_day, game_clock, source, delta, balance,
        LAG(balance)    OVER (ORDER BY id) AS prev_balance,
        LAG(launch)     OVER (ORDER BY id) AS prev_launch,
        LAG(game_day)   OVER (ORDER BY id) AS prev_day,
        LAG(game_clock) OVER (ORDER BY id) AS prev_clock
    FROM transactions
    WHERE source <> 'statement'
      AND game_day > 0
)
SELECT
    id, game_day, game_clock, source, delta,
    prev_balance,
    prev_balance + delta             AS expected_balance,
    balance                          AS booked_balance,
    balance - (prev_balance + delta) AS difference,
    CASE
        WHEN launch <> prev_launch THEN 'new launch'
        WHEN game_day < prev_day OR (game_day = prev_day AND game_clock < prev_clock) THEN 'game time went back'
        ELSE 'unexplained'
    END AS likely_cause
FROM chain
WHERE prev_balance IS NOT NULL
  AND balance <> prev_balance + delta
ORDER BY id
