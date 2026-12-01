"""Check the running API against the database: the interface must report what the database holds.

usage: python check_api.py [--url http://127.0.0.1:8765] [--db ledger.db]

Each check calls one endpoint, runs the matching SQL directly, and compares the two.
Prints one PASS or FAIL line per check. Exit code 0 when all pass, 1 otherwise.
"""
import argparse
import json
import sqlite3
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent


def call(base_url, path, method="GET"):
    """Return (status code, parsed JSON body) for one request. 4xx and 5xx answers are returned, not raised."""
    request = urllib.request.Request(base_url + path, method=method)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def run_checks(base_url, db_path):
    """Return a list of (passed, name, detail)."""
    con = sqlite3.connect("file:%s?mode=ro" % Path(db_path).as_posix(), uri=True)
    one = lambda sql, *args: con.execute(sql, args).fetchone()[0]  # noqa: E731
    results = []

    def check(name, got, expected):
        results.append((got == expected, name, "got %r, expected %r" % (got, expected)))

    status, body = call(base_url, "/health")
    check("health answers 200", status, 200)
    check("health row count equals the table", body.get("rows"), one("SELECT COUNT(*) FROM transactions"))

    status, body = call(base_url, "/transactions?source=bounty&limit=500")
    check("bounty filter: total equals SQL count", body.get("total"),
          one("SELECT COUNT(*) FROM transactions WHERE source = 'bounty'"))
    check("bounty filter: only bounty rows returned", {item["source"] for item in body.get("items", [])}, {"bounty"})

    status, body = call(base_url, "/transactions?limit=5&offset=10")
    ids = [row[0] for row in con.execute("SELECT id FROM transactions ORDER BY id LIMIT 5 OFFSET 10")]
    check("paging returns the same rows as LIMIT / OFFSET", [item["id"] for item in body.get("items", [])], ids)

    first_id = one("SELECT MIN(id) FROM transactions")
    status, body = call(base_url, "/transactions/%d" % first_id)
    check("single row: balance equals the table", body.get("balance"),
          one("SELECT balance FROM transactions WHERE id = ?", first_id))

    status, body = call(base_url, "/summary/sources")
    api_net = {item["source"]: item["net"] for item in body.get("items", [])}
    sql_net = dict(con.execute("SELECT source, SUM(delta) FROM money GROUP BY source"))
    check("net per source equals SQL", api_net, sql_net)

    status, body = call(base_url, "/summary/days")
    check("sum of the daily nets equals the sum of all money rows",
          sum(item["net"] for item in body.get("items", [])), one("SELECT SUM(delta) FROM money"))

    status, body = call(base_url, "/balance-breaks?cause=unexplained")
    check("unexplained breaks: only that cause returned",
          {item["likely_cause"] for item in body.get("items", [])} <= {"unexplained"}, True)

    # Error handling: the caller must get a clear status code and a JSON error text.
    status, body = call(base_url, "/transactions?limit=abc")
    check("bad number -> 400 with an error text", (status, "error" in body), (400, True))
    status, body = call(base_url, "/transactions?source=nosuchsource")
    check("unknown source -> 400", status, 400)
    status, body = call(base_url, "/transactions/999999999")
    check("unknown id -> 404", status, 404)
    status, body = call(base_url, "/nosuchpath")
    check("unknown path -> 404", status, 404)
    status, body = call(base_url, "/transactions", method="POST")
    check("write attempt -> 405", status, 405)

    con.close()
    return results


def main():
    parser = argparse.ArgumentParser(description="Compare the API answers with the database.")
    parser.add_argument("--url", default="http://127.0.0.1:8765")
    parser.add_argument("--db", default=str(HERE / "ledger.db"))
    args = parser.parse_args()
    try:
        results = run_checks(args.url.rstrip("/"), args.db)
    except urllib.error.URLError as err:
        sys.exit("cannot reach %s: %s (is api.py running?)" % (args.url, err.reason))
    for passed, name, detail in results:
        print("%s  %s%s" % ("PASS" if passed else "FAIL", name, "" if passed else "  (" + detail + ")"))
    failed = sum(1 for passed, _, _ in results if not passed)
    print("%d checks, %d failed" % (len(results), failed))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
