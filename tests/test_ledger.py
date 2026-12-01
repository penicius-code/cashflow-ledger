"""Tests. Run from the repository folder: python -m unittest discover -s tests -v

They build a fresh database from the sample log in a temporary folder, so they never touch ledger.db.
"""
import collections
import csv
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import api  # noqa: E402
import check_api  # noqa: E402
import load  # noqa: E402
import run_query  # noqa: E402

SAMPLE = ROOT / "data" / "cashflow-sample.csv"
TECHNICAL = ("heartbeat", "statement", "scene")


class LedgerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = Path(cls.tmp.name) / "test.db"
        cls.loaded, cls.rejected = load.build(SAMPLE, cls.db)
        cls.con = sqlite3.connect(cls.db)
        cls.server = api.make_server(cls.db, port=0)
        cls.url = "http://127.0.0.1:%d" % cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.con.close()
        cls.tmp.cleanup()

    def query(self, name):
        return run_query.run_file(self.con, ROOT / "queries" / name)

    # ---- loading ----

    def test_every_line_of_the_sample_is_loaded(self):
        with open(SAMPLE, encoding="utf-8", newline="") as f:
            lines = sum(1 for _ in f) - 1  # without the header
        self.assertEqual(self.loaded, lines)
        self.assertEqual(self.rejected, 0)

    def test_loading_twice_gives_the_same_database(self):
        db2 = Path(self.tmp.name) / "again.db"
        load.build(SAMPLE, db2)
        load.build(SAMPLE, db2)
        con2 = sqlite3.connect(db2)
        self.assertEqual(con2.execute("SELECT COUNT(*), SUM(delta) FROM transactions").fetchone(),
                         self.con.execute("SELECT COUNT(*), SUM(delta) FROM transactions").fetchone())
        con2.close()

    def test_bad_lines_are_rejected_with_a_reason(self):
        bad = Path(self.tmp.name) / "bad.csv"
        bad.write_text("launch,session_s,game_day,game_clock,delta,balance,source,detail\n"
                       "1,10,5,08:00,100,100,loot,body\n"
                       "1,11,5,08:01,abc,100,loot,body\n"
                       "1,12,5,08:02,50\n"
                       "1,13,5,08:03,50,150,,\n", encoding="utf-8")
        db = Path(self.tmp.name) / "bad.db"
        self.assertEqual(load.build(bad, db), (1, 3))
        con = sqlite3.connect(db)
        reasons = [row[0] for row in con.execute("SELECT reason FROM import_rejects ORDER BY line_no")]
        con.close()
        self.assertIn("delta is not a whole number", reasons[0])
        self.assertIn("expected 8 fields, found 5", reasons[1])
        self.assertEqual(reasons[2], "source is empty")

    def test_wrong_header_stops_the_load(self):
        wrong = Path(self.tmp.name) / "wrong.csv"
        wrong.write_text("a,b,c\n1,2,3\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            load.build(wrong, Path(self.tmp.name) / "wrong.db")

    # ---- SQL ----

    def test_every_query_file_runs(self):
        files = sorted((ROOT / "queries").glob("*.sql"))
        self.assertGreaterEqual(len(files), 8)
        for path in files:
            columns, _ = run_query.run_file(self.con, path)
            self.assertTrue(columns, path.name)

    def test_totals_per_source_match_a_plain_python_count(self):
        """Second calculation without SQL: read the CSV and add up in Python. Both must agree."""
        money_in, money_out = collections.Counter(), collections.Counter()
        with open(SAMPLE, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                if row["source"] in TECHNICAL or int(row["game_day"]) == 0:
                    continue
                delta = int(row["delta"])
                if delta > 0:
                    money_in[row["source"]] += delta
                else:
                    money_out[row["source"]] -= delta
        columns, rows = self.query("02_totals_per_source.sql")
        for row in rows:
            line = dict(zip(columns, row))
            self.assertEqual(line["money_in"], money_in[line["source"]], line["source"])
            self.assertEqual(line["money_out"], money_out[line["source"]], line["source"])
        self.assertEqual({row[0] for row in rows}, set(money_in) | set(money_out))

    def test_daily_nets_add_up_to_the_total(self):
        columns, rows = self.query("03_per_game_day.sql")
        net = columns.index("net")
        self.assertEqual(sum(row[net] for row in rows), self.con.execute("SELECT SUM(delta) FROM money").fetchone()[0])

    def test_a_clean_chain_has_no_breaks_and_a_gap_is_found(self):
        small = Path(self.tmp.name) / "small.csv"
        small.write_text("launch,session_s,game_day,game_clock,delta,balance,source,detail\n"
                         "7,10,5,08:00,100,100,loot,body\n"
                         "7,20,5,08:10,-30,70,vendor,\n"
                         "7,30,5,08:20,0,70,heartbeat,\n"
                         "7,40,5,08:30,50,125,loot,body\n", encoding="utf-8")  # 70 + 50 is 120, booked 125
        db = Path(self.tmp.name) / "small.db"
        load.build(small, db)
        con = sqlite3.connect(db)
        columns, rows = run_query.run_file(con, ROOT / "queries" / "04_balance_breaks.sql")
        con.close()
        self.assertEqual(len(rows), 1)
        line = dict(zip(columns, rows[0]))
        self.assertEqual((line["id"], line["difference"], line["likely_cause"]), (5, 5, "unexplained"))

    def test_breaks_in_the_sample_are_sorted_by_cause(self):
        columns, rows = self.query("05_breaks_by_cause.sql")
        self.assertEqual({row[0]: row[1] for row in rows},
                         {"new launch": 28, "game time went back": 4, "unexplained": 3})

    # ---- REST API ----

    def test_api_agrees_with_the_database(self):
        results = check_api.run_checks(self.url, self.db)
        failed = [(name, detail) for passed, name, detail in results if not passed]
        self.assertEqual(failed, [])
        self.assertGreaterEqual(len(results), 14)

    def test_api_error_answers(self):
        self.assertEqual(check_api.call(self.url, "/transactions?day=-1")[0], 400)
        self.assertEqual(check_api.call(self.url, "/transactions?limit=501")[0], 400)
        self.assertEqual(check_api.call(self.url, "/balance-breaks?cause=nonsense")[0], 400)
        status, body = check_api.call(self.url, "/transactions/2", method="DELETE")
        self.assertEqual((status, body["error"]), (405, "this API is read-only: use GET"))

    def test_api_breaks_match_the_query_file(self):
        status, body = check_api.call(self.url, "/balance-breaks")
        _, rows = self.query("04_balance_breaks.sql")
        self.assertEqual((status, body["total"]), (200, len(rows)))


if __name__ == "__main__":
    unittest.main()
