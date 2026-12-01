-- The 15 largest single money changes, with the readable source label.
SELECT m.id, m.game_day, m.game_clock, m.delta, m.balance, COALESCE(s.label, m.source) AS source, m.detail
FROM money AS m
LEFT JOIN sources AS s ON s.source = m.source
ORDER BY ABS(m.delta) DESC, m.id
LIMIT 15
