"""Load a Cashflow log (CSV text) into a SQLite database.

usage: python load.py [--csv data/cashflow-sample.csv] [--db ledger.db]

The database is rebuilt from scratch on every run, so loading the same file twice gives the same result.
Lines that cannot be loaded go into the table import_rejects with the reason.
"""
import argparse
import csv
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
COLUMNS = ["launch", "session_s", "game_day", "game_clock", "delta", "balance", "source", "detail"]
NUMBER_COLUMNS = ["launch", "session_s", "game_day", "delta", "balance"]


def check_line(fields):
    """Return (values, None) for a good line or (None, reason) for a bad one."""
    if len(fields) != len(COLUMNS):
        return None, "expected %d fields, found %d" % (len(COLUMNS), len(fields))
    row = dict(zip(COLUMNS, fields))
    for name in NUMBER_COLUMNS:
        try:
            row[name] = int(row[name])
        except ValueError:
            return None, "%s is not a whole number: %r" % (name, row[name])
    if not row["source"]:
        return None, "source is empty"
    return [row[name] for name in COLUMNS], None


def build(csv_path, db_path, sources_path=HERE / "data" / "sources.csv", schema_path=HERE / "schema.sql"):
    """Create the database and return (rows loaded, lines rejected)."""
    con = sqlite3.connect(db_path)
    con.executescript(Path(schema_path).read_text(encoding="utf-8"))

    with open(sources_path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            con.execute("INSERT INTO sources (source, label, kind) VALUES (?, ?, ?)",
                        (row["source"], row["label"], row["kind"]))

    loaded = rejected = 0
    with open(csv_path, encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        if header != COLUMNS:
            con.close()
            raise ValueError("unexpected header in %s: %r" % (csv_path, header))
        for line_no, fields in enumerate(reader, start=2):
            values, reason = check_line(fields)
            if reason:
                con.execute("INSERT INTO import_rejects (line_no, raw, reason) VALUES (?, ?, ?)",
                            (line_no, ",".join(fields), reason))
                rejected += 1
            else:
                con.execute("INSERT INTO transactions (id, launch, session_s, game_day, game_clock, delta, balance, "
                            "source, detail) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [line_no] + values)
                loaded += 1
    con.commit()
    con.close()
    return loaded, rejected


def main():
    parser = argparse.ArgumentParser(description="Load a Cashflow log into SQLite.")
    parser.add_argument("--csv", default=str(HERE / "data" / "cashflow-sample.csv"))
    parser.add_argument("--db", default=str(HERE / "ledger.db"))
    args = parser.parse_args()
    try:
        loaded, rejected = build(args.csv, args.db)
    except (OSError, ValueError) as err:
        sys.exit("load failed: %s" % err)
    print("loaded %d rows, rejected %d lines -> %s" % (loaded, rejected, args.db))
    if rejected:
        print("see the rejected lines with: SELECT * FROM import_rejects;")


if __name__ == "__main__":
    main()
