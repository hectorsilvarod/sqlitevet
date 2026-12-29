"""Tests for sqlitevet.audit."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from _fixtures import STRICT_SUPPORTED, build_clean_db, build_flawed_db, build_non_unique_fk_db
from sqlitevet.audit import (
    audit_database,
    format_audit_json,
    format_audit_text,
    has_failure,
)


def _codes(report: dict) -> set[str]:
    return {f["code"] for f in report["findings"]}


class TestAudit(unittest.TestCase):
    @unittest.skipUnless(STRICT_SUPPORTED, "STRICT tables require SQLite 3.37+")
    def test_clean_database_scores_100(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = build_clean_db(Path(tmp) / "clean.db")
            report = audit_database(db)
            self.assertEqual(report["findings"], [])
            self.assertEqual(report["health_score"], 100)
            self.assertEqual(report["counts"], {"high": 0, "medium": 0, "low": 0})
            self.assertIn("No issues found.", format_audit_text(report))
            self.assertFalse(has_failure(report, "low"))

    def test_flawed_database_triggers_sv002_through_sv011(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = build_flawed_db(Path(tmp) / "flawed.db")
            report = audit_database(db)
            codes = _codes(report)
            expected = {
                "SV002",
                "SV003",
                "SV004",
                "SV005",
                "SV006",
                "SV007",
                "SV008",
                "SV009",
                "SV010",
                "SV011",
            }
            self.assertTrue(expected.issubset(codes), f"Missing codes: {expected - codes}")

            # Verify fix hints exist on actionable rules.
            by_code: dict[str, list[dict]] = {}
            for f in report["findings"]:
                by_code.setdefault(f["code"], []).append(f)
            for code in ("SV002", "SV003", "SV004", "SV005", "SV007", "SV008", "SV010"):
                self.assertTrue(
                    all(item.get("fix") for item in by_code[code]),
                    f"Expected fix hint for {code}",
                )

            # Check health score formula and floor at 0.
            c = report["counts"]
            expected_score = max(0, 100 - (c["high"] * 20 + c["medium"] * 8 + c["low"] * 2))
            self.assertEqual(report["health_score"], expected_score)

            # Exact duplicate index should only be reported once.
            dup_reports = [
                f for f in by_code["SV004"] if "idx_parents_label" in f["target"]
            ]
            self.assertEqual(len(dup_reports), 1)

            # Text and JSON formatting.
            text = format_audit_text(report)
            self.assertIn("[HIGH  ]", text)
            self.assertIn("fix:", text)
            parsed = json.loads(format_audit_json(report))
            self.assertEqual(parsed["health_score"], report["health_score"])

    def test_sv001_integrity_check_failure_and_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = build_clean_db(Path(tmp) / "ok.db")

            fake_conn = mock.MagicMock()
            fake_cursor = mock.MagicMock()
            fake_cursor.fetchall.return_value = [("*** in database main ***\nPage 2: bad",)]
            fk_cursor = mock.MagicMock()
            fk_cursor.fetchall.return_value = []
            fake_conn.execute.side_effect = [fake_cursor, fk_cursor]

            with mock.patch("sqlitevet.audit.connect_readonly", return_value=fake_conn):
                report = audit_database(db, quick=True)
            sv001 = [f for f in report["findings"] if f["code"] == "SV001"]
            self.assertEqual(len(sv001), 1)
            self.assertEqual(sv001[0]["severity"], "high")
            self.assertIn("quick_check", sv001[0]["message"])
            self.assertTrue(sv001[0]["fix"])

            fake_conn2 = mock.MagicMock()
            fk_cursor2 = mock.MagicMock()
            fk_cursor2.fetchall.return_value = []
            fake_conn2.execute.side_effect = [
                sqlite3.DatabaseError("database disk image is malformed"),
                fk_cursor2,
            ]
            with mock.patch("sqlitevet.audit.connect_readonly", return_value=fake_conn2):
                report2 = audit_database(db)
            sv001_err = [f for f in report2["findings"] if f["code"] == "SV001"]
            self.assertEqual(len(sv001_err), 1)
            self.assertIn("malformed", sv001_err[0]["message"])

    def test_ignore_and_has_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = build_flawed_db(Path(tmp) / "flawed.db")
            report = audit_database(db, ignore={"sv002", "SV006", "SV007"})
            codes = _codes(report)
            self.assertNotIn("SV002", codes)
            self.assertNotIn("SV006", codes)
            self.assertNotIn("SV007", codes)
            # Only SV002 was high severity, so high should now pass while medium fails.
            self.assertFalse(has_failure(report, None))
            self.assertFalse(has_failure(report, "high"))
            self.assertTrue(has_failure(report, "medium"))
            self.assertTrue(has_failure(report, "low"))

    def test_unique_prefix_index_not_flagged_behind_non_unique_wider_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "uniq_prefix.db"
            conn = sqlite3.connect(str(db))
            try:
                conn.executescript(
                    """
                    CREATE TABLE users (
                        id INTEGER PRIMARY KEY,
                        email TEXT NOT NULL UNIQUE,
                        status TEXT NOT NULL
                    );
                    -- Wider non-unique index starts with email, but inline UNIQUE(email)
                    -- is still required to enforce uniqueness and must NOT trigger SV004.
                    CREATE INDEX idx_users_email_status ON users(email, status);

                    -- Partial and expression indexes should also be excluded from SV004.
                    CREATE INDEX idx_users_status_partial ON users(status) WHERE status != 'deleted';
                    CREATE INDEX idx_users_status_full ON users(status);
                    CREATE INDEX idx_users_email_lower ON users(lower(email));

                    INSERT INTO users (email, status) VALUES ('a@example.com', 'active');
                    """
                )
                conn.commit()
            finally:
                conn.close()

            report = audit_database(db)
            sv004 = [f for f in report["findings"] if f["code"] == "SV004"]
            self.assertEqual(sv004, [], f"Unexpected SV004 findings: {sv004}")

    def test_partial_index_does_not_satisfy_fk_index_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "partial_fk.db"
            conn = sqlite3.connect(str(db))
            try:
                conn.executescript(
                    """
                    CREATE TABLE p (id INTEGER PRIMARY KEY);
                    CREATE TABLE c (
                        id INTEGER PRIMARY KEY,
                        p_id INTEGER REFERENCES p(id)
                    );
                    CREATE INDEX idx_c_p_partial ON c(p_id) WHERE p_id IS NOT NULL;
                    INSERT INTO p VALUES (1);
                    INSERT INTO c VALUES (1, 1);
                    """
                )
                conn.commit()
            finally:
                conn.close()

            report = audit_database(db)
            self.assertIn("SV003", _codes(report))

    def test_sv012_non_unique_fk_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = build_non_unique_fk_db(Path(tmp) / "non_uniq_fk.db")
            report = audit_database(db)
            sv012 = [f for f in report["findings"] if f["code"] == "SV012"]
            self.assertEqual(len(sv012), 1)
            self.assertEqual(sv012[0]["severity"], "medium")
            self.assertTrue(sv012[0]["fix"])

    def test_sv002_and_sv012_coexist_without_masking(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "coexist.db"
            conn = sqlite3.connect(str(db))
            try:
                conn.execute("PRAGMA foreign_keys = OFF;")
                conn.executescript(
                    """
                    CREATE TABLE parents (
                        id INTEGER PRIMARY KEY,
                        code TEXT NOT NULL
                    );
                    -- Valid FK table with orphan row (must still emit SV002)
                    CREATE TABLE valid_child (
                        id INTEGER PRIMARY KEY,
                        parent_id INTEGER NOT NULL REFERENCES parents(id)
                    );
                    -- Mismatched FK target table (emits SV012; must NOT silence SV002)
                    CREATE TABLE bad_child (
                        id INTEGER PRIMARY KEY,
                        parent_code TEXT REFERENCES parents(code)
                    );
                    INSERT INTO parents (id, code) VALUES (1, 'A');
                    INSERT INTO valid_child (id, parent_id) VALUES (1, 999);
                    INSERT INTO bad_child (id, parent_code) VALUES (1, 'MISSING');
                    """
                )
                conn.commit()
            finally:
                conn.close()

            report = audit_database(db)
            codes = _codes(report)
            self.assertIn("SV002", codes)
            self.assertIn("SV012", codes)
            sv002_targets = [f["target"] for f in report["findings"] if f["code"] == "SV002"]
            self.assertIn("valid_child", sv002_targets)

    def test_sv004_respects_unique_prefix_sort_order_and_collation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "sv004_edge.db"
            conn = sqlite3.connect(str(db))
            try:
                conn.executescript(
                    """
                    -- Narrower UNIQUE(a) behind wider UNIQUE(a, b) is NOT redundant.
                    CREATE TABLE t_uniq (
                        id INTEGER PRIMARY KEY,
                        a TEXT NOT NULL UNIQUE,
                        b TEXT NOT NULL,
                        UNIQUE(a, b)
                    );
                    -- Narrower UNIQUE(a) behind composite PRIMARY KEY(a, b) is NOT redundant.
                    CREATE TABLE t_pk (
                        a TEXT NOT NULL UNIQUE,
                        b TEXT NOT NULL,
                        PRIMARY KEY(a, b)
                    );
                    -- Different sort order (ASC vs DESC) and collation (NOCASE vs BINARY) are NOT duplicates.
                    CREATE TABLE t_spec (
                        id INTEGER PRIMARY KEY,
                        a INTEGER NOT NULL,
                        b TEXT NOT NULL
                    );
                    CREATE INDEX idx_a_asc ON t_spec(a ASC);
                    CREATE INDEX idx_a_desc ON t_spec(a DESC);
                    CREATE INDEX idx_b_nocase ON t_spec(b COLLATE NOCASE);
                    CREATE INDEX idx_b_binary ON t_spec(b COLLATE BINARY);

                    INSERT INTO t_uniq VALUES (1, 'x', 'y');
                    INSERT INTO t_pk VALUES ('x', 'y');
                    INSERT INTO t_spec VALUES (1, 10, 'Hello');
                    """
                )
                conn.commit()
            finally:
                conn.close()

            report = audit_database(db)
            sv004 = [f for f in report["findings"] if f["code"] == "SV004"]
            self.assertEqual(sv004, [], f"Unexpected SV004 false positives: {sv004}")

    def test_money_column_integer_not_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "money.db"
            conn = sqlite3.connect(str(db))
            try:
                conn.executescript(
                    """
                    CREATE TABLE ledger (
                        id INTEGER PRIMARY KEY,
                        price_cents INTEGER NOT NULL,
                        amount REAL NOT NULL
                    );
                    INSERT INTO ledger VALUES (1, 100, 1.0);
                    """
                )
                conn.commit()
            finally:
                conn.close()

            sv010 = [f for f in audit_database(db)["findings"] if f["code"] == "SV010"]
            self.assertEqual([f["target"] for f in sv010], ["ledger.amount"])

    def test_health_score_floors_at_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "many_issues.db"
            conn = sqlite3.connect(str(db))
            try:
                for i in range(15):
                    conn.execute(f"CREATE TABLE t{i} (a, b);")
                conn.commit()
            finally:
                conn.close()

            report = audit_database(db)
            self.assertEqual(report["health_score"], 0)



    def test_sv004_never_drops_unique_index_in_favor_of_non_unique(self) -> None:
        for unique_name, plain_name in (("a_unique", "b_plain"), ("z_unique", "b_plain")):
            with self.subTest(unique_name=unique_name), tempfile.TemporaryDirectory() as tmp:
                db = Path(tmp) / "indexes.db"
                conn = sqlite3.connect(db)
                conn.executescript(
                    f"CREATE TABLE t (id INTEGER PRIMARY KEY, x TEXT);"
                    f"CREATE UNIQUE INDEX {unique_name} ON t(x);"
                    f"CREATE INDEX {plain_name} ON t(x);"
                )
                conn.close()
                findings = [f for f in audit_database(db)["findings"] if f["code"] == "SV004"]
                self.assertEqual([f["fix"] for f in findings], [f'DROP INDEX "{plain_name}";'])

if __name__ == "__main__":
    unittest.main()
