-- Schema of the ledger database (SQLite). load.py runs this file, then fills the tables.

DROP VIEW IF EXISTS money;
DROP TABLE IF EXISTS transactions;
DROP TABLE IF EXISTS sources;
DROP TABLE IF EXISTS import_rejects;

-- One row per line of the log file. id is the line number in the file (the header is line 1),
-- so a row can always be found again in the original log.
CREATE TABLE transactions (
    id         INTEGER PRIMARY KEY,
    launch     INTEGER NOT NULL,   -- random number the game session got at launch
    session_s  INTEGER NOT NULL,   -- engine clock in seconds when the row was written
    game_day   INTEGER NOT NULL,   -- in-game day
    game_clock TEXT    NOT NULL,   -- in-game time, HH:MM
    delta      INTEGER NOT NULL,   -- change of the balance; 0 for technical rows
    balance    INTEGER NOT NULL,   -- balance after the change
    source     TEXT    NOT NULL,   -- who moved the money (see table sources)
    detail     TEXT    NOT NULL DEFAULT ''
);

CREATE INDEX idx_transactions_source ON transactions (source);
CREATE INDEX idx_transactions_day    ON transactions (game_day);

-- Lookup table for the source codes, loaded from data/sources.csv.
-- kind: income, expense, mixed, internal (moved between own accounts) or technical (kept out of the totals).
CREATE TABLE sources (
    source TEXT PRIMARY KEY,
    label  TEXT NOT NULL,
    kind   TEXT NOT NULL CHECK (kind IN ('income', 'expense', 'mixed', 'internal', 'technical'))
);

-- Lines of the log file that could not be loaded, with the reason. Nothing is dropped silently.
CREATE TABLE import_rejects (
    line_no INTEGER NOT NULL,
    raw     TEXT    NOT NULL,
    reason  TEXT    NOT NULL
);

-- Real money movements only. Left out: technical rows (heartbeat, statement, scene) and rows written from the
-- main menu before a save was loaded (game day 0; they carry the balance of an empty new game).
-- A source that is missing from the lookup table stays in, so it cannot disappear from the totals.
CREATE VIEW money AS
SELECT t.*
FROM transactions AS t
LEFT JOIN sources AS s ON s.source = t.source
WHERE (s.kind IS NULL OR s.kind <> 'technical')
  AND t.game_day > 0;
