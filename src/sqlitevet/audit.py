"""Read-only SQLite health, integrity, and schema lint checks."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .inspect import DatabaseSchema, TableInfo, connect_readonly, inspect_database, quote_ident

SEVERITY_RANK = {"high": 3, "medium": 2, "low": 1}
_MONEY_COL_RE = re.compile(
    r"(?:^|_)(price|amount|total|subtotal|balance|cost|fee|fees|salary|revenue|tax|discount|payment|cents)(?:$|_)",
    re.IGNORECASE,
)
_REAL_TYPE_RE = re.compile(r"\b(REAL|FLOAT|DOUBLE)\b", re.IGNORECASE)
_SCORE_PENALTY = {"high": 20, "medium": 8, "low": 2}


@dataclass(frozen=True)
class Finding:
    """Single actionable health or schema lint finding."""

    code: str
    severity: str
    target: str
    message: str
    fix: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "target": self.target,
            "message": self.message,
            "fix": self.fix,
        }


def _leading_column_sets(table: TableInfo) -> list[tuple[str, ...]]:
    """Return index column prefixes plus single-column integer PK alias."""
    seqs: list[tuple[str, ...]] = []
    pk_cols = [c for c in sorted(table.columns, key=lambda x: x.pk) if c.pk > 0]
    if pk_cols:
        seqs.append(tuple(c.name for c in pk_cols))
    for idx in table.indexes:
        if not idx.partial and idx.columns and "<expr>" not in idx.columns:
            seqs.append(tuple(idx.columns))
    return seqs


def _has_leading_index(table: TableInfo, fk_cols: list[str]) -> bool:
    fk_lower = tuple(c.lower() for c in fk_cols)
    for seq in _leading_column_sets(table):
        seq_lower = tuple(c.lower() for c in seq)
        if len(seq_lower) >= len(fk_lower) and seq_lower[: len(fk_lower)] == fk_lower:
            return True
    return False


def _is_unique_target(target_table: TableInfo, target_cols: list[str]) -> bool:
    pk_cols = [c.name.lower() for c in sorted(target_table.columns, key=lambda x: x.pk) if c.pk > 0]
    if not target_cols or all(c == "" for c in target_cols):
        return bool(pk_cols)
    t_lower = [c.lower() for c in target_cols]
    if pk_cols == t_lower:
        return True
    for idx in target_table.indexes:
        if idx.unique and not idx.partial and [c.lower() for c in idx.columns] == t_lower:
            return True
    return False


def _safe_index_name(table_name: str, cols: list[str]) -> str:
    clean = "_".join(re.sub(r"[^A-Za-z0-9]+", "_", c).strip("_") for c in cols)
    tclean = re.sub(r"[^A-Za-z0-9]+", "_", table_name).strip("_")
    return f"idx_{tclean}_{clean}"


def audit_database(
    db_path: str | Path,
    *,
    quick: bool = False,
    ignore: set[str] | None = None,
    schema: DatabaseSchema | None = None,
) -> dict[str, Any]:
    """Run all read-only health and schema lint checks on a SQLite database."""
    ignored = {code.strip().upper() for code in (ignore or set()) if code.strip()}
    info = schema if schema is not None else inspect_database(db_path)
    findings: list[Finding] = []
    table_map = {k.lower(): v for k, v in info.table_map.items()}

    def add(code: str, severity: str, target: str, message: str, fix: str | None = None) -> None:
        if code.upper() in ignored:
            return
        findings.append(Finding(code=code, severity=severity, target=target, message=message, fix=fix))

    # Runtime integrity checks (read-only PRAGMAs)
    conn = connect_readonly(db_path)
    try:
        pragma = "quick_check" if quick else "integrity_check"
        try:
            rows = conn.execute(f"PRAGMA {pragma}(10);").fetchall()
            messages = [str(r[0]) for r in rows if r and r[0] is not None]
            if messages and not (len(messages) == 1 and messages[0].lower() == "ok"):
                add(
                    "SV001",
                    "high",
                    "database",
                    f"PRAGMA {pragma} reported issues: {'; '.join(messages[:3])}",
                    "Restore from backup or run `.recover` via the sqlite3 CLI.",
                )
        except sqlite3.Error as exc:
            add("SV001", "high", "database", f"PRAGMA {pragma} failed: {exc}")

        # Run foreign_key_check per table so one mismatched FK (SV012) cannot mask SV002 elsewhere.
        for tbl in info.tables:
            if tbl.is_virtual or not tbl.foreign_keys:
                continue
            try:
                fk_violations = conn.execute(
                    f"PRAGMA foreign_key_check({quote_ident(tbl.name)});"
                ).fetchall()
                if fk_violations:
                    add(
                        "SV002",
                        "high",
                        tbl.name,
                        f"{len(fk_violations)} broken foreign key reference(s) detected by PRAGMA foreign_key_check.",
                        f"Inspect orphan rows in {quote_ident(tbl.name)} and restore or delete invalid references.",
                    )
            except sqlite3.Error as exc:
                add(
                    "SV002",
                    "high",
                    tbl.name,
                    f"PRAGMA foreign_key_check({tbl.name}) failed: {exc}",
                    "Check that referenced parent columns have a PRIMARY KEY or UNIQUE index.",
                )
    finally:
        conn.close()

    # Database-level advisories
    if info.journal_mode not in {"wal", "memory"}:
        add(
            "SV007",
            "low",
            "database",
            f"journal_mode is '{info.journal_mode}'; WAL generally improves concurrent read/write performance.",
            "PRAGMA journal_mode = WAL;",
        )

    if info.page_count > 0 and info.freelist_count >= 10:
        free_ratio = info.freelist_count / info.page_count
        if free_ratio >= 0.20:
            pct = free_ratio * 100.0
            kb = info.wasted_bytes / 1024.0
            add(
                "SV008",
                "low",
                "database",
                f"{pct:.1f}% of pages are unused freelist pages ({kb:.1f} KB reclaimable).",
                "VACUUM;",
            )

    # Per-table schema checks
    for tbl in info.tables:
        if tbl.is_virtual:
            continue

        pk_cols = [c for c in tbl.columns if c.pk > 0]
        if not pk_cols:
            add(
                "SV005",
                "medium",
                tbl.name,
                "Table has no explicit PRIMARY KEY.",
                f"Add an explicit PRIMARY KEY column (e.g., `id INTEGER PRIMARY KEY`) to {quote_ident(tbl.name)}.",
            )

        if not tbl.is_strict:
            add(
                "SV006",
                "low",
                tbl.name,
                "Table does not use STRICT mode (SQLite allows mismatched column types by default).",
                "Consider recreating with `... ) STRICT;` on SQLite 3.37+.",
            )

        if tbl.row_count == 0:
            add(
                "SV011",
                "low",
                tbl.name,
                "Table contains 0 rows (verify it is still actively used).",
            )

        # Column checks
        for col in tbl.columns:
            ctype = col.type.strip()
            if not ctype or ctype.upper() == "ANY":
                add(
                    "SV009",
                    "low",
                    f"{tbl.name}.{col.name}",
                    f"Column has vague/empty declared type ({ctype or 'none'}).",
                )
            elif _REAL_TYPE_RE.search(ctype) and _MONEY_COL_RE.search(col.name):
                add(
                    "SV010",
                    "medium",
                    f"{tbl.name}.{col.name}",
                    f"Column '{col.name}' uses floating-point type '{ctype}', which causes rounding errors for currency.",
                    "Store integer minor units (e.g. cents as INTEGER) or exact decimal strings.",
                )

        # Foreign key checks
        for fk in tbl.foreign_keys:
            if not _has_leading_index(tbl, fk.from_columns):
                idx_name = _safe_index_name(tbl.name, fk.from_columns)
                cols_sql = ", ".join(quote_ident(c) for c in fk.from_columns)
                add(
                    "SV003",
                    "medium",
                    f"{tbl.name}({', '.join(fk.from_columns)})",
                    f"Foreign key to '{fk.table}' has no leading index (causes full table scans on parent DELETE/UPDATE).",
                    f"CREATE INDEX {quote_ident(idx_name)} ON {quote_ident(tbl.name)} ({cols_sql});",
                )

            target_tbl = table_map.get(fk.table.lower())
            if target_tbl is not None and not _is_unique_target(target_tbl, fk.to_columns):
                add(
                    "SV012",
                    "medium",
                    f"{tbl.name}({', '.join(fk.from_columns)})",
                    f"Foreign key references non-unique column(s) {fk.table}({', '.join(fk.to_columns)}).",
                    f"Add a UNIQUE index or PRIMARY KEY on {quote_ident(fk.table)}({', '.join(quote_ident(c) for c in fk.to_columns if c)}).",
                )

        # Redundant / duplicate index checks (ignore partial & expression indexes)
        def _index_key_sig(idx: Any) -> list[tuple[str, bool, str]]:
            if idx.key_specs:
                return [
                    (str(k["column"]).lower(), bool(k["desc"]), str(k["coll"]).upper())
                    for k in idx.key_specs
                ]
            return [(c.lower(), False, "BINARY") for c in idx.columns]

        solid_indexes = [
            idx for idx in tbl.indexes
            if not idx.partial and idx.columns and "<expr>" not in idx.columns
        ]
        # Prefer flagging user-created indexes (origin == 'c') over autoindexes on exact duplicates.
        solid_indexes.sort(key=lambda idx: (0 if idx.origin == "c" else 1, idx.name))
        reported_pairs: set[tuple[str, str]] = set()
        for i, idx_a in enumerate(solid_indexes):
            for j, idx_b in enumerate(solid_indexes):
                if i == j:
                    continue
                sig_a = _index_key_sig(idx_a)
                sig_b = _index_key_sig(idx_b)
                if len(sig_a) > len(sig_b):
                    continue
                if sig_b[: len(sig_a)] != sig_a:
                    continue
                # Preserve uniqueness unless the other index enforces the same constraint.
                if idx_a.unique and (len(sig_a) < len(sig_b) or not idx_b.unique):
                    continue
                # Keep the single autoindex when one is an exact duplicate of a user index.
                if len(sig_a) == len(sig_b) and idx_a.origin != "c" and idx_b.origin == "c":
                    continue
                pair = (idx_a.name, idx_b.name) if len(sig_a) < len(sig_b) else tuple(sorted((idx_a.name, idx_b.name)))
                if pair in reported_pairs:
                    continue
                reported_pairs.add(pair)
                drop_hint = (
                    f"DROP INDEX {quote_ident(idx_a.name)};"
                    if idx_a.origin == "c"
                    else "Remove the redundant inline constraint when rebuilding the table."
                )
                relation = "duplicates" if len(sig_a) == len(sig_b) else "is a prefix of"
                add(
                    "SV004",
                    "medium",
                    f"{tbl.name}.{idx_a.name}",
                    f"Index '{idx_a.name}' ({', '.join(idx_a.columns)}) {relation} '{idx_b.name}' ({', '.join(idx_b.columns)}).",
                    drop_hint,
                )

    findings.sort(key=lambda f: (-SEVERITY_RANK.get(f.severity, 0), f.code, f.target))

    counts = {"high": 0, "medium": 0, "low": 0}
    penalty = 0
    for f in findings:
        counts[f.severity] = counts.get(f.severity, 0) + 1
        penalty += _SCORE_PENALTY.get(f.severity, 0)
    score = max(0, 100 - penalty)

    return {
        "database": info.path,
        "sqlite_version": info.sqlite_version,
        "file_size_bytes": info.file_size_bytes,
        "tables": len(info.tables),
        "journal_mode": info.journal_mode,
        "health_score": score,
        "counts": counts,
        "findings": [f.to_dict() for f in findings],
    }


def has_failure(report: dict[str, Any], fail_on: str | None) -> bool:
    if not fail_on:
        return False
    threshold = SEVERITY_RANK.get(fail_on.lower(), 0)
    return any(SEVERITY_RANK.get(f["severity"], 0) >= threshold for f in report["findings"])


def format_audit_text(report: dict[str, Any]) -> str:
    lines: list[str] = []
    kb = report["file_size_bytes"] / 1024.0
    c = report["counts"]
    lines.append(f"Database:     {report['database']} ({kb:.1f} KB, SQLite {report['sqlite_version']})")
    lines.append(f"Tables:       {report['tables']}  |  Journal: {report['journal_mode']}")
    lines.append(
        f"Health score: {report['health_score']}/100  "
        f"(high={c['high']}, medium={c['medium']}, low={c['low']})"
    )

    findings = report["findings"]
    if not findings:
        lines.append("")
        lines.append("No issues found.")
        return "\n".join(lines)

    lines.append("")
    for f in findings:
        sev = f["severity"].upper().ljust(6)
        lines.append(f"[{sev}] {f['code']}  {f['target']}")
        lines.append(f"         {f['message']}")
        if f.get("fix"):
            lines.append(f"         fix: {f['fix']}")
    return "\n".join(lines)


def format_audit_json(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, ensure_ascii=False)
