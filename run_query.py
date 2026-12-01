"""Run one of the .sql files against the ledger database and print the result as a table.

usage: python run_query.py queries/04_balance_breaks.sql [--db ledger.db] [--max-rows 40]
       python run_query.py --all
"""
import argparse
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def run_file(con, sql_path):
    """Run the file (one SELECT statement per file) and return (column names, rows)."""
    cursor = con.execute(Path(sql_path).read_text(encoding="utf-8"))
    return [d[0] for d in cursor.description], cursor.fetchall()


def print_table(columns, rows, max_rows):
    shown = rows[:max_rows]
    cells = [[("" if v is None else str(v)) for v in row] for row in shown]
    widths = [min(60, max([len(c)] + [len(r[i]) for r in cells])) for i, c in enumerate(columns)]
    print("  ".join(c.ljust(w) for c, w in zip(columns, widths)))
    print("  ".join("-" * w for w in widths))
    for r in cells:
        print("  ".join(v[:w].ljust(w) for v, w in zip(r, widths)))
    more = len(rows) - len(shown)
    print("(%d rows%s)" % (len(rows), ", %d more not shown" % more if more > 0 else ""))


def main():
    parser = argparse.ArgumentParser(description="Run a .sql file against the ledger database.")
    parser.add_argument("sql", nargs="?", help="path to a .sql file")
    parser.add_argument("--all", action="store_true", help="run every file in queries/")
    parser.add_argument("--db", default=str(HERE / "ledger.db"))
    parser.add_argument("--max-rows", type=int, default=40)
    args = parser.parse_args()

    if not Path(args.db).exists():
        sys.exit("database not found: %s (run load.py first)" % args.db)
    files = sorted((HERE / "queries").glob("*.sql")) if args.all else [Path(args.sql)] if args.sql else []
    if not files:
        parser.error("give a .sql file or --all")

    con = sqlite3.connect("file:%s?mode=ro" % Path(args.db).as_posix(), uri=True)  # read-only
    for path in files:
        print("== %s" % path.name)
        columns, rows = run_file(con, path)
        print_table(columns, rows, args.max_rows)
        print()
    con.close()


if __name__ == "__main__":
    main()
