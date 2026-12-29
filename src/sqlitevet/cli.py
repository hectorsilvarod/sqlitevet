"""Command-line interface for sqlitevet."""

from __future__ import annotations

import argparse
import sqlite3
import sys
import webbrowser
from pathlib import Path
from typing import Sequence

from . import __version__
from .audit import audit_database, format_audit_json, format_audit_text, has_failure
from .diff import diff_schemas, format_diff_json, format_diff_text
from .html_doc import render_html_doc
from .inspect import inspect_database
from .profile import format_profile_json, format_profile_text, profile_database


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sqlitevet",
        description="Read-only SQLite health auditor, schema differ, data profiler, and offline HTML doc generator.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"sqlitevet {__version__}",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # audit
    p_audit = sub.add_parser("audit", help="Run read-only integrity, FK, index, and schema lint checks.")
    p_audit.add_argument("database", help="Path to SQLite database file.")
    p_audit.add_argument("--quick", action="store_true", help="Use PRAGMA quick_check instead of integrity_check.")
    p_audit.add_argument("--ignore", default="", help="Comma-separated rule codes to skip (e.g. SV006,SV007).")
    p_audit.add_argument(
        "--fail-on",
        choices=("high", "medium", "low"),
        default=None,
        help="Exit non-zero if any finding meets or exceeds this severity.",
    )
    p_audit.add_argument("--json", action="store_true", help="Output report as JSON.")

    # diff
    p_diff = sub.add_parser("diff", help="Compare two SQLite database schemas and flag breaking migration risks.")
    p_diff.add_argument("old_db", help="Baseline SQLite database.")
    p_diff.add_argument("new_db", help="Target SQLite database.")
    p_diff.add_argument("--fail-on-breaking", action="store_true", help="Exit non-zero if breaking changes exist.")
    p_diff.add_argument("--json", action="store_true", help="Output diff as JSON.")

    # profile
    p_prof = sub.add_parser("profile", help="Profile table row counts, null rates, distinct counts, and top values.")
    p_prof.add_argument("database", help="Path to SQLite database file.")
    p_prof.add_argument("-t", "--table", default=None, help="Profile a single table.")
    p_prof.add_argument("--top", type=int, default=5, help="Top values per column (default: 5).")
    p_prof.add_argument("--json", action="store_true", help="Output profile as JSON.")

    # doc
    p_doc = sub.add_parser("doc", help="Generate a self-contained offline HTML data dictionary with an ER diagram.")
    p_doc.add_argument("database", help="Path to SQLite database file.")
    p_doc.add_argument("--diff", dest="diff_old", default=None, help="Optional baseline database to include a Schema Diff tab.")
    p_doc.add_argument("-o", "--output", default=None, help="Output HTML file (default: <db>.schema.html).")
    p_doc.add_argument("--title", default=None, help="Custom report title.")
    p_doc.add_argument("--quick", action="store_true", help="Use PRAGMA quick_check for the embedded audit.")
    p_doc.add_argument("--open", action="store_true", help="Open generated report in the default browser.")

    return parser


def _default_doc_path(db_path: str) -> Path:
    stem = Path(db_path).stem
    return Path(f"{stem}.schema.html")


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "audit":
            ignored = {c.strip() for c in args.ignore.split(",") if c.strip()}
            report = audit_database(args.database, quick=args.quick, ignore=ignored)
            print(format_audit_json(report) if args.json else format_audit_text(report))
            return 1 if has_failure(report, args.fail_on) else 0

        if args.command == "diff":
            old_schema = inspect_database(args.old_db, include_row_counts=False)
            new_schema = inspect_database(args.new_db, include_row_counts=False)
            result = diff_schemas(old_schema, new_schema)
            print(format_diff_json(result) if args.json else format_diff_text(result))
            return 1 if (args.fail_on_breaking and result["breaking_count"] > 0) else 0

        if args.command == "profile":
            prof = profile_database(args.database, table=args.table, top_n=args.top)
            print(format_profile_json(prof) if args.json else format_profile_text(prof))
            return 0

        if args.command == "doc":
            html_text = render_html_doc(
                args.database,
                diff_old_path=args.diff_old,
                title=args.title,
                quick=args.quick,
            )
            out_path = Path(args.output) if args.output else _default_doc_path(args.database)
            for db in (args.database, args.diff_old):
                if not db:
                    continue
                db_path = Path(db).resolve()
                protected = [db_path] + [
                    Path(str(db_path) + suffix) for suffix in ("-wal", "-shm", "-journal")
                ]
                for candidate in protected:
                    same = out_path.resolve() == candidate.resolve() or (
                        out_path.exists() and candidate.exists() and out_path.samefile(candidate)
                    )
                    if same:
                        raise ValueError(
                            f"Refusing to overwrite input database or its journal files: {out_path}"
                        )
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(html_text, encoding="utf-8")
            print(f"Wrote {out_path}")
            if args.open:
                webbrowser.open(out_path.resolve().as_uri())
            return 0

    except (FileNotFoundError, ValueError, sqlite3.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
