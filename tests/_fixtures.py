"""Reusable SQLite database builders for sqlitevet unit tests."""

from __future__ import annotations

import sqlite3
from pathlib import Path

STRICT_SUPPORTED = sqlite3.sqlite_version_info >= (3, 37, 0)


def _fresh_conn(path: Path) -> sqlite3.Connection:
    if path.exists():
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(str(path))


def build_clean_db(path: Path, *, strict: bool | None = None) -> Path:
    """Build a healthy WAL-mode database that passes all SV001-SV012 checks."""
    use_strict = STRICT_SUPPORTED if strict is None else strict
    suffix = " STRICT" if use_strict else ""
    conn = _fresh_conn(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA user_version = 7;")
        conn.execute("PRAGMA application_id = 42;")
        conn.executescript(
            f"""
            CREATE TABLE orgs (
                id INTEGER PRIMARY KEY,
                slug TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL
            ){suffix};

            CREATE TABLE members (
                id INTEGER PRIMARY KEY,
                org_id INTEGER NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
                email TEXT NOT NULL UNIQUE,
                balance_cents INTEGER NOT NULL DEFAULT 0
            ){suffix};

            CREATE INDEX idx_members_org_id ON members(org_id);

            CREATE VIEW org_member_counts AS
            SELECT o.slug, COUNT(m.id) AS member_count
            FROM orgs o
            LEFT JOIN members m ON m.org_id = o.id
            GROUP BY o.id;

            CREATE TRIGGER trg_orgs_name_nonempty
            BEFORE INSERT ON orgs
            WHEN length(trim(NEW.name)) = 0
            BEGIN
                SELECT RAISE(ABORT, 'name cannot be empty');
            END;

            INSERT INTO orgs (id, slug, name) VALUES
                (1, 'acme', 'Acme Corp'),
                (2, 'globex', 'Globex Inc');

            INSERT INTO members (id, org_id, email, balance_cents) VALUES
                (1, 1, 'alice@example.com', 1500),
                (2, 1, 'bob@example.com', 2500),
                (3, 2, 'carol@example.com', 0);
            """
        )
        conn.commit()
    finally:
        conn.close()
    return path


def build_flawed_db(path: Path) -> Path:
    """Build a database intentionally triggering SV002-SV011 (default DELETE journal mode).

    Note: SV012 (FK referencing a non-unique parent column) is tested separately because
    SQLite's `PRAGMA foreign_key_check;` raises `OperationalError: foreign key mismatch`
    when any table has a non-unique FK target, which currently causes `audit.py` to skip
    SV002 across the entire database.
    """
    conn = _fresh_conn(path)
    try:
        conn.execute("PRAGMA foreign_keys = OFF;")
        conn.executescript(
            """
            CREATE TABLE parents (
                id INTEGER PRIMARY KEY,
                code TEXT NOT NULL,
                label TEXT NOT NULL
            );

            CREATE TABLE children (
                id INTEGER PRIMARY KEY,
                parent_id INTEGER NOT NULL REFERENCES parents(id),
                price REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                extra
            );

            -- Unindexed FK triggers SV003.
            -- Redundant prefix index pair triggers SV004.
            CREATE INDEX idx_children_status ON children(status);
            CREATE INDEX idx_children_status_price ON children(status, price);

            -- Exact duplicate index triggers SV004 once.
            CREATE INDEX idx_parents_label_a ON parents(label);
            CREATE INDEX idx_parents_label_b ON parents(label);

            -- No explicit PK (SV005), vague ANY type (SV009), empty table (SV011).
            CREATE TABLE empty_notes (
                body ANY,
                untyped_col
            );

            -- Large table to produce reclaimable freelist pages (SV008).
            CREATE TABLE bloat (
                id INTEGER PRIMARY KEY,
                payload TEXT NOT NULL
            );

            INSERT INTO parents (id, code, label) VALUES (1, 'A', 'Alpha');
            INSERT INTO children (id, parent_id, price, status, extra)
            VALUES (1, 999, 19.99, 'open', 'note');
            """
        )
        # Insert enough rows then delete them to create >= 10 freelist pages and >= 20% free ratio.
        conn.executemany(
            "INSERT INTO bloat (payload) VALUES (?);",
            [("x" * 2000,) for _ in range(120)],
        )
        conn.execute("DELETE FROM bloat WHERE id > 1;")
        conn.commit()
    finally:
        conn.close()
    return path


def build_non_unique_fk_db(path: Path) -> Path:
    """Build a database with an FK referencing a non-unique column (triggers SV012)."""
    conn = _fresh_conn(path)
    try:
        conn.execute("PRAGMA foreign_keys = OFF;")
        conn.executescript(
            """
            CREATE TABLE parents (
                id INTEGER PRIMARY KEY,
                code TEXT NOT NULL
            );
            CREATE TABLE children (
                id INTEGER PRIMARY KEY,
                parent_code TEXT REFERENCES parents(code)
            );
            CREATE INDEX idx_children_parent_code ON children(parent_code);
            INSERT INTO parents (id, code) VALUES (1, 'A');
            INSERT INTO children (id, parent_code) VALUES (1, 'A');
            """
        )
        conn.commit()
    finally:
        conn.close()
    return path


def build_v1_db(path: Path) -> Path:
    """Build baseline v1 database for migration diff tests."""
    conn = _fresh_conn(path)
    try:
        conn.executescript(
            """
            CREATE TABLE users (
                id INTEGER PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                role TEXT DEFAULT 'member',
                legacy_code TEXT
            );

            CREATE TABLE items (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE NO ACTION,
                price REAL NOT NULL,
                sku TEXT NOT NULL
            );

            CREATE TABLE obsolete (
                id INTEGER PRIMARY KEY,
                note TEXT
            );

            CREATE UNIQUE INDEX idx_items_sku ON items(sku);
            CREATE INDEX idx_items_user ON items(user_id);

            CREATE VIEW v_user_emails AS SELECT id, email FROM users;
            CREATE VIEW v_obsolete AS SELECT id FROM obsolete;

            CREATE TRIGGER trg_old AFTER INSERT ON obsolete
            BEGIN
                SELECT 1;
            END;

            CREATE TRIGGER trg_mod AFTER UPDATE ON users
            BEGIN
                SELECT 1;
            END;

            INSERT INTO users (id, email, name, role, legacy_code)
            VALUES (1, 'a@example.com', 'Alice', 'member', 'L1');
            INSERT INTO items (id, user_id, price, sku)
            VALUES (1, 1, 9.99, 'SKU-1');
            """
        )
        conn.commit()
    finally:
        conn.close()
    return path


def build_v2_db(path: Path) -> Path:
    """Build target v2 database with safe, warning, and breaking changes relative to v1."""
    conn = _fresh_conn(path)
    try:
        conn.executescript(
            """
            CREATE TABLE users (
                id INTEGER PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user',
                must_have TEXT NOT NULL,
                bio TEXT DEFAULT ''
            );

            CREATE TABLE items (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                price INTEGER NOT NULL,
                sku TEXT NOT NULL
            );

            CREATE TABLE invoices (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id),
                total_cents INTEGER NOT NULL
            );

            -- Dropped UNIQUE guarantee on idx_items_sku (warning)
            CREATE INDEX idx_items_sku ON items(sku);
            -- Dropped idx_items_user, added idx_items_user_price
            CREATE INDEX idx_items_user_price ON items(user_id, price);

            CREATE VIEW v_user_emails AS SELECT id, email, name FROM users;
            CREATE VIEW v_invoices AS SELECT id, total_cents FROM invoices;

            CREATE TRIGGER trg_new AFTER INSERT ON invoices
            BEGIN
                SELECT 1;
            END;

            CREATE TRIGGER trg_mod AFTER UPDATE ON users
            BEGIN
                SELECT 2;
            END;

            INSERT INTO users (id, email, name, role, must_have, bio)
            VALUES (1, 'a@example.com', 'Alice', 'user', 'ok', '');
            INSERT INTO items (id, user_id, price, sku)
            VALUES (1, 1, 999, 'SKU-1');
            INSERT INTO invoices (id, user_id, total_cents)
            VALUES (1, 1, 999);
            """
        )
        conn.commit()
    finally:
        conn.close()
    return path


def build_hostile_db(path: Path) -> Path:
    """Build a database containing XSS-hostile identifiers, defaults, views, and triggers."""
    conn = _fresh_conn(path)
    try:
        bad_tbl = '</script><img src=x onerror=alert(1)>'
        bad_col = '<script>alert("col")</script>&\u2028\u2029'
        bad_default = "'</script><svg onload=alert(1)>'"
        qt = '"' + bad_tbl.replace('"', '""') + '"'
        qc = '"' + bad_col.replace('"', '""') + '"'
        conn.execute(
            f"CREATE TABLE {qt} (id INTEGER PRIMARY KEY, {qc} TEXT DEFAULT {bad_default});"
        )
        conn.execute(
            f"INSERT INTO {qt} (id, {qc}) VALUES (1, '</script><b>hi</b>');"
        )
        conn.execute(
            'CREATE VIEW "</script><view>" AS SELECT id FROM ' + qt + ';'
        )
        conn.execute(
            f'CREATE TRIGGER "</script><trg>" AFTER INSERT ON {qt} '
            "BEGIN SELECT '</script><script>alert(2)</script>'; END;"
        )
        conn.commit()
    finally:
        conn.close()
    return path
