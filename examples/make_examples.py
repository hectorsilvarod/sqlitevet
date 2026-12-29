#!/usr/bin/env python3
"""Generate reproducible sample SQLite databases (app_v1.db & app_v2.db) for sqlitevet demos."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path


def _build_v1(path: Path) -> None:
    if path.exists():
        path.unlink()
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'member',
            created_at TEXT NOT NULL
        );

        CREATE TABLE products (
            id INTEGER PRIMARY KEY,
            sku TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            price REAL NOT NULL
        );

        CREATE TABLE orders (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id),
            status TEXT NOT NULL DEFAULT 'pending',
            total_amount REAL NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE order_items (
            id INTEGER PRIMARY KEY,
            order_id INTEGER NOT NULL REFERENCES orders(id),
            product_id INTEGER NOT NULL REFERENCES products(id),
            quantity INTEGER NOT NULL,
            unit_price REAL NOT NULL
        );

        CREATE TABLE legacy_notes (
            body TEXT,
            meta
        );

        CREATE TABLE audit_log (
            id INTEGER PRIMARY KEY,
            action TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        -- Intentional redundant prefix index pair for audit demo
        CREATE INDEX idx_orders_user ON orders(user_id);
        CREATE INDEX idx_orders_user_status ON orders(user_id, status);

        CREATE VIEW active_orders AS
        SELECT id, user_id, total_amount FROM orders WHERE status != 'cancelled';

        INSERT INTO users (email, name, role, created_at) VALUES
            ('alex@example.com', 'Alex Rivera', 'admin', '2026-11-01T10:00:00Z'),
            ('sam@example.com', 'Sam Chen', 'member', '2026-11-05T14:22:00Z'),
            ('taylor@example.com', 'Taylor Patel', 'member', '2026-11-12T09:15:00Z');

        INSERT INTO products (sku, title, price) VALUES
            ('PRO-PLAN', 'Pro Plan', 29.00),
            ('TEAM-ADDON', 'Team Seat', 12.50),
            ('AUDIT-PACK', 'Audit Pack', 49.99);

        INSERT INTO orders (user_id, status, total_amount, created_at) VALUES
            (1, 'paid', 49.99, '2026-11-20T12:00:00Z'),
            (2, 'paid', 29.00, '2026-11-21T08:30:00Z'),
            (2, 'pending', 12.50, '2026-12-01T16:45:00Z'),
            (3, 'cancelled', 29.00, '2026-12-03T11:10:00Z');

        INSERT INTO order_items (order_id, product_id, quantity, unit_price) VALUES
            (1, 3, 1, 49.99),
            (2, 1, 1, 29.00),
            (3, 2, 1, 12.50),
            (4, 1, 1, 29.00);
        """
    )
    conn.commit()
    conn.close()


def _build_v2(path: Path) -> None:
    if path.exists():
        path.unlink()
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.executescript(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'member',
            created_at TEXT NOT NULL
        );

        CREATE TABLE products (
            id INTEGER PRIMARY KEY,
            sku TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            price_cents INTEGER NOT NULL
        );

        CREATE TABLE orders (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id),
            status TEXT NOT NULL DEFAULT 'pending',
            total_cents INTEGER NOT NULL,
            currency TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE order_items (
            id INTEGER PRIMARY KEY,
            order_id INTEGER NOT NULL REFERENCES orders(id),
            product_id INTEGER NOT NULL REFERENCES products(id),
            quantity INTEGER NOT NULL,
            unit_price_cents INTEGER NOT NULL
        );

        CREATE TABLE invoices (
            id INTEGER PRIMARY KEY,
            order_id INTEGER NOT NULL UNIQUE REFERENCES orders(id),
            issued_at TEXT NOT NULL
        );

        CREATE INDEX idx_orders_user_status ON orders(user_id, status);
        CREATE INDEX idx_order_items_order ON order_items(order_id);
        CREATE INDEX idx_order_items_product ON order_items(product_id);

        CREATE VIEW active_orders AS
        SELECT id, user_id, total_cents, currency FROM orders WHERE status != 'cancelled';

        INSERT INTO users (email, name, role, created_at) VALUES
            ('alex@example.com', 'Alex Rivera', 'admin', '2026-11-01T10:00:00Z'),
            ('sam@example.com', 'Sam Chen', 'member', '2026-11-05T14:22:00Z'),
            ('taylor@example.com', 'Taylor Patel', 'member', '2026-11-12T09:15:00Z');

        INSERT INTO products (sku, title, price_cents) VALUES
            ('PRO-PLAN', 'Pro Plan', 2900),
            ('TEAM-ADDON', 'Team Seat', 1250),
            ('AUDIT-PACK', 'Audit Pack', 4999);

        INSERT INTO orders (user_id, status, total_cents, currency, created_at) VALUES
            (1, 'paid', 4999, 'USD', '2026-11-20T12:00:00Z'),
            (2, 'paid', 2900, 'USD', '2026-11-21T08:30:00Z'),
            (2, 'pending', 1250, 'USD', '2026-12-01T16:45:00Z'),
            (3, 'cancelled', 2900, 'USD', '2026-12-03T11:10:00Z');

        INSERT INTO order_items (order_id, product_id, quantity, unit_price_cents) VALUES
            (1, 3, 1, 4999),
            (2, 1, 1, 2900),
            (3, 2, 1, 1250),
            (4, 1, 1, 2900);

        INSERT INTO invoices (order_id, issued_at) VALUES
            (1, '2026-11-20T12:01:00Z'),
            (2, '2026-11-21T08:31:00Z');
        """
    )
    conn.commit()
    conn.close()


def main() -> None:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent
    out_dir.mkdir(parents=True, exist_ok=True)
    _build_v1(out_dir / "app_v1.db")
    _build_v2(out_dir / "app_v2.db")
    print(f"Created {out_dir / 'app_v1.db'} and {out_dir / 'app_v2.db'}")


if __name__ == "__main__":
    main()
