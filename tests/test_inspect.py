"""Tests for sqlitevet.inspect."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from _fixtures import STRICT_SUPPORTED, build_clean_db
from sqlitevet.inspect import connect_readonly, inspect_database, quote_ident


class TestInspect(unittest.TestCase):
    def test_quote_ident_escapes_double_quotes(self) -> None:
        self.assertEqual(quote_ident('simple'), '"simple"')
        self.assertEqual(quote_ident('has "quote"'), '"has ""quote"""')
        self.assertEqual(quote_ident('table with spaces'), '"table with spaces"')

    def test_missing_file_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does_not_exist.db"
            with self.assertRaises(FileNotFoundError):
                connect_readonly(missing)
            with self.assertRaises(FileNotFoundError):
                inspect_database(missing)

    def test_readonly_blocks_writes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = build_clean_db(Path(tmp) / "ro.db")
            conn = connect_readonly(db)
            try:
                with self.assertRaises(sqlite3.OperationalError):
                    conn.execute("CREATE TABLE nope (id INTEGER PRIMARY KEY);")
            finally:
                conn.close()

    def test_uri_special_chars_in_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Spaces, #, ?, and % must all be encoded properly in the file: URI.
            special_dir = Path(tmp) / "dir with spaces #1 ?q=1 100%"
            db = build_clean_db(special_dir / "my #db 50%.sqlite")
            schema = inspect_database(db)
            self.assertEqual({t.name for t in schema.tables}, {"orgs", "members"})
            self.assertEqual(schema.table_map["orgs"].row_count, 2)

    def test_columns_pks_composite_fks_indexes_views_triggers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "complex.db"
            conn = sqlite3.connect(str(db))
            try:
                conn.executescript(
                    """
                    CREATE TABLE tenants (
                        tenant_id INTEGER NOT NULL,
                        region TEXT NOT NULL,
                        name TEXT NOT NULL DEFAULT 'default',
                        PRIMARY KEY (tenant_id, region)
                    ) WITHOUT ROWID;

                    CREATE TABLE events (
                        id INTEGER PRIMARY KEY,
                        tenant_id INTEGER NOT NULL,
                        region TEXT NOT NULL,
                        kind TEXT NOT NULL,
                        note TEXT,
                        FOREIGN KEY (tenant_id, region)
                            REFERENCES tenants(tenant_id, region)
                            ON UPDATE CASCADE
                            ON DELETE RESTRICT
                    );

                    CREATE UNIQUE INDEX idx_events_unique_kind
                        ON events(tenant_id, kind);
                    CREATE INDEX idx_events_partial_open
                        ON events(kind) WHERE note IS NOT NULL;
                    CREATE INDEX idx_events_expr_lower
                        ON events(lower(kind));

                    CREATE VIEW v_events AS
                        SELECT id, kind FROM events;

                    CREATE TRIGGER trg_events_ai AFTER INSERT ON events
                    BEGIN
                        SELECT 1;
                    END;

                    INSERT INTO tenants VALUES (1, 'us', 'North');
                    INSERT INTO events (tenant_id, region, kind, note) VALUES (1, 'us', 'signup', 'ok');
                    """
                )
                conn.commit()
            finally:
                conn.close()

            schema = inspect_database(db)
            self.assertIn("v_events", schema.views)
            self.assertIn("trg_events_ai", schema.triggers)
            self.assertEqual(schema.triggers["trg_events_ai"]["table"], "events")

            tenants = schema.table_map["tenants"]
            self.assertTrue(tenants.without_rowid)
            self.assertFalse(tenants.is_strict)
            self.assertFalse(tenants.is_virtual)
            pks = [(c.name, c.pk) for c in tenants.columns]
            self.assertEqual(pks, [("tenant_id", 1), ("region", 2), ("name", 0)])
            self.assertEqual(tenants.columns[2].default, "'default'")

            events = schema.table_map["events"]
            self.assertEqual(len(events.foreign_keys), 1)
            fk = events.foreign_keys[0]
            self.assertEqual(fk.table, "tenants")
            self.assertEqual(fk.from_columns, ["tenant_id", "region"])
            self.assertEqual(fk.to_columns, ["tenant_id", "region"])
            self.assertEqual(fk.on_update, "CASCADE")
            self.assertEqual(fk.on_delete, "RESTRICT")

            idx_map = {i.name: i for i in events.indexes}
            self.assertTrue(idx_map["idx_events_unique_kind"].unique)
            self.assertFalse(idx_map["idx_events_unique_kind"].partial)
            self.assertEqual(idx_map["idx_events_unique_kind"].columns, ["tenant_id", "kind"])

            self.assertTrue(idx_map["idx_events_partial_open"].partial)
            self.assertFalse(idx_map["idx_events_partial_open"].unique)

            self.assertEqual(idx_map["idx_events_expr_lower"].columns, ["<expr>"])

            # Serialized dict includes computed wasted_bytes and nested objects.
            data = schema.to_dict()
            self.assertEqual(data["wasted_bytes"], schema.freelist_count * schema.page_size)
            self.assertEqual(len(data["tables"]), 2)

    @unittest.skipUnless(STRICT_SUPPORTED, "STRICT tables require SQLite 3.37+")
    def test_strict_and_without_rowid_combinations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "strict.db"
            conn = sqlite3.connect(str(db))
            try:
                conn.executescript(
                    """
                    CREATE TABLE t_strict (id INTEGER PRIMARY KEY) STRICT;
                    CREATE TABLE t_wor (id INTEGER PRIMARY KEY) WITHOUT ROWID;
                    CREATE TABLE t_both_a (id INTEGER PRIMARY KEY) WITHOUT ROWID, STRICT;
                    CREATE TABLE t_both_b (id INTEGER PRIMARY KEY) STRICT, WITHOUT ROWID;
                    CREATE TABLE t_plain (id INTEGER PRIMARY KEY);
                    """
                )
                conn.commit()
            finally:
                conn.close()

            tmap = inspect_database(db, include_row_counts=False).table_map
            self.assertTrue(tmap["t_strict"].is_strict)
            self.assertFalse(tmap["t_strict"].without_rowid)

            self.assertFalse(tmap["t_wor"].is_strict)
            self.assertTrue(tmap["t_wor"].without_rowid)

            self.assertTrue(tmap["t_both_a"].is_strict)
            self.assertTrue(tmap["t_both_a"].without_rowid)

            self.assertTrue(tmap["t_both_b"].is_strict)
            self.assertTrue(tmap["t_both_b"].without_rowid)

            self.assertFalse(tmap["t_plain"].is_strict)
            self.assertFalse(tmap["t_plain"].without_rowid)
            self.assertIsNone(tmap["t_plain"].row_count)

    def test_metadata_and_no_row_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = build_clean_db(Path(tmp) / "meta.db")
            schema = inspect_database(db, include_row_counts=False)
            self.assertEqual(schema.user_version, 7)
            self.assertEqual(schema.application_id, 42)
            self.assertEqual(schema.journal_mode, "wal")
            self.assertGreater(schema.file_size_bytes, 0)
            self.assertIsNone(schema.table_map["orgs"].row_count)



    @unittest.skipUnless(sqlite3.sqlite_version_info >= (3, 31, 0), "Generated columns require SQLite 3.31+")
    def test_generated_columns_and_similar_internal_prefixes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "generated.db"
            conn = sqlite3.connect(db)
            conn.executescript(
                "CREATE TABLE t (id INTEGER PRIMARY KEY AUTOINCREMENT, x INT, "
                "y INT GENERATED ALWAYS AS (x + 1) VIRTUAL, "
                "z INT GENERATED ALWAYS AS (x + 2) STORED);"
                "INSERT INTO t (x) VALUES (2);"
                "CREATE TABLE sqliteXitems (id INTEGER PRIMARY KEY);"
            )
            conn.close()
            schema = inspect_database(db)
            self.assertEqual(sorted(schema.table_map), ["sqliteXitems", "t"])
            self.assertEqual([c.name for c in schema.table_map["t"].columns], ["id", "x", "y", "z"])

if __name__ == "__main__":
    unittest.main()
