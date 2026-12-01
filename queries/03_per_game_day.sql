-- One line per game day: money in, money out, net, and the balance after the last row of that day.
WITH day_totals AS (
    SELECT
        game_day,
        COUNT(*)                                          AS changes,
        SUM(CASE WHEN delta > 0 THEN delta ELSE 0 END)    AS money_in,
        SUM(CASE WHEN delta < 0 THEN -delta ELSE 0 END)   AS money_out,
        SUM(delta)                                        AS net,
        MAX(id)                                           AS last_id
    FROM money
    GROUP BY game_day
)
SELECT d.game_day, d.changes, d.money_in, d.money_out, d.net, t.balance AS closing_balance
FROM day_totals AS d
JOIN transactions AS t ON t.id = d.last_id
ORDER BY d.game_day
