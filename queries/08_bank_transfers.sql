-- Deposits to and withdrawals from the bank account per game day.
-- A deposit takes money out of the wallet (negative change), a withdrawal puts it back.
SELECT
    game_day,
    SUM(CASE WHEN delta < 0 THEN 1 ELSE 0 END)        AS deposits,
    SUM(CASE WHEN delta < 0 THEN -delta ELSE 0 END)   AS deposited,
    SUM(CASE WHEN delta > 0 THEN 1 ELSE 0 END)        AS withdrawals,
    SUM(CASE WHEN delta > 0 THEN delta ELSE 0 END)    AS withdrawn,
    SUM(-delta)                                       AS net_moved_to_bank
FROM transactions
WHERE source = 'transfer'
GROUP BY game_day
ORDER BY game_day
