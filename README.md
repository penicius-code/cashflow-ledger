# cashflow-ledger

A transaction log loaded into SQLite, checked with SQL queries and served through a small read-only REST API with a request log. The data is a real log: 2,822 rows written by my [Cashflow](https://github.com/penicius-code/cyberpunk2077-mods/tree/main/mods/cashflow) mod, which records every change of the player's money in Cyberpunk 2077 with its source.
Version 1.0.0 | Python 3.11, standard library only | Status: 12 automated tests pass on Windows; the Postman collection has not been run in Postman yet

> Not affiliated with any game developer or publisher. No game files are included. The sample log holds in-game money movements only.

## The problem

The Cashflow mod writes one line per money change: amount, balance after the change, and who moved the money. A text file answers "what happened last" but not "does the log add up". I wanted to know whether every balance follows from the row before it, where it does not, and why.

## What I built

| File | Does |
|---|---|
| `load.py` | Loads the log (CSV text) into SQLite. Lines that cannot be loaded go into a reject table with the reason. Loading twice gives the same database |
| `schema.sql` | Three tables (`transactions`, `sources`, `import_rejects`) and the view `money` (real money movements only) |
| `queries/*.sql` | Eight queries: overview, totals per source, totals per game day, balance reconciliation, breaks by cause, data checks, largest changes, bank transfers |
| `run_query.py` | Runs a query file and prints the result as a table |
| `api.py` | Read-only REST API over the database (JSON, GET only, local address only) with a request log |
| `check_api.py` | Calls each endpoint, runs the matching SQL directly and compares the two: the interface must report what the database holds |
| `postman/` | Postman collection with ten requests and their checks, including the error cases |
| `tests/` | 12 tests: loading, reject handling, every query, a second calculation in plain Python, the API |

## Quick start

```text
python load.py                                 loaded 2822 rows, rejected 0 lines
python run_query.py queries/05_breaks_by_cause.sql
python run_query.py --all                      every query in queries/
python api.py                                  starts the API on http://127.0.0.1:8765
python check_api.py                            (second terminal) 14 checks, 0 failed
python -m unittest discover -s tests -v
```

## The data

One row per line of the log. `id` is the line number in the file, so every row can be found again in the original.

| Column | Meaning |
|---|---|
| `launch` | number the game session got at launch |
| `session_s` | engine clock in seconds when the row was written |
| `game_day`, `game_clock` | in-game day and time |
| `delta` | change of the balance (0 for technical rows) |
| `balance` | balance after the change |
| `source` | who moved the money: `vendor`, `loot`, `bounty`, `bills`, `transfer`, ... (labels in `data/sources.csv`) |
| `detail` | free text from the mod |

Three kinds of rows are technical and stay out of the totals: `heartbeat` (a sign of life every 5 minutes), `statement` (the daily statement line) and `scene` (the game swaps the balance during a cutscene). Rows with game day 0 are written from the main menu before a save is loaded and stay out as well.

## Worked case: does the log add up?

**Check.** Every row must continue the row before it: previous balance + delta = balance. `queries/04_balance_breaks.sql` compares each row with the one before it (`LAG` window function) and lists every row where that fails.

**Result.** 35 breaks in 2,822 rows. Most have an ordinary reason, so the query sorts them:

```text
likely_cause         breaks  sum_of_differences
-------------------  ------  ------------------
new launch           28      213168
game time went back  4       -7279949
unexplained          3       -48
```

- **new launch (28):** the first row after the game was started again. A different save may have been loaded, so the balance may differ.
- **game time went back (4):** the in-game clock jumps backwards inside one launch: an earlier save was loaded.
- **unexplained (3):** these needed a closer look.

**The three unexplained rows.**

```text
id    game_day  game_clock  source     delta  prev_balance  expected_balance  booked_balance  difference
868   1329      00:14       heartbeat  0      62400         62400             62352           -48
2630  1338      18:01       heartbeat  0      65469         65469             68589           3120
2631  1338      18:01       loot       3120   68589         71709             68589           -3120
```

- **Rows 2630 and 2631 cancel out (+3120, -3120).** Both carry the same second. The heartbeat already shows the balance after the loot, and the loot row follows it. The two lines were written in the wrong order. No money is missing.
- **Row 868: 48 are missing.** The row before it (867) is a bounty payout of 400. The mod Night City Finance takes a 12 % cut of bounty payouts, and 12 % of 400 is 48. The cut was taken, but no row was booked for it. This is the one real gap in the log: a change the listener did not record.

**A second finding from the data checks** (`queries/06_data_quality.sql`): 21 rows carry a sign that contradicts their source, for example a payout of 44,000 booked as "taxes and fees", or a deduction of 57 booked as "police bounties". All 21 sit next to a payout and its 12 % deduction written in the same second, and the label landed one row off: row 39 is a payout of 44,000 booked as "taxes and fees" while its deduction of 5,280 in the next row has no label; row 1881 is the deduction of 57 after a bounty of 475, booked as a bounty. The amounts and balances are right; the labels are not. Totals per source are therefore off for `bills`, `bounty`, `jobs` and `other`, and the overall total is not.

Both findings are open points for the Cashflow mod.

## The REST API

```text
GET /health                      service status and row count
GET /transactions                filters: source, day, min_abs, limit (1-500, default 50), offset
GET /transactions/<id>           one row
GET /summary/sources             money in and out per source; filter: day
GET /summary/days                money in, out and net per game day
GET /balance-breaks              the reconciliation result; filter: cause
```

```text
> curl "http://127.0.0.1:8765/transactions/868"
{"id": 868, "launch": 392349, "session_s": 1028144, "game_day": 1329, "game_clock": "00:14", "delta": 0, "balance": 62352, "source": "heartbeat", "detail": ""}

> curl "http://127.0.0.1:8765/transactions?limit=abc"
{"error": "parameter 'limit' must be a whole number, got 'abc'"}
```

Status codes: 200 for an answer, 400 for a bad parameter (the error text names it), 404 for an unknown path or id, 405 for anything but GET, 500 for a database error. The database is opened read-only.

Every request goes into `logs/api.log` with time, level, method, path, status code and duration; failed requests carry the reason:

```text
2026-11-28 20:23:38,601 INFO    GET /transactions/868 -> 200 in 0.7 ms
2026-11-28 20:23:38,972 WARNING GET /transactions?limit=abc -> 400 in 0.3 ms | parameter 'limit' must be a whole number, got 'abc'
2026-11-28 20:23:38,974 WARNING GET /transactions/999999999 -> 404 in 0.3 ms | no transaction with id 999999999
```

`check_api.py` is the check between interface and database. For example it asks the API for the net amount per source and runs `SELECT source, SUM(delta) FROM money GROUP BY source` itself; the two must be equal.

**Postman:** import `postman/cashflow-ledger.postman_collection.json`, start `api.py`, run the collection. The variable `baseUrl` holds the address.

## Requirements

- Python 3.11 or later (SQLite 3.25 or later for the window functions; Python 3.11 brings a newer one)
- No packages to install
- Postman, only for the collection

## Using your own log

`python load.py --csv <path to cashflow.txt> --db my.db`, then add `--db my.db` to the other commands. The file must have the header `launch,session_s,game_day,game_clock,delta,balance,source,detail`.

## Known limits

- The likely cause of a break is a rule of thumb from three columns. "new launch" does not prove that a different save was loaded.
- The API is a local tool: no sign-in, one address (127.0.0.1), not meant to be reachable from a network.
- SQLite only. The queries use standard SQL (joins, `GROUP BY` / `HAVING`, common table expressions, `LAG`), but they were not run on another database.

## Licence

MIT, see [LICENSE](LICENSE).

Built with AI assistance (Claude); designed, tested and maintained by me.
