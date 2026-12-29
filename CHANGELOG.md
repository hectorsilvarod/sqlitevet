# Changelog

All notable changes to this project will be documented in this file.

## [0.1.0] - 2026-12-28

### Fixed
- Prevent `doc` from overwriting input databases or their journal files.
- Preserve unique indexes when suggesting removal of duplicate indexes.
- Include generated columns and user tables whose names only resemble SQLite's internal `sqlite_` prefix.

### Added
- Safe read-only SQLite URI connection helper (`file:<path>?mode=ro`) with schema, pragma, index, foreign key, view, trigger, and row-count introspection.
- `sqlitevet audit`: 12 concrete health and schema lint checks (integrity check, broken FKs, missing FK indexes, redundant/duplicate indexes, tables without PK, non-STRICT tables, journal mode advisory, freelist bloat, untyped columns, floating-point money columns, empty tables, and FKs referencing non-unique columns) with copy-pasteable SQL fix hints, `--ignore`, `--fail-on`, and `--json`.
- `sqlitevet diff`: schema diff between two SQLite databases across tables, columns, indexes, foreign keys, views, and triggers with breaking/warning migration risk flags and `--fail-on-breaking`.
- `sqlitevet profile`: table and column data profiler (row counts, nulls, distinct counts, min/max, top values).
- `sqlitevet doc`: zero-network, single-file interactive HTML data dictionary with inline SVG ER diagram, searchable table cards, collapsible DDL, health audit tab, and optional schema diff tab.
- Reproducible example database generator (`examples/make_examples.py`).
- Zero external runtime dependencies; Python 3.9+ standard library only.
