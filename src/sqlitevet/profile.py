"""Read-only SQLite table and column data profiler."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from .inspect import connect_readonly, inspect_database, quote_ident


def _short(value: Any, max_len: int = 36) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bytes):
        return f"<BLOB {len(value)}B>"
    text = str(value).replace("\r", "\\r").replace("\n", "\\n")
    return text if len(text) <= max_len else text[: max_len - 1] + "…"


def profile_database(
    db_path: str | Path,
    *,
    table: str | None = None,
    top_n: int = 5,
) -> dict[str, Any]:
    """Compute row counts, null rates, distinct counts, min/max, and top values."""
    schema = inspect_database(db_path, include_row_counts=True)
    target_tables = schema.tables
    if table:
        target_tables = [t for t in schema.tables if t.name == table]
        if not target_tables:
            raise ValueError(f"Table not found: {table}")

    conn = connect_readonly(db_path)
    results: list[dict[str, Any]] = []
    try:
        for tinfo in target_tables:
            if tinfo.is_virtual:
                continue
            qt = quote_ident(tinfo.name)
            row_count = int(tinfo.row_count or 0)
            col_profiles: list[dict[str, Any]] = []

            for col in tinfo.columns:
                qc = quote_ident(col.name)
                try:
                    stats_row = conn.execute(
                        f"SELECT COUNT({qc}), COUNT(DISTINCT {qc}), MIN({qc}), MAX({qc}) FROM {qt};"
                    ).fetchone()
                    non_null = int(stats_row[0])
                    distinct = int(stats_row[1])
                    min_val = _short(stats_row[2]) if stats_row[2] is not None else None
                    max_val = _short(stats_row[3]) if stats_row[3] is not None else None
                except sqlite3.Error:
                    non_null, distinct, min_val, max_val = 0, 0, None, None

                nulls = max(0, row_count - non_null)
                null_pct = round((nulls / row_count) * 100.0, 1) if row_count else 0.0

                top_vals: list[dict[str, Any]] = []
                if non_null > 0 and top_n > 0:
                    try:
                        trows = conn.execute(
                            f"SELECT {qc}, COUNT(*) AS cnt FROM {qt} "
                            f"WHERE {qc} IS NOT NULL GROUP BY {qc} "
                            f"ORDER BY cnt DESC LIMIT ?;",
                            (top_n,),
                        ).fetchall()
                        top_vals = [
                            {"value": _short(r[0]), "count": int(r[1])}
                            for r in trows
                        ]
                    except sqlite3.Error:
                        pass

                col_profiles.append(
                    {
                        "name": col.name,
                        "type": col.type or "ANY",
                        "nulls": nulls,
                        "null_pct": null_pct,
                        "distinct": distinct,
                        "min": min_val,
                        "max": max_val,
                        "top_values": top_vals,
                    }
                )

            results.append(
                {
                    "table": tinfo.name,
                    "row_count": row_count,
                    "columns": col_profiles,
                }
            )
    finally:
        conn.close()

    return {
        "database": str(db_path),
        "tables": results,
    }


def format_profile_text(profile: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"Database: {profile['database']}")
    for tbl in profile["tables"]:
        lines.append("")
        lines.append(f"Table: {tbl['table']} ({tbl['row_count']:,} rows)")
        if not tbl["columns"]:
            lines.append("  (no columns)")
            continue
        cw = min(28, max(8, max(len(c["name"]) for c in tbl["columns"])))
        tw = min(14, max(6, max(len(c["type"]) for c in tbl["columns"])))
        hdr = f"  {'COLUMN':<{cw}}  {'TYPE':<{tw}}  {'NULL%':>6}  {'UNIQ':>6}  DETAILS"
        lines.append(hdr)
        lines.append("  " + "-" * (len(hdr) - 2))
        for c in tbl["columns"]:
            parts: list[str] = []
            if c["min"] is not None or c["max"] is not None:
                parts.append(f"[{c['min']} .. {c['max']}]")
            if c["top_values"]:
                sample = ", ".join(f"{t['value']} ({t['count']})" for t in c["top_values"][:3])
                parts.append(f"top: {sample}")
            name = c["name"] if len(c["name"]) <= cw else c["name"][: cw - 1] + "…"
            ctype = c["type"] if len(c["type"]) <= tw else c["type"][: tw - 1] + "…"
            lines.append(
                f"  {name:<{cw}}  {ctype:<{tw}}  {c['null_pct']:>5.1f}%  {c['distinct']:>6}  {'  '.join(parts)}"
            )
    return "\n".join(lines)


def format_profile_json(profile: dict[str, Any]) -> str:
    return json.dumps(profile, indent=2, ensure_ascii=False)
