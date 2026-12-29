"""Structural SQLite schema diff with migration-risk classification."""

from __future__ import annotations

import json
from typing import Any

from .inspect import DatabaseSchema, ForeignKeyInfo, IndexInfo, TableInfo


def _fk_key(fk: ForeignKeyInfo) -> tuple[Any, ...]:
    return (
        tuple(fk.from_columns),
        fk.table,
        tuple(fk.to_columns),
        fk.on_update,
        fk.on_delete,
    )


def _index_sig(idx: IndexInfo) -> dict[str, Any]:
    return {
        "columns": idx.columns,
        "unique": idx.unique,
        "partial": idx.partial,
        "sql": (idx.sql or "").strip(),
    }


def _diff_table(old: TableInfo, new: TableInfo) -> dict[str, Any] | None:
    old_cols = {c.name: c for c in old.columns}
    new_cols = {c.name: c for c in new.columns}

    added_cols: list[dict[str, Any]] = []
    dropped_cols: list[dict[str, Any]] = []
    modified_cols: list[dict[str, Any]] = []
    risks: list[dict[str, str]] = []

    for cname in sorted(set(new_cols) - set(old_cols)):
        col = new_cols[cname]
        breaking = col.notnull and col.default is None
        added_cols.append({**col.to_dict(), "risk": "breaking" if breaking else "safe"})
        if breaking:
            risks.append(
                {
                    "level": "breaking",
                    "target": f"{new.name}.{cname}",
                    "message": "Added NOT NULL column without a DEFAULT value.",
                }
            )

    for cname in sorted(set(old_cols) - set(new_cols)):
        col = old_cols[cname]
        dropped_cols.append({**col.to_dict(), "risk": "breaking"})
        risks.append(
            {
                "level": "breaking",
                "target": f"{new.name}.{cname}",
                "message": "Dropped column (existing queries and old app versions may fail).",
            }
        )

    for cname in sorted(set(old_cols) & set(new_cols)):
        ca = old_cols[cname]
        cb = new_cols[cname]
        changes: list[str] = []
        level = "safe"
        if ca.type.upper() != cb.type.upper():
            changes.append(f"type {ca.type or 'NONE'} → {cb.type or 'NONE'}")
            level = "warning"
        if ca.notnull != cb.notnull:
            changes.append(f"notnull {ca.notnull} → {cb.notnull}")
            if cb.notnull:
                level = "breaking"
        if ca.default != cb.default:
            changes.append(f"default {ca.default!r} → {cb.default!r}")
            if level == "safe":
                level = "warning"
        if ca.pk != cb.pk:
            changes.append(f"pk {ca.pk} → {cb.pk}")
            level = "breaking"
        if ca.generated != cb.generated:
            if ca.generated is None:
                changes.append(f"now generated ({cb.generated}), INSERT and UPDATE cannot set this column")
                level = "breaking"
            elif cb.generated is None:
                changes.append(f"no longer generated ({ca.generated}), check writers that omit this column")
                if cb.notnull and (cb.default is None or cb.default.strip().upper() == "NULL"):
                    level = "breaking"
                elif level == "safe":
                    level = "warning"
            else:
                changes.append(f"generated storage {ca.generated} → {cb.generated}")
        if changes:
            modified_cols.append({"column": cname, "changes": changes, "risk": level})
            if level in {"breaking", "warning"}:
                risks.append(
                    {
                        "level": level,
                        "target": f"{new.name}.{cname}",
                        "message": "; ".join(changes),
                    }
                )

    # Indexes (ignore unnamed sqlite_autoindex_* exact duplicates when matching named indexes)
    old_idx = {i.name: i for i in old.indexes if not i.name.startswith("sqlite_autoindex_")}
    new_idx = {i.name: i for i in new.indexes if not i.name.startswith("sqlite_autoindex_")}
    added_idx = sorted(set(new_idx) - set(old_idx))
    dropped_idx = sorted(set(old_idx) - set(new_idx))
    changed_idx: list[dict[str, Any]] = []
    for iname in sorted(set(old_idx) & set(new_idx)):
        sa = _index_sig(old_idx[iname])
        sb = _index_sig(new_idx[iname])
        if sa != sb:
            changed_idx.append({"name": iname, "before": sa, "after": sb})
            if sa["unique"] and not sb["unique"]:
                risks.append(
                    {
                        "level": "warning",
                        "target": f"{new.name}.{iname}",
                        "message": "Index is no longer UNIQUE.",
                    }
                )
    for iname in dropped_idx:
        if old_idx[iname].unique:
            risks.append(
                {
                    "level": "warning",
                    "target": f"{new.name}.{iname}",
                    "message": "Dropped UNIQUE index (uniqueness guarantee removed).",
                }
            )

    # Track inline UNIQUE constraints separately because sqlite_autoindex_* names are positional.
    old_inline_u = {
        tuple(i.columns) for i in old.indexes
        if i.name.startswith("sqlite_autoindex_") and i.origin == "u" and i.unique
    }
    new_inline_u = {
        tuple(i.columns) for i in new.indexes
        if i.name.startswith("sqlite_autoindex_") and i.origin == "u" and i.unique
    }
    for ucols in sorted(new_inline_u - old_inline_u):
        added_idx.append(f"UNIQUE({', '.join(ucols)})")
    for ucols in sorted(old_inline_u - new_inline_u):
        label = f"UNIQUE({', '.join(ucols)})"
        dropped_idx.append(label)
        risks.append(
            {
                "level": "warning",
                "target": f"{new.name}.{label}",
                "message": "Dropped inline UNIQUE constraint (uniqueness guarantee removed).",
            }
        )

    # Foreign keys
    old_fks = {_fk_key(fk): fk for fk in old.foreign_keys}
    new_fks = {_fk_key(fk): fk for fk in new.foreign_keys}
    added_fks = [fk.to_dict() for k, fk in new_fks.items() if k not in old_fks]
    dropped_fks = [fk.to_dict() for k, fk in old_fks.items() if k not in new_fks]
    for fk in dropped_fks:
        risks.append(
            {
                "level": "warning",
                "target": f"{new.name}({', '.join(fk['from_columns'])})",
                "message": f"Dropped foreign key referencing {fk['table']}({', '.join(fk['to_columns'])}).",
            }
        )

    strict_changed = old.is_strict != new.is_strict
    without_rowid_changed = old.without_rowid != new.without_rowid

    if (
        not added_cols
        and not dropped_cols
        and not modified_cols
        and not added_idx
        and not dropped_idx
        and not changed_idx
        and not added_fks
        and not dropped_fks
        and not strict_changed
        and not without_rowid_changed
    ):
        return None

    return {
        "table": new.name,
        "added_columns": added_cols,
        "dropped_columns": dropped_cols,
        "modified_columns": modified_cols,
        "added_indexes": added_idx,
        "dropped_indexes": dropped_idx,
        "modified_indexes": changed_idx,
        "added_foreign_keys": added_fks,
        "dropped_foreign_keys": dropped_fks,
        "strict_changed": {"before": old.is_strict, "after": new.is_strict} if strict_changed else None,
        "without_rowid_changed": {"before": old.without_rowid, "after": new.without_rowid} if without_rowid_changed else None,
        "risks": risks,
    }


def diff_schemas(old: DatabaseSchema, new: DatabaseSchema) -> dict[str, Any]:
    """Compare two DatabaseSchema objects and flag migration risks."""
    old_tables = old.table_map
    new_tables = new.table_map

    added_tables = sorted(set(new_tables) - set(old_tables))
    dropped_tables = sorted(set(old_tables) - set(new_tables))
    modified_tables: list[dict[str, Any]] = []
    risks: list[dict[str, str]] = []

    for tname in dropped_tables:
        risks.append(
            {
                "level": "breaking",
                "target": tname,
                "message": "Dropped table.",
            }
        )

    for tname in sorted(set(old_tables) & set(new_tables)):
        tdiff = _diff_table(old_tables[tname], new_tables[tname])
        if tdiff is not None:
            modified_tables.append(tdiff)
            risks.extend(tdiff["risks"])

    added_views = sorted(set(new.views) - set(old.views))
    dropped_views = sorted(set(old.views) - set(new.views))
    modified_views = sorted(
        v for v in (set(old.views) & set(new.views))
        if old.views[v].strip() != new.views[v].strip()
    )

    added_triggers = sorted(set(new.triggers) - set(old.triggers))
    dropped_triggers = sorted(set(old.triggers) - set(new.triggers))
    modified_triggers = sorted(
        tr for tr in (set(old.triggers) & set(new.triggers))
        if old.triggers[tr]["sql"].strip() != new.triggers[tr]["sql"].strip()
    )

    breaking_count = sum(1 for r in risks if r["level"] == "breaking")
    warning_count = sum(1 for r in risks if r["level"] == "warning")

    has_changes = bool(
        added_tables
        or dropped_tables
        or modified_tables
        or added_views
        or dropped_views
        or modified_views
        or added_triggers
        or dropped_triggers
        or modified_triggers
    )

    return {
        "old": old.path,
        "new": new.path,
        "has_changes": has_changes,
        "breaking_count": breaking_count,
        "warning_count": warning_count,
        "risks": risks,
        "added_tables": added_tables,
        "dropped_tables": dropped_tables,
        "modified_tables": modified_tables,
        "views": {
            "added": added_views,
            "dropped": dropped_views,
            "modified": modified_views,
        },
        "triggers": {
            "added": added_triggers,
            "dropped": dropped_triggers,
            "modified": modified_triggers,
        },
    }


def format_diff_text(diff: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"Old: {diff['old']}")
    lines.append(f"New: {diff['new']}")

    if not diff["has_changes"]:
        lines.append("")
        lines.append("No schema differences found.")
        return "\n".join(lines)

    lines.append(
        f"Risk summary: {diff['breaking_count']} breaking  |  {diff['warning_count']} warning(s)"
    )

    if diff["added_tables"] or diff["dropped_tables"]:
        lines.append("")
        lines.append("Tables:")
        for t in diff["added_tables"]:
            lines.append(f"  + {t}")
        for t in diff["dropped_tables"]:
            lines.append(f"  - {t}  [BREAKING]")

    for mod in diff["modified_tables"]:
        lines.append("")
        lines.append(f"Table ~ {mod['table']}:")
        for c in mod["added_columns"]:
            tag = "  [BREAKING: NOT NULL without DEFAULT]" if c["risk"] == "breaking" else ""
            lines.append(f"  + col {c['name']} {c['type'] or ''}{tag}")
        for c in mod["dropped_columns"]:
            lines.append(f"  - col {c['name']} {c['type'] or ''}  [BREAKING]")
        for c in mod["modified_columns"]:
            tag = f"  [{c['risk'].upper()}]" if c["risk"] != "safe" else ""
            lines.append(f"  ~ col {c['column']}: {'; '.join(c['changes'])}{tag}")
        for i in mod["added_indexes"]:
            lines.append(f"  + index {i}")
        for i in mod["dropped_indexes"]:
            lines.append(f"  - index {i}")
        for i in mod["modified_indexes"]:
            lines.append(f"  ~ index {i['name']}")
        for fk in mod["added_foreign_keys"]:
            lines.append(f"  + fk ({', '.join(fk['from_columns'])}) → {fk['table']}({', '.join(fk['to_columns'])})")
        for fk in mod["dropped_foreign_keys"]:
            lines.append(f"  - fk ({', '.join(fk['from_columns'])}) → {fk['table']}({', '.join(fk['to_columns'])})")
        if mod["strict_changed"]:
            sc = mod["strict_changed"]
            lines.append(f"  ~ STRICT: {sc['before']} → {sc['after']}")
        if mod.get("without_rowid_changed"):
            wc = mod["without_rowid_changed"]
            lines.append(f"  ~ WITHOUT ROWID: {wc['before']} → {wc['after']}")

    for label, section in (("Views", diff["views"]), ("Triggers", diff["triggers"])):
        if section["added"] or section["dropped"] or section["modified"]:
            lines.append("")
            lines.append(f"{label}:")
            for name in section["added"]:
                lines.append(f"  + {name}")
            for name in section["dropped"]:
                lines.append(f"  - {name}")
            for name in section["modified"]:
                lines.append(f"  ~ {name}")

    return "\n".join(lines)


def format_diff_json(diff: dict[str, Any]) -> str:
    return json.dumps(diff, indent=2, ensure_ascii=False)
