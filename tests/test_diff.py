"""Tests for sqlitevet.diff."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from _fixtures import STRICT_SUPPORTED, build_clean_db, build_v1_db, build_v2_db
from sqlitevet.diff import diff_schemas, format_diff_json, format_diff_text
from sqlitevet.inspect import inspect_database


class TestDiff(unittest.TestCase):
    def test_identical_schemas_are_noop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = build_clean_db(Path(tmp) / "same.db")
            schema_a = inspect_database(db, include_row_counts=False)
            schema_b = inspect_database(db, include_row_counts=False)
            result = diff_schemas(schema_a, schema_b)
            self.assertFalse(result["has_changes"])
            self.assertEqual(result["breaking_count"], 0)
            self.assertEqual(result["warning_count"], 0)
            self.assertIn("No schema differences found.", format_diff_text(result))

    def test_v1_to_v2_migration_risks_and_objects(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            v1 = inspect_database(build_v1_db(Path(tmp) / "v1.db"), include_row_counts=False)
            v2 = inspect_database(build_v2_db(Path(tmp) / "v2.db"), include_row_counts=False)
            result = diff_schemas(v1, v2)

            self.assertTrue(result["has_changes"])
            self.assertEqual(result["added_tables"], ["invoices"])
            self.assertEqual(result["dropped_tables"], ["obsolete"])

            mod_map = {m["table"]: m for m in result["modified_tables"]}
            self.assertEqual(set(mod_map), {"items", "users"})

            users = mod_map["users"]
            added_by_name = {c["name"]: c for c in users["added_columns"]}
            self.assertEqual(added_by_name["must_have"]["risk"], "breaking")
            self.assertEqual(added_by_name["bio"]["risk"], "safe")
            self.assertEqual([c["name"] for c in users["dropped_columns"]], ["legacy_code"])

            role_mod = {m["column"]: m for m in users["modified_columns"]}["role"]
            self.assertEqual(role_mod["risk"], "breaking")
            self.assertTrue(any("notnull" in ch for ch in role_mod["changes"]))
            self.assertTrue(any("default" in ch for ch in role_mod["changes"]))

            items = mod_map["items"]
            price_mod = {m["column"]: m for m in items["modified_columns"]}["price"]
            self.assertEqual(price_mod["risk"], "warning")
            self.assertTrue(any("type" in ch for ch in price_mod["changes"]))

            self.assertEqual(items["added_indexes"], ["idx_items_user_price"])
            self.assertEqual(items["dropped_indexes"], ["idx_items_user"])
            self.assertEqual([i["name"] for i in items["modified_indexes"]], ["idx_items_sku"])

            self.assertEqual(len(items["added_foreign_keys"]), 1)
            self.assertEqual(items["added_foreign_keys"][0]["on_delete"], "CASCADE")
            self.assertEqual(len(items["dropped_foreign_keys"]), 1)
            self.assertEqual(items["dropped_foreign_keys"][0]["on_delete"], "NO ACTION")

            # Dropped UNIQUE guarantee on idx_items_sku produces warning risk.
            self.assertTrue(
                any(
                    r["level"] == "warning" and r["target"] == "items.idx_items_sku"
                    for r in result["risks"]
                )
            )

            self.assertEqual(
                result["views"],
                {"added": ["v_invoices"], "dropped": ["v_obsolete"], "modified": ["v_user_emails"]},
            )
            self.assertEqual(
                result["triggers"],
                {"added": ["trg_new"], "dropped": ["trg_old"], "modified": ["trg_mod"]},
            )

            self.assertGreater(result["breaking_count"], 0)
            self.assertGreater(result["warning_count"], 0)

            text = format_diff_text(result)
            self.assertIn("[BREAKING]", text)
            self.assertIn("Views:", text)
            self.assertIn("Triggers:", text)
            parsed = json.loads(format_diff_json(result))
            self.assertEqual(parsed["breaking_count"], result["breaking_count"])

    def test_pk_change_and_dropped_unique_index_and_default_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_p = Path(tmp) / "old.db"
            new_p = Path(tmp) / "new.db"

            c1 = sqlite3.connect(str(old_p))
            c1.executescript(
                """
                CREATE TABLE t (
                    id INTEGER PRIMARY KEY,
                    code TEXT DEFAULT 'a',
                    tag TEXT NOT NULL
                );
                CREATE UNIQUE INDEX idx_t_code ON t(code);
                """
            )
            c1.commit()
            c1.close()

            c2 = sqlite3.connect(str(new_p))
            c2.executescript(
                """
                CREATE TABLE t (
                    id INTEGER,
                    code TEXT PRIMARY KEY DEFAULT 'b',
                    tag TEXT
                );
                """
            )
            c2.commit()
            c2.close()

            res = diff_schemas(
                inspect_database(old_p, include_row_counts=False),
                inspect_database(new_p, include_row_counts=False),
            )
            mod = res["modified_tables"][0]
            col_mods = {m["column"]: m for m in mod["modified_columns"]}
            self.assertEqual(col_mods["id"]["risk"], "breaking")
            self.assertEqual(col_mods["code"]["risk"], "breaking")
            self.assertEqual(col_mods["tag"]["risk"], "safe")
            self.assertTrue(
                any(
                    r["level"] == "warning" and r["target"] == "t.idx_t_code"
                    for r in res["risks"]
                )
            )

    @unittest.skipUnless(STRICT_SUPPORTED, "STRICT tables require SQLite 3.37+")
    def test_strict_toggle_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_db = build_clean_db(Path(tmp) / "non_strict.db", strict=False)
            new_db = build_clean_db(Path(tmp) / "strict.db", strict=True)
            res = diff_schemas(
                inspect_database(old_db, include_row_counts=False),
                inspect_database(new_db, include_row_counts=False),
            )
            self.assertTrue(res["has_changes"])
            for mod in res["modified_tables"]:
                self.assertEqual(mod["strict_changed"], {"before": False, "after": True})
            self.assertIn("STRICT: False → True", format_diff_text(res))

    def test_inline_unique_drop_without_rowid_toggle_and_dropped_fk_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_p = Path(tmp) / "old.db"
            new_p = Path(tmp) / "new.db"

            c1 = sqlite3.connect(str(old_p))
            c1.executescript(
                """
                CREATE TABLE parents (id INTEGER PRIMARY KEY);
                CREATE TABLE items (
                    id INTEGER PRIMARY KEY,
                    email TEXT NOT NULL UNIQUE,
                    parent_id INTEGER REFERENCES parents(id)
                ) WITHOUT ROWID;
                """
            )
            c1.commit()
            c1.close()

            c2 = sqlite3.connect(str(new_p))
            c2.executescript(
                """
                CREATE TABLE parents (id INTEGER PRIMARY KEY);
                CREATE TABLE items (
                    id INTEGER PRIMARY KEY,
                    email TEXT NOT NULL,
                    parent_id INTEGER
                );
                """
            )
            c2.commit()
            c2.close()

            res = diff_schemas(
                inspect_database(old_p, include_row_counts=False),
                inspect_database(new_p, include_row_counts=False),
            )
            self.assertTrue(res["has_changes"])
            mod = res["modified_tables"][0]
            self.assertEqual(mod["table"], "items")
            self.assertIn("UNIQUE(email)", mod["dropped_indexes"])
            self.assertEqual(mod["without_rowid_changed"], {"before": True, "after": False})
            self.assertEqual(len(mod["dropped_foreign_keys"]), 1)

            targets = {(r["level"], r["target"]) for r in res["risks"]}
            self.assertIn(("warning", "items.UNIQUE(email)"), targets)
            self.assertIn(("warning", "items(parent_id)"), targets)
            self.assertGreaterEqual(res["warning_count"], 2)


if __name__ == "__main__":
    unittest.main()
