-- Money in and out per source, with the readable label from the lookup table.
SELECT
    m.source,
    COALESCE(s.label, '(not in lookup table)')            AS label,
    COUNT(*)                                              AS changes,
    SUM(CASE WHEN m.delta > 0 THEN m.delta ELSE 0 END)    AS money_in,
    SUM(CASE WHEN m.delta < 0 THEN -m.delta ELSE 0 END)   AS money_out,
    SUM(m.delta)                                          AS net
FROM money AS m
LEFT JOIN sources AS s ON s.source = m.source
GROUP BY m.source, s.label
ORDER BY changes DESC
