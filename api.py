"""Read-only REST API over the ledger database. Standard library only.

usage: python api.py [--db ledger.db] [--port 8765] [--log logs/api.log]

Endpoints (GET only, JSON answers):
  /health                     is the service up, and how many rows does it see
  /transactions               list of rows; filters: source, day, min_abs, limit (1-500, default 50), offset
  /transactions/<id>          one row by its id (the line number in the log file)
  /summary/sources            money in and out per source; filter: day
  /summary/days               money in, out and net per game day
  /balance-breaks             rows where previous balance + delta is not the booked balance; filter: cause

Every request is written to the log file: time, method, path, status code, duration, and the error text if any.
The server listens on 127.0.0.1 only and opens the database read-only.
"""
import argparse
import json
import logging
import re
import sqlite3
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
BREAKS_SQL = (HERE / "queries" / "04_balance_breaks.sql").read_text(encoding="utf-8")
CAUSES = ("new launch", "game time went back", "unexplained")
log = logging.getLogger("ledger-api")


class ApiError(Exception):
    """An error the caller caused; it becomes an HTTP 4xx answer with a JSON body."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def whole_number(params, name, default=None, lowest=None, highest=None):
    """Read a query parameter as a whole number, or raise a 400 error that names the parameter."""
    if name not in params:
        return default
    text = params[name][-1]
    try:
        value = int(text)
    except ValueError:
        raise ApiError(400, "parameter '%s' must be a whole number, got '%s'" % (name, text)) from None
    if lowest is not None and value < lowest:
        raise ApiError(400, "parameter '%s' must be %d or more, got %d" % (name, lowest, value))
    if highest is not None and value > highest:
        raise ApiError(400, "parameter '%s' must be %d or less, got %d" % (name, highest, value))
    return value


def rows_as_dicts(cursor):
    names = [d[0] for d in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def health(con, params):
    count, last_id = con.execute("SELECT COUNT(*), MAX(id) FROM transactions").fetchone()
    return {"status": "ok", "rows": count, "last_id": last_id}


def list_transactions(con, params):
    where, values = [], []
    if "source" in params:
        source = params["source"][-1]
        if con.execute("SELECT 1 FROM sources WHERE source = ?", (source,)).fetchone() is None:
            raise ApiError(400, "unknown source '%s'" % source)
        where.append("source = ?")
        values.append(source)
    day = whole_number(params, "day", lowest=0)
    if day is not None:
        where.append("game_day = ?")
        values.append(day)
    min_abs = whole_number(params, "min_abs", lowest=0)
    if min_abs is not None:
        where.append("ABS(delta) >= ?")
        values.append(min_abs)
    limit = whole_number(params, "limit", default=50, lowest=1, highest=500)
    offset = whole_number(params, "offset", default=0, lowest=0)
    condition = (" WHERE " + " AND ".join(where)) if where else ""
    total = con.execute("SELECT COUNT(*) FROM transactions" + condition, values).fetchone()[0]
    cursor = con.execute("SELECT * FROM transactions" + condition + " ORDER BY id LIMIT ? OFFSET ?",
                         values + [limit, offset])
    return {"total": total, "limit": limit, "offset": offset, "items": rows_as_dicts(cursor)}


def one_transaction(con, row_id):
    items = rows_as_dicts(con.execute("SELECT * FROM transactions WHERE id = ?", (row_id,)))
    if not items:
        raise ApiError(404, "no transaction with id %d" % row_id)
    return items[0]


def summary_sources(con, params):
    day = whole_number(params, "day", lowest=0)
    condition, values = ("WHERE m.game_day = ?", [day]) if day is not None else ("", [])
    cursor = con.execute(
        "SELECT m.source, COALESCE(s.label, m.source) AS label, COUNT(*) AS changes, "
        "SUM(CASE WHEN m.delta > 0 THEN m.delta ELSE 0 END) AS money_in, "
        "SUM(CASE WHEN m.delta < 0 THEN -m.delta ELSE 0 END) AS money_out, "
        "SUM(m.delta) AS net "
        "FROM money AS m LEFT JOIN sources AS s ON s.source = m.source " + condition +
        " GROUP BY m.source, s.label ORDER BY changes DESC", values)
    return {"day": day, "items": rows_as_dicts(cursor)}


def summary_days(con, params):
    cursor = con.execute(
        "SELECT game_day, COUNT(*) AS changes, "
        "SUM(CASE WHEN delta > 0 THEN delta ELSE 0 END) AS money_in, "
        "SUM(CASE WHEN delta < 0 THEN -delta ELSE 0 END) AS money_out, "
        "SUM(delta) AS net FROM money GROUP BY game_day ORDER BY game_day")
    return {"items": rows_as_dicts(cursor)}


def balance_breaks(con, params):
    items = rows_as_dicts(con.execute(BREAKS_SQL))
    if "cause" in params:
        cause = params["cause"][-1]
        if cause not in CAUSES:
            raise ApiError(400, "parameter 'cause' must be one of: %s" % ", ".join(CAUSES))
        items = [item for item in items if item["likely_cause"] == cause]
    return {"total": len(items), "items": items}


ROUTES = {
    "/health": health,
    "/transactions": list_transactions,
    "/summary/sources": summary_sources,
    "/summary/days": summary_days,
    "/balance-breaks": balance_breaks,
}


def answer(db_path, path, params):
    """Find the endpoint for the path and return its result. Raises ApiError for 4xx cases."""
    con = sqlite3.connect("file:%s?mode=ro" % Path(db_path).as_posix(), uri=True)
    try:
        if path in ROUTES:
            return ROUTES[path](con, params)
        match = re.fullmatch(r"/transactions/(\d+)", path)
        if match:
            return one_transaction(con, int(match.group(1)))
        raise ApiError(404, "no such endpoint: %s" % path)
    finally:
        con.close()


class Handler(BaseHTTPRequestHandler):
    db_path = None  # set by make_server

    def do_GET(self):
        started = time.perf_counter()
        url = urlparse(self.path)
        path = url.path.rstrip("/") or "/"
        error = ""
        try:
            status, body = 200, answer(self.db_path, path, parse_qs(url.query))
        except ApiError as err:
            status, body, error = err.status, {"error": err.message}, err.message
        except sqlite3.Error as err:
            status, body, error = 500, {"error": "database error"}, "database error: %s" % err
        self.send_json(status, body)
        self.write_log(status, started, error)

    def refuse(self):
        started = time.perf_counter()
        self.send_json(405, {"error": "this API is read-only: use GET"}, {"Allow": "GET"})
        self.write_log(405, started, "method not allowed")

    do_POST = do_PUT = do_PATCH = do_DELETE = refuse

    def send_json(self, status, body, extra_headers=None):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def write_log(self, status, started, error):
        ms = (time.perf_counter() - started) * 1000
        level = logging.INFO if status < 400 else logging.WARNING if status < 500 else logging.ERROR
        log.log(level, "%s %s -> %d in %.1f ms%s", self.command, self.path, status, ms, " | " + error if error else "")

    def log_message(self, format, *args):
        pass  # the request line is written by write_log instead of the default stderr output


def make_server(db_path, port=8765):
    """Create the server (port 0 picks a free port). Call serve_forever() on the result."""
    handler = type("LedgerHandler", (Handler,), {"db_path": str(db_path)})
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


def main():
    parser = argparse.ArgumentParser(description="Read-only REST API over the ledger database.")
    parser.add_argument("--db", default=str(HERE / "ledger.db"))
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--log", default=str(HERE / "logs" / "api.log"))
    args = parser.parse_args()
    if not Path(args.db).exists():
        raise SystemExit("database not found: %s (run load.py first)" % args.db)

    Path(args.log).parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s",
                        handlers=[logging.FileHandler(args.log, encoding="utf-8"), logging.StreamHandler()])
    server = make_server(args.db, args.port)
    log.info("listening on http://127.0.0.1:%d, database %s", server.server_address[1], Path(args.db).name)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log.info("stopped")


if __name__ == "__main__":
    main()
