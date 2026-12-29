# sqlitevet

[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/)
[![Zero dependencies](https://img.shields.io/badge/runtime%20dependencies-zero-brightgreen.svg)](pyproject.toml)

**Zero-dependency, read-only CLI to audit SQLite health, diff schemas for breaking changes, profile data, and export offline HTML docs with an ER diagram.**

![sqlitevet demo: auditing a database, comparing two schemas, and generating an offline HTML report](docs/assets/demo.gif)

Recorded with the [sample databases](#quickstart). `head` shows the first lines of the longer audit and diff output; the final checksum check confirms that neither database changed. Colors were added for the recording.

## Highlights

- **Zero runtime dependencies** — pure Python 3.9+ standard library (`sqlite3`, `argparse`, `json`, `urllib`).
- **Strictly read-only** — always opens databases via SQLite URI mode (`file:<path>?mode=ro`), never modifying or creating database files.
- **Offline, self-contained HTML docs** — exports a single HTML file with an inline SVG ER diagram, searchable table dictionary, collapsible DDL, embedded health audit, and optional schema diff tab. Zero external network requests, zero CDNs, zero API keys.
- **CI-friendly** — JSON output (`--json`) and explicit exit-code gates (`--fail-on`, `--fail-on-breaking`) for pull request checks.

## Install

Requires **Python 3.9 or newer**. No other Python packages are needed to run sqlitevet. This release is distributed through GitHub and is not published on PyPI.

Install version 0.1.0 directly from GitHub (requires Git):

```sh
pip install git+https://github.com/hectorsilvarod/sqlitevet@v0.1.0
```

Or install the prebuilt wheel from the [v0.1.0 release](https://github.com/hectorsilvarod/sqlitevet/releases/tag/v0.1.0) (no Git required):

```sh
pip install https://github.com/hectorsilvarod/sqlitevet/releases/download/v0.1.0/sqlitevet-0.1.0-py3-none-any.whl
```

Use a virtual environment if your system restricts installing packages globally. For example, create one with `python3 -m venv .venv` and activate it before running pip.

From a source checkout:

```sh
git clone https://github.com/hectorsilvarod/sqlitevet.git
cd sqlitevet
pip install .
```

### Run without installing

Run directly from a clone of this repository using `PYTHONPATH=src`:

```sh
PYTHONPATH=src python3 -m sqlitevet --help
```

Check version:

```sh
sqlitevet --version
```

## Why sqlitevet?

Use sqlitevet when you want to check an existing SQLite database without changing it. With nothing but Python 3.9+, you can run it directly from a cloned copy of this repository without installing anything. You can find problems, compare two versions of the database structure, and produce one self-contained HTML report with an entity-relationship (ER) diagram that you can open offline or send to someone else. JSON output and failure exit codes also make it easy to run these checks automatically.

| Tool | What it does well | Choose it over sqlitevet when… |
| ---- | ----------------- | -------------------------------- |
| [sqlite-utils](https://github.com/simonw/sqlite-utils) | A Python CLI and library for importing CSV and JSON data, running SQL, analyzing tables, transforming schemas, and applying migrations. | You want to create, import, transform, or migrate data, or control SQLite from your own Python program. |
| [Datasette](https://docs.datasette.io/) | Turns data into an interactive website and JSON API for exploring and publishing it. It serves read-only SQL queries by default. | You want people to browse rows, run their own queries, or access the data through a web API. |
| [sqldiff](https://www.sqlite.org/sqldiff.html) | The official SQLite utility compares database contents and outputs SQL that transforms one database into another. It also has a schema-only summary option. | You need to see exactly which rows were inserted, updated, or deleted, or get SQL that applies those data changes. sqlitevet compares structure only. |
| [SchemaSpy](https://github.com/schemaspy/schemaspy) | A Java application that generates HTML documentation and ER diagrams for many database systems, and reports design anomalies such as missing indexes. | You document PostgreSQL, MySQL, or other databases alongside SQLite, or want a full browsable documentation site. |
| [DB Browser for SQLite](https://sqlitebrowser.org/) | A desktop application with a spreadsheet-like interface for creating and designing databases, editing and searching records, importing and exporting data, and running SQL queries. | You prefer a visual interface or need to edit the database by hand. |

These tools complement each other: you can audit a database with sqlitevet, then apply the fixes you choose with sqlite-utils or DB Browser for SQLite. sqlitevet does not edit databases, compare row-by-row data, generate migrations, or support databases other than SQLite.

## Quickstart

Generate the two sample databases (`app_v1.db` and `app_v2.db`) to try every command locally:

```sh
python3 examples/make_examples.py /tmp/sqlitevet-demo
cd /tmp/sqlitevet-demo
```

---

### 1. `audit` — Health, integrity & schema lint

Runs read-only `PRAGMA` integrity checks and schema best-practice rules (`SV001`–`SV012`), calculates a health score (`0–100`), and suggests copy-pasteable SQL fixes.

```sh
sqlitevet audit app_v1.db
```

```text
Database:     app_v1.db (44.0 KB, SQLite 3.54.0)
Tables:       6  |  Journal: delete
Health score: 24/100  (high=0, medium=7, low=10)

[MEDIUM] SV003  order_items(order_id)
         Foreign key to 'orders' has no leading index (causes full table scans on parent DELETE/UPDATE).
         fix: CREATE INDEX "idx_order_items_order_id" ON "order_items" ("order_id");
[MEDIUM] SV003  order_items(product_id)
         Foreign key to 'products' has no leading index (causes full table scans on parent DELETE/UPDATE).
         fix: CREATE INDEX "idx_order_items_product_id" ON "order_items" ("product_id");
[MEDIUM] SV004  orders.idx_orders_user
         Index 'idx_orders_user' (user_id) is a prefix of 'idx_orders_user_status' (user_id, status).
         fix: DROP INDEX "idx_orders_user";
[MEDIUM] SV005  legacy_notes
         Table has no explicit PRIMARY KEY.
         fix: Add an explicit PRIMARY KEY column (e.g., `id INTEGER PRIMARY KEY`) to "legacy_notes".
[MEDIUM] SV010  order_items.unit_price
         Column 'unit_price' uses floating-point type 'REAL', which causes rounding errors for currency.
         fix: Store integer minor units (e.g. cents as INTEGER) or exact decimal strings.
[MEDIUM] SV010  orders.total_amount
         Column 'total_amount' uses floating-point type 'REAL', which causes rounding errors for currency.
         fix: Store integer minor units (e.g. cents as INTEGER) or exact decimal strings.
[MEDIUM] SV010  products.price
         Column 'price' uses floating-point type 'REAL', which causes rounding errors for currency.
         fix: Store integer minor units (e.g. cents as INTEGER) or exact decimal strings.
[LOW   ] SV006  audit_log
         Table does not use STRICT mode (SQLite allows mismatched column types by default).
         fix: Consider recreating with `... ) STRICT;` on SQLite 3.37+.
...
[LOW   ] SV007  database
         journal_mode is 'delete'; WAL generally improves concurrent read/write performance.
         fix: PRAGMA journal_mode = WAL;
[LOW   ] SV009  legacy_notes.meta
         Column has vague/empty declared type (none).
[LOW   ] SV011  audit_log
         Table contains 0 rows (verify it is still actively used).
[LOW   ] SV011  legacy_notes
         Table contains 0 rows (verify it is still actively used).
```

Useful flags:

- `--quick` — run `PRAGMA quick_check` instead of `PRAGMA integrity_check`
- `--ignore SV006,SV007` — skip comma-separated rule codes
- `--fail-on {high,medium,low}` — exit non-zero if any finding meets or exceeds the severity threshold
- `--json` — emit structured JSON output

#### Audit rules (`SV001`–`SV012`)

| Code | Severity | What it checks |
| ---- | -------- | -------------- |
| `SV001` | high | `PRAGMA integrity_check` / `quick_check` errors |
| `SV002` | high | Broken foreign key references (`PRAGMA foreign_key_check`) |
| `SV003` | medium | Foreign key without a leading index |
| `SV004` | medium | Duplicate or redundant prefix index |
| `SV005` | medium | Table missing an explicit `PRIMARY KEY` |
| `SV006` | low | Table not using `STRICT` mode |
| `SV007` | low | `journal_mode` is not `wal` (or `memory`) |
| `SV008` | low | Reclaimable freelist bloat (≥ 10 pages and ≥ 20% free) |
| `SV009` | low | Column with empty or `ANY` declared type |
| `SV010` | medium | Currency-named column using `REAL` / `FLOAT` / `DOUBLE` |
| `SV011` | low | Empty table (0 rows) |
| `SV012` | medium | Foreign key referencing non-unique target column(s) |

---

### 2. `diff` — Schema diff & migration risk flags

Compares tables, columns, indexes, foreign keys, `STRICT` mode, views, and triggers between two SQLite databases and flags **breaking** changes (dropped tables/columns, added `NOT NULL` columns without a `DEFAULT`, tightened `NOT NULL`, primary key changes) and **warnings** (type or default changes, dropped or downgraded `UNIQUE` indexes).

Changing an existing column to a generated column breaks direct writes. Switching back is breaking when writers must supply a new value and a warning otherwise. A change between `VIRTUAL` and `STORED` alone is reported without blocking CI. The diff does not compare generation expressions.

```sh
sqlitevet diff app_v1.db app_v2.db
```

```text
Old: app_v1.db
New: app_v2.db
Risk summary: 9 breaking  |  0 warning(s)

Tables:
  + invoices
  - audit_log  [BREAKING]
  - legacy_notes  [BREAKING]

Table ~ order_items:
  + col unit_price_cents INTEGER  [BREAKING: NOT NULL without DEFAULT]
  - col unit_price REAL  [BREAKING]
  + index idx_order_items_order
  + index idx_order_items_product

Table ~ orders:
  + col currency TEXT  [BREAKING: NOT NULL without DEFAULT]
  + col total_cents INTEGER  [BREAKING: NOT NULL without DEFAULT]
  - col total_amount REAL  [BREAKING]
  - index idx_orders_user

Table ~ products:
  + col price_cents INTEGER  [BREAKING: NOT NULL without DEFAULT]
  - col price REAL  [BREAKING]

Views:
  ~ active_orders
```

Useful flags:

- `--fail-on-breaking` — exit non-zero when `breaking_count > 0`
- `--json` — emit structured JSON output

---

### 3. `profile` — Table & column data profile

Reports row counts, null rates, distinct counts, min/max bounds, and most frequent values (text output shows up to 3 top values per column; `--json` includes up to `--top`).

```sh
sqlitevet profile app_v2.db --table orders
```

```text
Database: app_v2.db

Table: orders (4 rows)
  COLUMN       TYPE      NULL%    UNIQ  DETAILS
  ---------------------------------------------
  id           INTEGER    0.0%       4  [1 .. 4]  top: 1 (1), 2 (1), 3 (1)
  user_id      INTEGER    0.0%       3  [1 .. 3]  top: 2 (2), 1 (1), 3 (1)
  status       TEXT       0.0%       3  [cancelled .. pending]  top: paid (2), pending (1), cancelled (1)
  total_cents  INTEGER    0.0%       3  [1250 .. 4999]  top: 2900 (2), 4999 (1), 1250 (1)
  currency     TEXT       0.0%       1  [USD .. USD]  top: USD (4)
  created_at   TEXT       0.0%       4  [2026-11-20T12:00:00Z .. 2026-12-03T11:10:00Z]  top: 2026-12-03T11:10:00Z (1), 2026-12-01T16:45:00Z (1), 2026-11-21T08:30:00Z (1)
```

Useful flags:

- `-t`, `--table TABLE` — profile a single table
- `--top N` — number of top values to compute per column (default: `5`)
- `--json` — emit structured JSON output

---

### 4. `doc` — Offline HTML data dictionary & ER diagram

Generates a single, zero-network HTML file featuring:

- **ER Diagram tab** — interactive inline SVG diagram; click any table to highlight relationships, double-click to jump to its dictionary card.
- **Tables tab** — searchable data dictionary (shortcut: `/`) with column metadata, indexes, foreign keys, and collapsible DDL.
- **Health Audit tab** — severity-filterable `audit` findings with one-click copy buttons for SQL fixes.
- **Views & Triggers tab** — shown automatically when views or triggers are present.
- **Schema Diff tab** — included when `--diff <old_db>` is passed.
- Light/dark theme toggle.

```sh
sqlitevet doc app_v2.db --diff app_v1.db -o app_v2.schema.html
```

```text
Wrote app_v2.schema.html
```

![Offline sqlitevet HTML report showing the ER diagram for the sample database](docs/assets/html-report.png)

Useful flags:

- `--diff OLD_DB` — include a **Schema Diff** tab comparing `OLD_DB` to `DATABASE`
- `-o`, `--output PATH` — output path (default: `<db_stem>.schema.html`)
- `--title TEXT` — custom report title
- `--quick` — use `PRAGMA quick_check` for the embedded audit
- `--open` — open the generated HTML file in your default browser

## GitHub Actions example

Gate pull requests on high-severity audit findings or breaking schema changes, and upload the offline HTML data dictionary as a workflow artifact:

```yaml
name: SQLite Schema Check

on:
  pull_request:

jobs:
  sqlitevet:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Install sqlitevet
        run: pip install git+https://github.com/hectorsilvarod/sqlitevet.git@v0.1.0

      - name: Audit target database
        run: sqlitevet audit path/to/new.db --fail-on high

      - name: Check for breaking schema changes
        run: sqlitevet diff path/to/baseline.db path/to/new.db --fail-on-breaking

      - name: Build offline HTML data dictionary
        if: always()
        run: sqlitevet doc path/to/new.db --diff path/to/baseline.db -o schema.html

      - name: Upload HTML data dictionary
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: sqlite-schema-doc
          path: schema.html
```

## Local development

Run the zero-dependency unit test suite:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for design principles and PR guidelines, and [CHANGELOG.md](CHANGELOG.md) for release notes.

## License

[MIT License](LICENSE)
