-- Data checks. Each line is one check with the number of rows that fail it. 0 means the check passes.
SELECT 'source missing from the lookup table' AS check_name, COUNT(*) AS failing_rows
FROM transactions AS t
LEFT JOIN sources AS s ON s.source = t.source
WHERE s.source IS NULL

UNION ALL
SELECT 'heartbeat or statement row with a money change', COUNT(*)
FROM transactions
WHERE source IN ('heartbeat', 'statement') AND delta <> 0

UNION ALL
SELECT 'money row with a change of 0', COUNT(*)
FROM money
WHERE delta = 0

UNION ALL
SELECT 'income source with a negative change', COUNT(*)
FROM transactions AS t
JOIN sources AS s ON s.source = t.source
WHERE s.kind = 'income' AND t.delta < 0

UNION ALL
SELECT 'expense source with a positive change', COUNT(*)
FROM transactions AS t
JOIN sources AS s ON s.source = t.source
WHERE s.kind = 'expense' AND t.delta > 0

UNION ALL
SELECT 'negative balance', COUNT(*)
FROM transactions
WHERE balance < 0

UNION ALL
SELECT 'row booked twice (same launch, second, change, balance and source)', COALESCE(SUM(copies - 1), 0)
FROM (
    SELECT COUNT(*) AS copies
    FROM money
    GROUP BY launch, session_s, delta, balance, source
    HAVING COUNT(*) > 1
)

UNION ALL
SELECT 'line rejected at import', COUNT(*)
FROM import_rejects
