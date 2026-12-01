-- Summary of query 04: how many breaks per likely cause, and how much money they add up to.
WITH chain AS (
    SELECT
        id, launch, game_day, game_clock, delta, balance,
        LAG(balance)    OVER (ORDER BY id) AS prev_balance,
        LAG(launch)     OVER (ORDER BY id) AS prev_launch,
        LAG(game_day)   OVER (ORDER BY id) AS prev_day,
        LAG(game_clock) OVER (ORDER BY id) AS prev_clock
    FROM transactions
    WHERE source <> 'statement'
      AND game_day > 0
),
breaks AS (
    SELECT
        balance - (prev_balance + delta) AS difference,
        CASE
            WHEN launch <> prev_launch THEN 'new launch'
            WHEN game_day < prev_day OR (game_day = prev_day AND game_clock < prev_clock) THEN 'game time went back'
            ELSE 'unexplained'
        END AS likely_cause
    FROM chain
    WHERE prev_balance IS NOT NULL
      AND balance <> prev_balance + delta
)
SELECT likely_cause, COUNT(*) AS breaks, SUM(difference) AS sum_of_differences
FROM breaks
GROUP BY likely_cause
ORDER BY breaks DESC
