"""Self-contained, zero-network HTML data dictionary with inline SVG ER diagram."""

from __future__ import annotations

import html
import json
import re
from datetime import datetime, timezone
from typing import Any

from . import __version__
from .audit import audit_database
from .diff import diff_schemas
from .inspect import DatabaseSchema, inspect_database


def safe_json_for_script(obj: Any) -> str:
    """Escape JSON safely for embedding inside a <script type='application/json'> element."""
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def build_doc_payload(
    schema: DatabaseSchema,
    audit_report: dict[str, Any],
    *,
    diff_report: dict[str, Any] | None = None,
    title: str | None = None,
) -> dict[str, Any]:
    return {
        "title": title or schema.path,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "version": __version__,
        "schema": schema.to_dict(),
        "audit": audit_report,
        "diff": diff_report,
    }


def render_html_doc(
    db_path: str,
    *,
    diff_old_path: str | None = None,
    title: str | None = None,
    quick: bool = False,
) -> str:
    """Inspect a SQLite database (and optional baseline diff) and render offline HTML."""
    schema = inspect_database(db_path)
    audit_report = audit_database(db_path, quick=quick, schema=schema)
    diff_report = None
    if diff_old_path:
        old_schema = inspect_database(diff_old_path)
        diff_report = diff_schemas(old_schema, schema)

    payload = build_doc_payload(schema, audit_report, diff_report=diff_report, title=title)
    page_title = html.escape(payload["title"])
    data_json = safe_json_for_script(payload)
    replacements = {
        "__PAGE_TITLE__": page_title,
        "__PAYLOAD_JSON__": data_json,
    }
    return re.sub(
        r"__PAGE_TITLE__|__PAYLOAD_JSON__",
        lambda m: replacements[m.group(0)],
        _HTML_TEMPLATE,
    )


_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>sqlitevet — __PAGE_TITLE__</title>
<style>
  :root {
    --bg: #f6f8fa;
    --surface: #ffffff;
    --surface-alt: #f0f3f6;
    --border: #d8dee4;
    --text: #1f2328;
    --muted: #59636e;
    --accent: #0969da;
    --accent-soft: #ddf4ff;
    --ok: #1a7f37;
    --ok-soft: #dafbe1;
    --warn: #9a6700;
    --warn-soft: #fff8c5;
    --err: #cf222e;
    --err-soft: #ffebe9;
    --purple: #6639ba;
    --purple-soft: #fbefff;
    --code-bg: #f6f8fa;
    --shadow: 0 1px 2px rgba(31, 35, 40, 0.06);
    --radius: 10px;
    --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
    --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  }
  [data-theme="dark"] {
    --bg: #0d1117;
    --surface: #161b22;
    --surface-alt: #1f2630;
    --border: #30363d;
    --text: #e6edf3;
    --muted: #8b949e;
    --accent: #58a6ff;
    --accent-soft: rgba(56, 139, 253, 0.16);
    --ok: #3fb950;
    --ok-soft: rgba(46, 160, 67, 0.16);
    --warn: #d29922;
    --warn-soft: rgba(187, 128, 9, 0.18);
    --err: #f85149;
    --err-soft: rgba(248, 81, 73, 0.18);
    --purple: #d2a8ff;
    --purple-soft: rgba(163, 113, 247, 0.16);
    --code-bg: #0d1117;
    --shadow: 0 1px 3px rgba(0, 0, 0, 0.35);
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; background: var(--bg); color: var(--text); font-family: var(--sans); font-size: 14px; line-height: 1.45; }
  code, pre { font-family: var(--mono); }
  button, input { font-family: inherit; font-size: 13px; color: var(--text); }
  .wrap { max-width: 1440px; margin: 0 auto; padding: 20px 24px 48px; }
  header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 18px; }
  .brand { display: flex; align-items: center; gap: 12px; min-width: 0; }
  .logo { background: var(--ok); color: #fff; font-family: var(--mono); font-weight: 700; font-size: 13px; padding: 6px 9px; border-radius: 8px; }
  h1 { margin: 0; font-size: 19px; font-weight: 650; }
  .subtitle { color: var(--muted); font-size: 12px; margin-top: 2px; }
  .btn { background: var(--surface); border: 1px solid var(--border); border-radius: 7px; padding: 6px 11px; cursor: pointer; box-shadow: var(--shadow); font-weight: 500; }
  .btn:hover { background: var(--surface-alt); border-color: var(--muted); }
  .btn.active { background: var(--accent-soft); border-color: var(--accent); color: var(--accent); }
  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin-bottom: 18px; }
  .kpi { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 14px 16px; box-shadow: var(--shadow); }
  .kpi-label { font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); font-weight: 600; }
  .kpi-val { font-size: 24px; font-weight: 700; margin-top: 4px; font-variant-numeric: tabular-nums; }
  .kpi-val.ok { color: var(--ok); }
  .kpi-val.warn { color: var(--warn); }
  .kpi-val.err { color: var(--err); }
  .kpi-sub { font-size: 12px; color: var(--muted); margin-top: 2px; }
  .tabs { display: flex; gap: 4px; border-bottom: 1px solid var(--border); margin-bottom: 14px; flex-wrap: wrap; }
  .tab { background: none; border: none; border-bottom: 2px solid transparent; padding: 8px 14px; cursor: pointer; font-weight: 600; color: var(--muted); font-size: 13px; margin-bottom: -1px; }
  .tab:hover { color: var(--text); }
  .tab.active { color: var(--accent); border-bottom-color: var(--accent); }
  .tab-count { background: var(--surface-alt); color: var(--muted); padding: 1px 6px; border-radius: 99px; font-size: 11px; margin-left: 5px; }
  .panel { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 16px; box-shadow: var(--shadow); margin-bottom: 14px; }
  .er-wrap { overflow-x: auto; }
  .er-svg { display: block; min-width: 100%; height: auto; }
  .er-node { cursor: pointer; }
  .er-node rect.box { fill: var(--surface); stroke: var(--border); stroke-width: 1.5; rx: 8; }
  .er-node.selected rect.box { stroke: var(--accent); stroke-width: 2.5; }
  .er-node rect.head { fill: var(--surface-alt); }
  .er-node text.tname { font-family: var(--mono); font-size: 12.5px; font-weight: 700; fill: var(--text); }
  .er-node text.tcount { font-family: var(--mono); font-size: 10px; fill: var(--muted); }
  .er-node text.cname { font-family: var(--mono); font-size: 11px; fill: var(--text); }
  .er-node text.ctype { font-family: var(--mono); font-size: 10px; fill: var(--muted); }
  .er-edge { fill: none; stroke: var(--muted); stroke-width: 1.4; opacity: 0.6; }
  .er-edge.active { stroke: var(--accent); stroke-width: 2.4; opacity: 1; }
  .toolbar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 12px; }
  .search-wrap { flex: 1 1 260px; position: relative; }
  .search-wrap input { width: 100%; background: var(--surface); border: 1px solid var(--border); border-radius: 7px; padding: 7px 36px 7px 11px; box-shadow: var(--shadow); }
  .search-wrap input:focus { outline: 2px solid var(--accent-soft); border-color: var(--accent); }
  .kbd { position: absolute; right: 9px; top: 50%; transform: translateY(-50%); font-family: var(--mono); font-size: 11px; color: var(--muted); border: 1px solid var(--border); border-radius: 4px; padding: 0 5px; background: var(--surface-alt); }
  .tbl-card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); margin-bottom: 14px; overflow: hidden; box-shadow: var(--shadow); }
  .tbl-card.highlight { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
  .tbl-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; padding: 12px 16px; background: var(--surface-alt); border-bottom: 1px solid var(--border); }
  .tbl-name { font-family: var(--mono); font-size: 15px; font-weight: 700; }
  .badges { display: flex; gap: 5px; flex-wrap: wrap; align-items: center; }
  .badge { display: inline-block; font-family: var(--mono); font-size: 11px; font-weight: 600; padding: 2px 7px; border-radius: 99px; background: var(--surface); border: 1px solid var(--border); color: var(--muted); }
  .badge.pk { background: var(--warn-soft); color: var(--warn); border-color: transparent; }
  .badge.fk { background: var(--purple-soft); color: var(--purple); border-color: transparent; }
  .badge.uniq { background: var(--accent-soft); color: var(--accent); border-color: transparent; }
  .badge.strict { background: var(--ok-soft); color: var(--ok); border-color: transparent; }
  .badge.high, .badge.breaking { background: var(--err-soft); color: var(--err); border-color: transparent; }
  .badge.medium, .badge.warning { background: var(--warn-soft); color: var(--warn); border-color: transparent; }
  .badge.low, .badge.safe { background: var(--accent-soft); color: var(--accent); border-color: transparent; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { text-align: left; padding: 8px 14px; border-bottom: 1px solid var(--border); vertical-align: top; }
  th { font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); font-weight: 650; }
  tr:last-child td { border-bottom: none; }
  .sub-section { padding: 10px 16px; border-top: 1px solid var(--border); font-size: 12.5px; }
  .sub-title { font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); margin-bottom: 6px; }
  pre.sql { background: var(--code-bg); border: 1px solid var(--border); border-radius: 7px; padding: 10px 12px; margin: 6px 0 0; overflow-x: auto; font-size: 12px; white-space: pre-wrap; word-break: break-word; }
  details summary { cursor: pointer; font-size: 12px; font-weight: 600; color: var(--muted); user-select: none; }
  .finding { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 12px 15px; margin-bottom: 10px; box-shadow: var(--shadow); }
  .finding-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 4px; }
  .fix-box { display: flex; align-items: center; justify-content: space-between; gap: 8px; background: var(--code-bg); border: 1px solid var(--border); border-radius: 6px; padding: 6px 10px; margin-top: 7px; font-family: var(--mono); font-size: 12px; overflow-x: auto; }
  .hidden { display: none !important; }
  .empty { text-align: center; color: var(--muted); padding: 28px; }
  footer { margin-top: 24px; color: var(--muted); font-size: 12px; display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="brand">
      <div class="logo">sqlitevet</div>
      <div>
        <h1 id="doc-title"></h1>
        <div class="subtitle" id="doc-subtitle"></div>
      </div>
    </div>
    <button class="btn" id="btn-theme" type="button">Theme</button>
  </header>

  <section class="kpis" id="kpis"></section>

  <div class="tabs" role="tablist">
    <button class="tab active" data-tab="er" type="button">ER Diagram</button>
    <button class="tab" data-tab="tables" type="button">Tables<span class="tab-count" id="cnt-tables">0</span></button>
    <button class="tab" data-tab="audit" type="button">Health Audit<span class="tab-count" id="cnt-audit">0</span></button>
    <button class="tab hidden" data-tab="views" id="tab-views-btn" type="button">Views &amp; Triggers<span class="tab-count" id="cnt-views">0</span></button>
    <button class="tab hidden" data-tab="diff" id="tab-diff-btn" type="button">Schema Diff<span class="tab-count" id="cnt-diff">0</span></button>
  </div>

  <section id="pane-er">
    <div class="panel">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;flex-wrap:wrap;gap:8px;">
        <span style="font-size:12px;color:var(--muted);">Click any table to highlight relationships; double-click to open its dictionary card.</span>
        <button class="btn hidden" id="btn-clear-er" type="button" style="padding:3px 9px;font-size:12px;">Clear selection</button>
      </div>
      <div class="er-wrap" id="er-container"></div>
    </div>
  </section>

  <section id="pane-tables" class="hidden">
    <div class="toolbar">
      <div class="search-wrap">
        <input id="table-search" type="search" placeholder="Filter tables or column names..." autocomplete="off">
        <span class="kbd">/</span>
      </div>
    </div>
    <div id="tables-container"></div>
  </section>

  <section id="pane-audit" class="hidden">
    <div class="toolbar" id="audit-filters"></div>
    <div id="audit-container"></div>
  </section>

  <section id="pane-views" class="hidden">
    <div id="views-container"></div>
  </section>

  <section id="pane-diff" class="hidden">
    <div id="diff-container"></div>
  </section>

  <footer>
    <span>Generated offline with <strong>sqlitevet</strong> — read-only, zero external network requests.</span>
    <span style="font-family:var(--mono);font-size:11px;">Shortcut: / search tables</span>
  </footer>
</div>

<script id="sqlitevet-data" type="application/json">__PAYLOAD_JSON__</script>
<script>
(function () {
  "use strict";
  const PAYLOAD = JSON.parse(document.getElementById("sqlitevet-data").textContent);
  const SCHEMA = PAYLOAD.schema || {};
  const TABLES = SCHEMA.tables || [];
  const AUDIT = PAYLOAD.audit || { findings: [], counts: { high: 0, medium: 0, low: 0 }, health_score: 100 };
  const DIFF = PAYLOAD.diff || null;

  const state = {
    tab: "er",
    selectedTable: null,
    tableSearch: "",
    auditSev: "all",
  };

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (k === "class") node.className = v;
        else if (k === "text") node.textContent = v;
        else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
        else if (v !== null && v !== undefined) node.setAttribute(k, String(v));
      }
    }
    if (children) {
      for (const ch of children) {
        if (ch !== null && ch !== undefined) node.appendChild(typeof ch === "string" ? document.createTextNode(ch) : ch);
      }
    }
    return node;
  }

  function svgEl(tag, attrs) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
    }
    return node;
  }

  function formatBytes(b) {
    if (!b) return "0 B";
    if (b < 1024) return b + " B";
    if (b < 1024 * 1024) return (b / 1024).toFixed(1) + " KB";
    return (b / (1024 * 1024)).toFixed(2) + " MB";
  }

  function copyBtn(text, label) {
    const btn = el("button", { class: "btn", type: "button", style: "padding:3px 8px;font-size:11px;flex-shrink:0;", text: label || "Copy" });
    btn.addEventListener("click", () => {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(() => {
          btn.textContent = "Copied!";
          setTimeout(() => { btn.textContent = label || "Copy"; }, 1200);
        }).catch(() => {});
      }
    });
    return btn;
  }

  // Theme
  function applyTheme(t) {
    document.documentElement.setAttribute("data-theme", t);
    try { localStorage.setItem("sqlitevet-theme", t); } catch (e) {}
  }
  const savedTheme = (() => { try { return localStorage.getItem("sqlitevet-theme"); } catch (e) { return null; } })();
  const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  applyTheme(savedTheme || (prefersDark ? "dark" : "light"));
  document.getElementById("btn-theme").addEventListener("click", () => {
    applyTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark");
  });

  // Header
  document.getElementById("doc-title").textContent = PAYLOAD.title;
  document.getElementById("doc-subtitle").textContent =
    "SQLite " + (SCHEMA.sqlite_version || "") + " · journal=" + (SCHEMA.journal_mode || "") +
    " · generated " + (PAYLOAD.generated_at || "") + " · sqlitevet v" + (PAYLOAD.version || "");

  // KPIs
  const totalCols = TABLES.reduce((s, t) => s + (t.columns || []).length, 0);
  const totalIdx = TABLES.reduce((s, t) => s + (t.indexes || []).length, 0);
  const totalFk = TABLES.reduce((s, t) => s + (t.foreign_keys || []).length, 0);
  const score = AUDIT.health_score;
  const scoreCls = score >= 85 ? "ok" : (score >= 60 ? "warn" : "err");
  const kpis = document.getElementById("kpis");
  for (const c of [
    { label: "Health Score", val: score + "/100", cls: scoreCls, sub: (AUDIT.findings || []).length + " findings" },
    { label: "Tables", val: String(TABLES.length), sub: totalCols + " columns" },
    { label: "Indexes", val: String(totalIdx), sub: totalFk + " foreign keys" },
    { label: "Database Size", val: formatBytes(SCHEMA.file_size_bytes || 0), sub: formatBytes(SCHEMA.wasted_bytes || 0) + " freelist" },
    { label: "Views / Triggers", val: Object.keys(SCHEMA.views || {}).length + " / " + Object.keys(SCHEMA.triggers || {}).length, sub: "encoding: " + (SCHEMA.encoding || "") },
  ]) {
    kpis.appendChild(el("div", { class: "kpi" }, [
      el("div", { class: "kpi-label", text: c.label }),
      el("div", { class: "kpi-val" + (c.cls ? " " + c.cls : ""), text: c.val }),
      el("div", { class: "kpi-sub", text: c.sub }),
    ]));
  }

  function syncTabs() {
    document.querySelectorAll(".tab").forEach(b => b.classList.toggle("active", b.getAttribute("data-tab") === state.tab));
    ["er", "tables", "audit", "views", "diff"].forEach(id => {
      document.getElementById("pane-" + id).classList.toggle("hidden", state.tab !== id);
    });
  }
  document.querySelectorAll(".tab").forEach(b => b.addEventListener("click", () => {
    state.tab = b.getAttribute("data-tab");
    syncTabs();
  }));

  // ER diagram (pure SVG)
  function renderER() {
    const wrap = document.getElementById("er-container");
    wrap.textContent = "";
    const clearBtn = document.getElementById("btn-clear-er");
    clearBtn.classList.toggle("hidden", !state.selectedTable);
    if (!TABLES.length) {
      wrap.appendChild(el("div", { class: "empty", text: "No user tables found in this database." }));
      return;
    }

    const colW = 240, gapX = 64, gapY = 44, pad = 28, headH = 34, rowH = 19, maxShownCols = 10;
    const perRow = Math.max(1, Math.min(4, Math.ceil(Math.sqrt(TABLES.length))));
    const pos = {};
    let rowHeights = [];
    for (let i = 0; i < TABLES.length; i += perRow) {
      const slice = TABLES.slice(i, i + perRow);
      const maxH = Math.max(...slice.map(t => headH + Math.min(maxShownCols, t.columns.length) * rowH + (t.columns.length > maxShownCols ? 18 : 10)));
      rowHeights.push(maxH);
    }
    let curY = pad;
    for (let r = 0; r < rowHeights.length; r++) {
      const slice = TABLES.slice(r * perRow, (r + 1) * perRow);
      slice.forEach((t, cIdx) => {
        const h = headH + Math.min(maxShownCols, t.columns.length) * rowH + (t.columns.length > maxShownCols ? 18 : 10);
        pos[t.name] = { x: pad + cIdx * (colW + gapX), y: curY, w: colW, h, table: t };
      });
      curY += rowHeights[r] + gapY;
    }
    const svgW = pad * 2 + Math.min(perRow, TABLES.length) * colW + Math.max(0, Math.min(perRow, TABLES.length) - 1) * gapX;
    const svgH = curY;

    const svg = svgEl("svg", { viewBox: "0 0 " + svgW + " " + svgH, width: svgW, height: svgH, class: "er-svg" });
    const defs = svgEl("defs");
    const mk = svgEl("marker", { id: "arrow", viewBox: "0 0 10 10", refX: "9", refY: "5", markerWidth: "6", markerHeight: "6", orient: "auto-start-reverse" });
    const mp = svgEl("path", { d: "M 0 0 L 10 5 L 0 10 z", fill: "currentColor", opacity: "0.7" });
    mk.appendChild(mp);
    defs.appendChild(mk);
    svg.appendChild(defs);

    const edgeLayer = svgEl("g");
    const nodeLayer = svgEl("g");
    svg.appendChild(edgeLayer);
    svg.appendChild(nodeLayer);

    // Case-insensitive lookup because SQLite table names are case-insensitive.
    const posLower = {};
    for (const [k, v] of Object.entries(pos)) posLower[k.toLowerCase()] = v;

    // Draw FK edges
    for (const t of TABLES) {
      const from = pos[t.name];
      if (!from) continue;
      for (const fk of t.foreign_keys || []) {
        const to = pos[fk.table] || posLower[String(fk.table || "").toLowerCase()];
        if (!to) continue;
        const targetName = to.table.name;
        const isActive = state.selectedTable && (state.selectedTable === t.name || state.selectedTable === targetName);
        let d;
        if (t.name === targetName) {
          const sx = from.x + from.w, sy = from.y + headH / 2;
          d = "M " + sx + " " + sy + " C " + (sx + 46) + " " + (sy - 26) + ", " + (sx + 46) + " " + (sy + 42) + ", " + sx + " " + (sy + 18);
        } else {
          const fcx = from.x + from.w / 2, tcx = to.x + to.w / 2;
          const x1 = fcx <= tcx ? from.x + from.w : from.x;
          const x2 = fcx <= tcx ? to.x : to.x + to.w;
          const y1 = from.y + headH / 2 + 6;
          const y2 = to.y + headH / 2 + 6;
          const dx = Math.max(36, Math.abs(x2 - x1) * 0.45);
          const c1x = fcx <= tcx ? x1 + dx : x1 - dx;
          const c2x = fcx <= tcx ? x2 - dx : x2 + dx;
          d = "M " + x1 + " " + y1 + " C " + c1x + " " + y1 + ", " + c2x + " " + y2 + ", " + x2 + " " + y2;
        }
        const path = svgEl("path", { d, class: "er-edge" + (isActive ? " active" : ""), "marker-end": "url(#arrow)" });
        const tip = svgEl("title");
        tip.textContent = t.name + "(" + fk.from_columns.join(", ") + ") → " + fk.table + "(" + fk.to_columns.join(", ") + ")";
        path.appendChild(tip);
        edgeLayer.appendChild(path);
      }
    }

    // Draw nodes
    for (const t of TABLES) {
      const p = pos[t.name];
      const fkSet = new Set();
      (t.foreign_keys || []).forEach(fk => fk.from_columns.forEach(c => fkSet.add(c)));
      const g = svgEl("g", { class: "er-node" + (state.selectedTable === t.name ? " selected" : "") });
      g.appendChild(svgEl("rect", { x: p.x, y: p.y, width: p.w, height: p.h, class: "box" }));
      const hdr = svgEl("rect", { x: p.x + 1, y: p.y + 1, width: p.w - 2, height: headH - 1, rx: 7, class: "head" });
      g.appendChild(hdr);
      const tText = svgEl("text", { x: p.x + 10, y: p.y + 21, class: "tname" });
      tText.textContent = t.name.length > 20 ? t.name.slice(0, 19) + "…" : t.name;
      g.appendChild(tText);
      const rc = svgEl("text", { x: p.x + p.w - 10, y: p.y + 21, "text-anchor": "end", class: "tcount" });
      rc.textContent = t.row_count !== null && t.row_count !== undefined ? t.row_count.toLocaleString() + "r" : "";
      g.appendChild(rc);

      t.columns.slice(0, maxShownCols).forEach((col, i) => {
        const cy = p.y + headH + 14 + i * rowH;
        const prefix = col.pk > 0 ? "PK " : (fkSet.has(col.name) ? "FK " : "");
        const cname = svgEl("text", { x: p.x + 10, y: cy, class: "cname" });
        const full = prefix + col.name;
        cname.textContent = full.length > 22 ? full.slice(0, 21) + "…" : full;
        g.appendChild(cname);
        const ctype = svgEl("text", { x: p.x + p.w - 10, y: cy, "text-anchor": "end", class: "ctype" });
        ctype.textContent = (col.type || "ANY").slice(0, 10);
        g.appendChild(ctype);
      });
      if (t.columns.length > maxShownCols) {
        const more = svgEl("text", { x: p.x + 10, y: p.y + headH + 14 + maxShownCols * rowH, class: "ctype" });
        more.textContent = "+ " + (t.columns.length - maxShownCols) + " more columns";
        g.appendChild(more);
      }

      g.addEventListener("click", () => {
        state.selectedTable = state.selectedTable === t.name ? null : t.name;
        renderER();
      });
      g.addEventListener("dblclick", () => {
        state.selectedTable = t.name;
        state.tab = "tables";
        syncTabs();
        renderTables();
        const card = document.getElementById("tbl-" + encodeURIComponent(t.name));
        if (card) card.scrollIntoView({ behavior: "smooth", block: "start" });
      });
      nodeLayer.appendChild(g);
    }
    wrap.appendChild(svg);
  }
  document.getElementById("btn-clear-er").addEventListener("click", () => { state.selectedTable = null; renderER(); });

  // Tables dictionary
  function renderTables() {
    document.getElementById("cnt-tables").textContent = String(TABLES.length);
    const wrap = document.getElementById("tables-container");
    wrap.textContent = "";
    const q = state.tableSearch.trim().toLowerCase();
    const list = TABLES.filter(t => {
      if (!q) return true;
      if (t.name.toLowerCase().includes(q)) return true;
      return (t.columns || []).some(c => c.name.toLowerCase().includes(q) || (c.type || "").toLowerCase().includes(q));
    });
    if (!list.length) {
      wrap.appendChild(el("div", { class: "panel empty", text: "No tables match your filter." }));
      return;
    }

    for (const t of list) {
      const fkCols = new Set();
      (t.foreign_keys || []).forEach(fk => fk.from_columns.forEach(c => fkCols.add(c)));
      const headBadges = el("div", { class: "badges" });
      if (t.row_count !== null && t.row_count !== undefined) headBadges.appendChild(el("span", { class: "badge", text: t.row_count.toLocaleString() + " rows" }));
      if (t.is_strict) headBadges.appendChild(el("span", { class: "badge strict", text: "STRICT" }));
      if (t.without_rowid) headBadges.appendChild(el("span", { class: "badge", text: "WITHOUT ROWID" }));
      if (t.is_virtual) headBadges.appendChild(el("span", { class: "badge", text: "VIRTUAL" }));

      const card = el("div", { id: "tbl-" + encodeURIComponent(t.name), class: "tbl-card" + (state.selectedTable === t.name ? " highlight" : "") });
      card.appendChild(el("div", { class: "tbl-head" }, [
        el("span", { class: "tbl-name", text: t.name }),
        headBadges,
      ]));

      const tbody = el("tbody");
      for (const c of t.columns || []) {
        const flags = el("div", { class: "badges" });
        if (c.pk > 0) flags.appendChild(el("span", { class: "badge pk", text: "PK" + (c.pk > 1 ? " " + c.pk : "") }));
        if (fkCols.has(c.name)) flags.appendChild(el("span", { class: "badge fk", text: "FK" }));
        if (c.notnull) flags.appendChild(el("span", { class: "badge", text: "NOT NULL" }));
        tbody.appendChild(el("tr", null, [
          el("td", { style: "font-family:var(--mono);font-weight:600;", text: c.name }),
          el("td", { style: "font-family:var(--mono);color:var(--muted);", text: c.type || "ANY" }),
          el("td", null, [flags]),
          el("td", { style: "font-family:var(--mono);font-size:12px;color:var(--muted);", text: c.default === null ? "—" : c.default }),
        ]));
      }
      const colTable = el("table", null, [
        el("thead", null, [el("tr", null, [
          el("th", { text: "Column" }), el("th", { text: "Type" }), el("th", { text: "Constraints" }), el("th", { text: "Default" }),
        ])]),
        tbody,
      ]);
      card.appendChild(el("div", { style: "overflow-x:auto;" }, [colTable]));

      if ((t.indexes || []).length) {
        const sec = el("div", { class: "sub-section" }, [el("div", { class: "sub-title", text: "Indexes" })]);
        for (const idx of t.indexes) {
          sec.appendChild(el("div", { style: "margin-bottom:4px;font-family:var(--mono);font-size:12px;" }, [
            idx.unique ? el("span", { class: "badge uniq", style: "margin-right:6px;", text: "UNIQUE" }) : null,
            idx.partial ? el("span", { class: "badge", style: "margin-right:6px;", text: "PARTIAL" }) : null,
            el("span", { text: idx.name + " (" + idx.columns.join(", ") + ")" }),
          ]));
        }
        card.appendChild(sec);
      }

      if ((t.foreign_keys || []).length) {
        const sec = el("div", { class: "sub-section" }, [el("div", { class: "sub-title", text: "Foreign Keys" })]);
        for (const fk of t.foreign_keys) {
          sec.appendChild(el("div", {
            style: "margin-bottom:4px;font-family:var(--mono);font-size:12px;",
            text: "(" + fk.from_columns.join(", ") + ") → " + fk.table + "(" + fk.to_columns.join(", ") + ")  [ON UPDATE " + fk.on_update + " · ON DELETE " + fk.on_delete + "]",
          }));
        }
        card.appendChild(sec);
      }

      if (t.sql) {
        const det = el("details", null, [
          el("summary", { text: "Show CREATE TABLE DDL" }),
          el("div", { style: "display:flex;justify-content:flex-end;margin-top:6px;" }, [copyBtn(t.sql, "Copy SQL")]),
          el("pre", { class: "sql", text: t.sql }),
        ]);
        card.appendChild(el("div", { class: "sub-section" }, [det]));
      }
      wrap.appendChild(card);
    }
  }

  // Health Audit
  function renderAudit() {
    const findings = AUDIT.findings || [];
    document.getElementById("cnt-audit").textContent = String(findings.length);
    const bar = document.getElementById("audit-filters");
    bar.textContent = "";
    for (const sev of ["all", "high", "medium", "low"]) {
      const cnt = sev === "all" ? findings.length : (AUDIT.counts[sev] || 0);
      bar.appendChild(el("button", {
        class: "btn" + (state.auditSev === sev ? " active" : ""),
        type: "button",
        text: sev.toUpperCase() + " (" + cnt + ")",
        onclick: () => { state.auditSev = sev; renderAudit(); },
      }));
    }
    const wrap = document.getElementById("audit-container");
    wrap.textContent = "";
    const filtered = state.auditSev === "all" ? findings : findings.filter(f => f.severity === state.auditSev);
    if (!filtered.length) {
      wrap.appendChild(el("div", { class: "panel empty", text: "No findings in this severity category." }));
      return;
    }
    for (const f of filtered) {
      const card = el("div", { class: "finding" }, [
        el("div", { class: "finding-head" }, [
          el("span", { class: "badge " + f.severity, text: f.severity.toUpperCase() }),
          el("code", { style: "font-weight:700;", text: f.code }),
          el("code", { style: "color:var(--muted);", text: f.target }),
        ]),
        el("div", { text: f.message }),
      ]);
      if (f.fix) {
        card.appendChild(el("div", { class: "fix-box" }, [
          el("span", { text: f.fix }),
          copyBtn(f.fix, "Copy fix"),
        ]));
      }
      wrap.appendChild(card);
    }
  }

  // Views & Triggers
  function renderViews() {
    const views = Object.entries(SCHEMA.views || {});
    const trigs = Object.entries(SCHEMA.triggers || {});
    const total = views.length + trigs.length;
    const btn = document.getElementById("tab-views-btn");
    if (!total) { btn.classList.add("hidden"); return; }
    btn.classList.remove("hidden");
    document.getElementById("cnt-views").textContent = String(total);
    const wrap = document.getElementById("views-container");
    wrap.textContent = "";
    for (const [name, sql] of views) {
      wrap.appendChild(el("div", { class: "panel" }, [
        el("div", { class: "badges", style: "margin-bottom:6px;" }, [
          el("span", { class: "badge uniq", text: "VIEW" }),
          el("strong", { style: "font-family:var(--mono);", text: name }),
        ]),
        el("pre", { class: "sql", text: sql }),
      ]));
    }
    for (const [name, meta] of trigs) {
      wrap.appendChild(el("div", { class: "panel" }, [
        el("div", { class: "badges", style: "margin-bottom:6px;" }, [
          el("span", { class: "badge fk", text: "TRIGGER" }),
          el("strong", { style: "font-family:var(--mono);", text: name }),
          el("span", { style: "color:var(--muted);font-family:var(--mono);font-size:12px;", text: "on " + meta.table }),
        ]),
        el("pre", { class: "sql", text: meta.sql }),
      ]));
    }
  }

  // Schema Diff
  function renderDiff() {
    const btn = document.getElementById("tab-diff-btn");
    if (!DIFF) { btn.classList.add("hidden"); return; }
    btn.classList.remove("hidden");
    const viewsDiff = DIFF.views || { added: [], dropped: [], modified: [] };
    const trigDiff = DIFF.triggers || { added: [], dropped: [], modified: [] };
    const changeTotal =
      (DIFF.added_tables || []).length +
      (DIFF.dropped_tables || []).length +
      (DIFF.modified_tables || []).length +
      viewsDiff.added.length + viewsDiff.dropped.length + viewsDiff.modified.length +
      trigDiff.added.length + trigDiff.dropped.length + trigDiff.modified.length;
    document.getElementById("cnt-diff").textContent = String(changeTotal);
    const wrap = document.getElementById("diff-container");
    wrap.textContent = "";
    wrap.appendChild(el("div", { class: "panel" }, [
      el("div", { style: "font-family:var(--mono);font-size:12px;color:var(--muted);margin-bottom:8px;", text: DIFF.old + "  →  " + DIFF.new }),
      el("div", { class: "badges" }, [
        el("span", { class: "badge breaking", text: DIFF.breaking_count + " breaking" }),
        el("span", { class: "badge warning", text: DIFF.warning_count + " warning" }),
        el("span", { class: "badge", text: "+" + (DIFF.added_tables || []).length + " tables" }),
        el("span", { class: "badge", text: "-" + (DIFF.dropped_tables || []).length + " tables" }),
        el("span", { class: "badge", text: "~" + (DIFF.modified_tables || []).length + " modified" }),
      ]),
    ]));
    if (!DIFF.has_changes) {
      wrap.appendChild(el("div", { class: "panel empty", text: "No schema differences found." }));
      return;
    }
    for (const r of DIFF.risks || []) {
      wrap.appendChild(el("div", { class: "finding" }, [
        el("div", { class: "finding-head" }, [
          el("span", { class: "badge " + r.level, text: r.level.toUpperCase() }),
          el("code", { style: "font-weight:700;", text: r.target }),
        ]),
        el("div", { text: r.message }),
      ]));
    }
    for (const t of DIFF.added_tables || []) {
      wrap.appendChild(el("div", { class: "finding" }, [
        el("span", { class: "badge safe", style: "margin-right:8px;", text: "+ TABLE" }),
        el("code", { text: t }),
      ]));
    }
    for (const mod of DIFF.modified_tables || []) {
      const box = el("div", { class: "panel" }, [el("div", { class: "tbl-name", style: "margin-bottom:8px;", text: "~ " + mod.table })]);
      const items = [];
      for (const c of mod.added_columns || []) items.push(["+ col " + c.name + " " + (c.type || ""), c.risk]);
      for (const c of mod.dropped_columns || []) items.push(["- col " + c.name + " " + (c.type || ""), "breaking"]);
      for (const c of mod.modified_columns || []) items.push(["~ col " + c.column + ": " + c.changes.join("; "), c.risk]);
      for (const i of mod.added_indexes || []) items.push(["+ index " + i, "safe"]);
      for (const i of mod.dropped_indexes || []) items.push(["- index " + i, "warning"]);
      for (const i of mod.modified_indexes || []) items.push(["~ index " + i.name, "warning"]);
      for (const fk of mod.added_foreign_keys || []) items.push(["+ fk (" + fk.from_columns.join(", ") + ") → " + fk.table + "(" + fk.to_columns.join(", ") + ")", "safe"]);
      for (const fk of mod.dropped_foreign_keys || []) items.push(["- fk (" + fk.from_columns.join(", ") + ") → " + fk.table + "(" + fk.to_columns.join(", ") + ")", "warning"]);
      if (mod.strict_changed) items.push(["~ STRICT: " + mod.strict_changed.before + " → " + mod.strict_changed.after, "safe"]);
      if (mod.without_rowid_changed) items.push(["~ WITHOUT ROWID: " + mod.without_rowid_changed.before + " → " + mod.without_rowid_changed.after, "warning"]);
      for (const [text, risk] of items) {
        box.appendChild(el("div", { style: "font-family:var(--mono);font-size:12px;margin-bottom:4px;display:flex;gap:8px;align-items:center;" }, [
          el("span", { class: "badge " + risk, text: risk.toUpperCase() }),
          el("span", { text }),
        ]));
      }
      wrap.appendChild(box);
    }
    for (const [label, sec] of [["VIEW", viewsDiff], ["TRIGGER", trigDiff]]) {
      const entries = [];
      for (const n of sec.added || []) entries.push(["+ " + label + " " + n, "safe"]);
      for (const n of sec.dropped || []) entries.push(["- " + label + " " + n, "warning"]);
      for (const n of sec.modified || []) entries.push(["~ " + label + " " + n, "warning"]);
      if (entries.length) {
        const box = el("div", { class: "panel" }, [el("div", { class: "tbl-name", style: "margin-bottom:8px;", text: label + "S" })]);
        for (const [text, risk] of entries) {
          box.appendChild(el("div", { style: "font-family:var(--mono);font-size:12px;margin-bottom:4px;display:flex;gap:8px;align-items:center;" }, [
            el("span", { class: "badge " + risk, text: risk.toUpperCase() }),
            el("span", { text }),
          ]));
        }
        wrap.appendChild(box);
      }
    }
  }

  document.getElementById("table-search").addEventListener("input", e => {
    state.tableSearch = e.target.value;
    renderTables();
  });
  document.addEventListener("keydown", e => {
    const tag = (e.target && e.target.tagName) || "";
    if (e.key === "/" && tag !== "INPUT" && tag !== "TEXTAREA") {
      e.preventDefault();
      state.tab = "tables";
      syncTabs();
      document.getElementById("table-search").focus();
    }
  });

  renderER();
  renderTables();
  renderAudit();
  renderViews();
  renderDiff();
})();
</script>
</body>
</html>
"""
