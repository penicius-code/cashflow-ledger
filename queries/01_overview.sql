-- Size of the ledger: how many rows, how many of them moved money, which period they cover.
SELECT
    (SELECT COUNT(*) FROM transactions)                             AS all_rows,
    (SELECT COUNT(*) FROM money)                                    AS money_rows,
    (SELECT COUNT(DISTINCT launch) FROM transactions)               AS launches,
    (SELECT COUNT(DISTINCT game_day) FROM money)                    AS game_days,
    (SELECT MIN(game_day) FROM money)                               AS first_day,
    (SELECT MAX(game_day) FROM money)                               AS last_day,
    (SELECT balance FROM transactions ORDER BY id DESC LIMIT 1)     AS last_balance,
    (SELECT COUNT(*) FROM import_rejects)                           AS rejected_lines
