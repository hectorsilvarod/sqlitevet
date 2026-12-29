"""Tests for sqlitevet.cli."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from _fixtures import STRICT_SUPPORTED, build_clean_db, build_flawed_db, build_v1_db, build_v2_db
from sqlitevet.cli import main


def _run_cli(args: list[str]) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = main(args)
    return code, stdout.getvalue(), stderr.getvalue()


class TestCli(unittest.TestCase):
    def test_audit_text_json_ignore_fail_on(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = str(build_flawed_db(Path(tmp) / "flawed.db"))

            code, out, err = _run_cli(["audit", db])
            self.assertEqual(code, 0)
            self.assertEqual(err, "")
            self.assertIn("Health score:", out)

            code, out, _ = _run_cli(["audit", db, "--json"])
            self.assertEqual(code, 0)
            report = json.loads(out)
            self.assertIn("findings", report)

            code, _, _ = _run_cli(["audit", db, "--fail-on", "high"])
            self.assertEqual(code, 1)

            code, out, _ = _run_cli(
                ["audit", db, "--ignore", "SV002", "--fail-on", "high", "--json"]
            )
            self.assertEqual(code, 0)
            self.assertNotIn("SV002", {f["code"] for f in json.loads(out)["findings"]})

            code, _, _ = _run_cli(
                ["audit", db, "--ignore", "SV002", "--fail-on", "medium"]
            )
            self.assertEqual(code, 1)

    @unittest.skipUnless(STRICT_SUPPORTED, "STRICT tables require SQLite 3.37+")
    def test_audit_clean_db_passes_fail_on_low(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = str(build_clean_db(Path(tmp) / "clean.db"))
            code, out, _ = _run_cli(["audit", db, "--fail-on", "low"])
            self.assertEqual(code, 0)
            self.assertIn("No issues found.", out)

    def test_diff_and_fail_on_breaking(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            v1 = str(build_v1_db(Path(tmp) / "v1.db"))
            v2 = str(build_v2_db(Path(tmp) / "v2.db"))

            code, out, _ = _run_cli(["diff", v1, v2])
            self.assertEqual(code, 0)
            self.assertIn("Risk summary:", out)

            code, out, _ = _run_cli(["diff", v1, v2, "--fail-on-breaking", "--json"])
            self.assertEqual(code, 1)
            self.assertGreater(json.loads(out)["breaking_count"], 0)

            code, out, _ = _run_cli(["diff", v1, v1, "--fail-on-breaking"])
            self.assertEqual(code, 0)
            self.assertIn("No schema differences found.", out)

    @unittest.skipUnless(sqlite3.sqlite_version_info >= (3, 31, 0), "Generated columns require SQLite 3.31+")
    def test_diff_detects_changes_to_column_writability(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            def database(name: str, total: str) -> str:
                path = str(Path(tmp) / (name + ".db"))
                with contextlib.closing(sqlite3.connect(path)) as conn:
                    conn.execute(f"CREATE TABLE lines(qty INT, price INT, total INT {total})")
                return path

            writable = database("writable", "NOT NULL")
            virtual = database("virtual", "AS (qty * price) VIRTUAL NOT NULL")
            stored = database("stored", "AS (qty * price) STORED NOT NULL")
            for generated in (virtual, stored):
                with self.subTest(generated=generated):
                    with contextlib.closing(sqlite3.connect(generated)) as conn:
                        with self.assertRaises(sqlite3.OperationalError):
                            conn.execute("INSERT INTO lines(qty, price, total) VALUES (3, 10, 30)")
                    for old, new in ((writable, generated), (generated, writable)):
                        code, out, _ = _run_cli(["diff", old, new, "--fail-on-breaking", "--json"])
                        self.assertEqual(code, 1)
                        result = json.loads(out)
                        self.assertEqual(result["breaking_count"], 1)
                        self.assertEqual(result["risks"][0]["target"], "lines.total")
                        self.assertIn("generated", result["risks"][0]["message"])

            code, out, _ = _run_cli(["diff", virtual, stored, "--fail-on-breaking"])
            self.assertEqual(code, 0)
            self.assertIn("VIRTUAL", out)
            self.assertIn("STORED", out)

            optional = database("optional", "DEFAULT 0")
            code, out, _ = _run_cli(["diff", stored, optional, "--fail-on-breaking", "--json"])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["warning_count"], 1)

    def test_profile_and_table_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = str(build_clean_db(Path(tmp) / "prof.db"))

            code, out, _ = _run_cli(["profile", db, "--table", "orgs", "--top", "2"])
            self.assertEqual(code, 0)
            self.assertIn("Table: orgs", out)
            self.assertNotIn("Table: members", out)

            code, out, _ = _run_cli(["profile", db, "--table", "orgs", "--json"])
            self.assertEqual(code, 0)
            data = json.loads(out)
            self.assertEqual(len(data["tables"]), 1)

            code, _, err = _run_cli(["profile", db, "--table", "nope"])
            self.assertEqual(code, 1)
            self.assertIn("error:", err)

    def test_doc_with_and_without_diff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            v1 = str(build_v1_db(tmp_path / "v1.db"))
            v2 = str(build_v2_db(tmp_path / "v2.db"))
            out_plain = tmp_path / "plain.html"
            out_diff = tmp_path / "with_diff.html"

            code, out, _ = _run_cli(["doc", v2, "-o", str(out_plain), "--title", "Plain"])
            self.assertEqual(code, 0)
            self.assertIn("Wrote", out)
            self.assertTrue(out_plain.exists())
            self.assertIn('"diff":null', out_plain.read_text(encoding="utf-8"))

            code, _, _ = _run_cli(["doc", v2, "--diff", v1, "-o", str(out_diff), "--quick"])
            self.assertEqual(code, 0)
            diff_html = out_diff.read_text(encoding="utf-8")
            self.assertIn('"added_tables":["invoices"]', diff_html)

            # Default output filename (<stem>.schema.html) written to cwd.
            old_cwd = os.getcwd()
            try:
                os.chdir(tmp_path)
                code, _, _ = _run_cli(["doc", v2])
                self.assertEqual(code, 0)
                self.assertTrue((tmp_path / "v2.schema.html").exists())
            finally:
                os.chdir(old_cwd)

    def test_missing_database_exits_nonzero_for_all_commands(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = str(Path(tmp) / "missing.db")
            valid = str(build_clean_db(Path(tmp) / "valid.db"))
            for args in (
                ["audit", missing],
                ["diff", missing, valid],
                ["diff", valid, missing],
                ["profile", missing],
                ["doc", missing],
            ):
                code, _, err = _run_cli(args)
                self.assertNotEqual(code, 0, f"Expected non-zero exit for {args}")
                self.assertIn("error:", err)

    def test_corrupt_non_sqlite_file_exits_1_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "not_a_db.sqlite"
            bad.write_bytes(b"definitely not a valid sqlite database file")
            for args in (
                ["audit", str(bad)],
                ["diff", str(bad), str(bad)],
                ["profile", str(bad)],
                ["doc", str(bad)],
            ):
                code, _, err = _run_cli(args)
                self.assertEqual(code, 1, f"Expected exit code 1 for {args}")
                self.assertIn("error:", err)
                self.assertNotIn("Traceback", err)



    def test_doc_refuses_to_overwrite_input_databases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            v1 = build_v1_db(tmp_path / "v1.db")
            v2 = build_v2_db(tmp_path / "v2.db")
            hardlink = tmp_path / "hardlink.html"
            os.link(v2, hardlink)
            before = (v1.read_bytes(), v2.read_bytes())
            for out in (v2, v1, hardlink):
                with self.subTest(output=out.name):
                    code, _, err = _run_cli(["doc", str(v2), "--diff", str(v1), "-o", str(out)])
                    self.assertEqual(code, 1)
                    self.assertIn("Refusing to overwrite", err)
                    self.assertEqual((v1.read_bytes(), v2.read_bytes()), before)
            wal = tmp_path / "v2.db-wal"
            wal_before = wal.read_bytes() if wal.exists() else None
            code, _, err = _run_cli(["doc", str(v2), "-o", str(wal)])
            self.assertEqual(code, 1)
            self.assertIn("Refusing to overwrite", err)
            self.assertEqual(wal.read_bytes() if wal.exists() else None, wal_before)

if __name__ == "__main__":
    unittest.main()
