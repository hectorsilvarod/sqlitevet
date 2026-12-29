"""Safe read-only SQLite connection helpers and full schema introspection."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote

_STRICT_RE = re.compile(r"\)\s*(?:WITHOUT\s+ROWID\s*,\s*)?STRICT\b", re.IGNORECASE)
_WITHOUT_ROWID_RE = re.compile(r"\)\s*(?:STRICT\s*,\s*)?WITHOUT\s+ROWID\b", re.IGNORECASE)


def quote_ident(name: str) -> str:
    """Safely double-quote a SQLite identifier."""
    return '"' + name.replace('"', '""') + '"'


def connect_readonly(db_path: str | Path) -> sqlite3.Connection:
    """Open an existing SQLite database in strict read-only URI mode."""
    path = Path(db_path)
    if not path.exists():
        raise FileNotFoundError(f"SQLite database not found: {db_path}")
    resolved = path.resolve()
    # Encode special URI characters so paths containing spaces, #, ?, or % work cleanly.
    posix = resolved.as_posix()
    prefix = "file:///" if (len(posix) >= 2 and posix[1] == ":") else "file:"
    uri = prefix + quote(posix, safe="/:") + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA query_only = ON;")
    except sqlite3.Error:
        pass
    return conn


@dataclass
class ColumnInfo:
    cid: int
    name: str
    type: str
    notnull: bool
    default: str | None
    pk: int
    generated: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "cid": self.cid,
            "name": self.name,
            "type": self.type,
            "notnull": self.notnull,
            "default": self.default,
            "pk": self.pk,
            **({"generated": self.generated} if self.generated else {}),
        }


@dataclass
class IndexInfo:
    name: str
    unique: bool
    origin: str
    partial: bool
    columns: list[str]
    sql: str | None
    key_specs: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "unique": self.unique,
            "origin": self.origin,
            "partial": self.partial,
            "columns": self.columns,
            "sql": self.sql,
            "key_specs": self.key_specs,
        }


@dataclass
class ForeignKeyInfo:
    id: int
    table: str
    from_columns: list[str]
    to_columns: list[str]
    on_update: str
    on_delete: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "table": self.table,
            "from_columns": self.from_columns,
            "to_columns": self.to_columns,
            "on_update": self.on_update,
            "on_delete": self.on_delete,
        }


@dataclass
class TableInfo:
    name: str
    sql: str
    columns: list[ColumnInfo] = field(default_factory=list)
    indexes: list[IndexInfo] = field(default_factory=list)
    foreign_keys: list[ForeignKeyInfo] = field(default_factory=list)
    row_count: int | None = None
    is_strict: bool = False
    without_rowid: bool = False
    is_virtual: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "sql": self.sql,
            "columns": [c.to_dict() for c in self.columns],
            "indexes": [i.to_dict() for i in self.indexes],
            "foreign_keys": [f.to_dict() for f in self.foreign_keys],
            "row_count": self.row_count,
            "is_strict": self.is_strict,
            "without_rowid": self.without_rowid,
            "is_virtual": self.is_virtual,
        }


@dataclass
class DatabaseSchema:
    path: str
    sqlite_version: str
    file_size_bytes: int
    page_size: int
    page_count: int
    freelist_count: int
    journal_mode: str
    encoding: str
    user_version: int
    application_id: int
    tables: list[TableInfo] = field(default_factory=list)
    views: dict[str, str] = field(default_factory=dict)
    triggers: dict[str, dict[str, str]] = field(default_factory=dict)

    @property
    def table_map(self) -> dict[str, TableInfo]:
        return {t.name: t for t in self.tables}

    @property
    def wasted_bytes(self) -> int:
        return self.freelist_count * self.page_size

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "sqlite_version": self.sqlite_version,
            "file_size_bytes": self.file_size_bytes,
            "page_size": self.page_size,
            "page_count": self.page_count,
            "freelist_count": self.freelist_count,
            "wasted_bytes": self.wasted_bytes,
            "journal_mode": self.journal_mode,
            "encoding": self.encoding,
            "user_version": self.user_version,
            "application_id": self.application_id,
            "tables": [t.to_dict() for t in self.tables],
            "views": self.views,
            "triggers": self.triggers,
        }


def _pragma_scalar(conn: sqlite3.Connection, pragma: str, default: Any = None) -> Any:
    try:
        row = conn.execute(f"PRAGMA {pragma};").fetchone()
        return row[0] if row is not None else default
    except sqlite3.Error:
        return default


def inspect_database(
    db_path: str | Path,
    *,
    include_row_counts: bool = True,
) -> DatabaseSchema:
    """Introspect a SQLite database completely in read-only mode."""
    path = Path(db_path)
    file_size = path.stat().st_size if path.exists() else 0

    conn = connect_readonly(path)
    try:
        page_size = int(_pragma_scalar(conn, "page_size", 4096) or 4096)
        page_count = int(_pragma_scalar(conn, "page_count", 0) or 0)
        freelist_count = int(_pragma_scalar(conn, "freelist_count", 0) or 0)
        journal_mode = str(_pragma_scalar(conn, "journal_mode", "unknown") or "unknown").lower()
        encoding = str(_pragma_scalar(conn, "encoding", "UTF-8") or "UTF-8")
        user_version = int(_pragma_scalar(conn, "user_version", 0) or 0)
        application_id = int(_pragma_scalar(conn, "application_id", 0) or 0)

        master_rows = conn.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_master "
            "WHERE lower(substr(name, 1, 7)) != 'sqlite_' ORDER BY type, name;"
        ).fetchall()

        index_sql_map: dict[str, str | None] = {}
        views: dict[str, str] = {}
        triggers: dict[str, dict[str, str]] = {}
        table_entries: list[tuple[str, str]] = []

        for row in master_rows:
            obj_type = row["type"]
            name = row["name"]
            sql = row["sql"] or ""
            if obj_type == "table":
                table_entries.append((name, sql))
            elif obj_type == "index":
                index_sql_map[name] = row["sql"]
            elif obj_type == "view":
                views[name] = sql
            elif obj_type == "trigger":
                triggers[name] = {"table": row["tbl_name"] or "", "sql": sql}

        # Use PRAGMA table_list on SQLite 3.37+ for authoritative strict/wr flags.
        table_flags: dict[str, tuple[bool, bool]] = {}
        try:
            for tl in conn.execute("PRAGMA table_list;").fetchall():
                if tl["schema"] == "main":
                    table_flags[str(tl["name"])] = (bool(tl["strict"]), bool(tl["wr"]))
        except sqlite3.Error:
            table_flags = {}

        tables: list[TableInfo] = []
        for tname, tsql in table_entries:
            is_virtual = tsql.lstrip().upper().startswith("CREATE VIRTUAL TABLE")
            qname = quote_ident(tname)
            if tname in table_flags:
                is_strict, without_rowid = table_flags[tname]
            else:
                is_strict = bool(_STRICT_RE.search(tsql))
                without_rowid = bool(_WITHOUT_ROWID_RE.search(tsql))
            tinfo = TableInfo(
                name=tname,
                sql=tsql,
                is_virtual=is_virtual,
                is_strict=is_strict,
                without_rowid=without_rowid,
            )

            # Columns, including generated columns but excluding hidden virtual-table columns.
            if sqlite3.sqlite_version_info >= (3, 26, 0):
                column_rows = [
                    col for col in conn.execute(f"PRAGMA table_xinfo({qname});").fetchall()
                    if int(col["hidden"]) != 1
                ]
            else:
                column_rows = conn.execute(f"PRAGMA table_info({qname});").fetchall()
            for col in column_rows:
                hidden = int(col["hidden"]) if "hidden" in col.keys() else 0
                tinfo.columns.append(
                    ColumnInfo(
                        cid=int(col["cid"]),
                        name=str(col["name"]),
                        type=str(col["type"] or ""),
                        notnull=bool(col["notnull"]),
                        default=None if col["dflt_value"] is None else str(col["dflt_value"]),
                        pk=int(col["pk"]),
                        generated={2: "VIRTUAL", 3: "STORED"}.get(hidden),
                    )
                )

            # Indexes
            if not is_virtual:
                for idx in conn.execute(f"PRAGMA index_list({qname});").fetchall():
                    iname = str(idx["name"])
                    idx_cols: list[str] = []
                    key_specs: list[dict[str, Any]] = []
                    try:
                        xrows = conn.execute(f"PRAGMA index_xinfo({quote_ident(iname)});").fetchall()
                        xrows_key = [r for r in xrows if int(r["key"]) == 1]
                        xrows_sorted = sorted(xrows_key, key=lambda r: int(r["seqno"]))
                        for r in xrows_sorted:
                            cname = "<expr>" if r["name"] is None else str(r["name"])
                            idx_cols.append(cname)
                            key_specs.append(
                                {
                                    "column": cname,
                                    "desc": bool(r["desc"]),
                                    "coll": str(r["coll"] or "BINARY"),
                                }
                            )
                    except sqlite3.Error:
                        cols_raw = conn.execute(f"PRAGMA index_info({quote_ident(iname)});").fetchall()
                        cols_sorted = sorted(cols_raw, key=lambda r: int(r["seqno"]))
                        for r in cols_sorted:
                            cname = "<expr>" if r["name"] is None else str(r["name"])
                            idx_cols.append(cname)
                            key_specs.append({"column": cname, "desc": False, "coll": "BINARY"})
                    tinfo.indexes.append(
                        IndexInfo(
                            name=iname,
                            unique=bool(idx["unique"]),
                            origin=str(idx["origin"] or "c"),
                            partial=bool(idx["partial"]),
                            columns=idx_cols,
                            sql=index_sql_map.get(iname),
                            key_specs=key_specs,
                        )
                    )

                # Foreign keys grouped by id (supports composite foreign keys cleanly)
                fk_groups: dict[int, list[sqlite3.Row]] = {}
                for fk in conn.execute(f"PRAGMA foreign_key_list({qname});").fetchall():
                    fk_groups.setdefault(int(fk["id"]), []).append(fk)

                for fk_id in sorted(fk_groups):
                    rows = sorted(fk_groups[fk_id], key=lambda r: int(r["seq"]))
                    first = rows[0]
                    tinfo.foreign_keys.append(
                        ForeignKeyInfo(
                            id=fk_id,
                            table=str(first["table"]),
                            from_columns=[str(r["from"]) for r in rows],
                            to_columns=[
                                (str(r["to"]) if r["to"] is not None else "")
                                for r in rows
                            ],
                            on_update=str(first["on_update"]),
                            on_delete=str(first["on_delete"]),
                        )
                    )

            # Row count
            if include_row_counts and not is_virtual:
                try:
                    tinfo.row_count = int(
                        conn.execute(f"SELECT COUNT(*) FROM {qname};").fetchone()[0]
                    )
                except sqlite3.Error:
                    tinfo.row_count = None

            tables.append(tinfo)

        return DatabaseSchema(
            path=str(db_path),
            sqlite_version=sqlite3.sqlite_version,
            file_size_bytes=file_size,
            page_size=page_size,
            page_count=page_count,
            freelist_count=freelist_count,
            journal_mode=journal_mode,
            encoding=encoding,
            user_version=user_version,
            application_id=application_id,
            tables=tables,
            views=views,
            triggers=triggers,
        )
    finally:
        conn.close()
