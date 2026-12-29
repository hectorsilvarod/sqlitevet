"""Tests for sqlitevet.profile."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from sqlitevet.profile import format_profile_json, format_profile_text, profile_database


class TestProfile(unittest.TestCase):
    def test_profile_stats_top_values_blob_and_truncation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "prof.db"
            conn = sqlite3.connect(str(db))
            try:
                conn.executescript(
                    """
                    CREATE TABLE logs (
                        id INTEGER PRIMARY KEY,
                        level TEXT,
                        raw BLOB,
                        empty_col TEXT
                    );
                    """
                )
                rows = [
                    (1, "info", b"\x01\x02\x03", None),
                    (2, "info", b"\x01\x02\x03", None),
                    (3, "warn", b"\x04\x05", None),
                    (4, None, None, None),
                    (5, "zline1\nline2 " + ("x" * 60), b"", None),
                ]
                conn.executemany("INSERT INTO logs VALUES (?, ?, ?, ?);", rows)
                conn.commit()
            finally:
                conn.close()

            prof = profile_database(db, table="logs", top_n=2)
            self.assertEqual(len(prof["tables"]), 1)
            tbl = prof["tables"][0]
            self.assertEqual(tbl["table"], "logs")
            self.assertEqual(tbl["row_count"], 5)

            cols = {c["name"]: c for c in tbl["columns"]}

            id_col = cols["id"]
            self.assertEqual(id_col["nulls"], 0)
            self.assertEqual(id_col["null_pct"], 0.0)
            self.assertEqual(id_col["distinct"], 5)
            self.assertEqual(id_col["min"], "1")
            self.assertEqual(id_col["max"], "5")
            self.assertEqual(len(id_col["top_values"]), 2)

            level_col = cols["level"]
            self.assertEqual(level_col["nulls"], 1)
            self.assertEqual(level_col["null_pct"], 20.0)
            self.assertEqual(level_col["distinct"], 3)
            self.assertEqual(level_col["top_values"][0], {"value": "info", "count": 2})
            self.assertEqual(len(level_col["top_values"]), 2)
            self.assertEqual(level_col["min"], "info")
            self.assertIn("\\n", level_col["max"])
            self.assertTrue(level_col["max"].endswith("…"))

            raw_col = cols["raw"]
            self.assertEqual(raw_col["nulls"], 1)
            self.assertEqual(raw_col["top_values"][0]["value"], "<BLOB 3B>")
            self.assertEqual(raw_col["top_values"][0]["count"], 2)

            empty_col = cols["empty_col"]
            self.assertEqual(empty_col["nulls"], 5)
            self.assertEqual(empty_col["null_pct"], 100.0)
            self.assertEqual(empty_col["distinct"], 0)
            self.assertIsNone(empty_col["min"])
            self.assertIsNone(empty_col["max"])
            self.assertEqual(empty_col["top_values"], [])

            text = format_profile_text(prof)
            self.assertIn("Table: logs (5 rows)", text)
            self.assertIn("info (2)", text)
            parsed = json.loads(format_profile_json(prof))
            self.assertEqual(parsed["tables"][0]["row_count"], 5)

    def test_empty_table_edge_case(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "empty.db"
            conn = sqlite3.connect(str(db))
            try:
                conn.execute("CREATE TABLE empty_t (id INTEGER PRIMARY KEY, name);")
                conn.commit()
            finally:
                conn.close()

            prof = profile_database(db)
            tbl = prof["tables"][0]
            self.assertEqual(tbl["row_count"], 0)
            for col in tbl["columns"]:
                self.assertEqual(col["nulls"], 0)
                self.assertEqual(col["null_pct"], 0.0)
                self.assertEqual(col["distinct"], 0)
                self.assertIsNone(col["min"])
                self.assertIsNone(col["max"])
                self.assertEqual(col["top_values"], [])
            # Untyped column displays as ANY.
            self.assertEqual(tbl["columns"][1]["type"], "ANY")

    def test_missing_table_raises_value_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "one.db"
            conn = sqlite3.connect(str(db))
            try:
                conn.execute("CREATE TABLE real_table (id INTEGER PRIMARY KEY);")
                conn.commit()
            finally:
                conn.close()

            with self.assertRaises(ValueError):
                profile_database(db, table="missing_table")


if __name__ == "__main__":
    unittest.main()
