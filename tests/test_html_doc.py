"""Tests for sqlitevet.html_doc."""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from _fixtures import build_hostile_db, build_v1_db, build_v2_db
from sqlitevet.html_doc import render_html_doc, safe_json_for_script

_PAYLOAD_RE = re.compile(
    r'<script id="sqlitevet-data" type="application/json">(.*?)</script>',
    re.DOTALL,
)
_URL_RE = re.compile(r'https?://[^\s"\'<>)]+|//[^\s"\'<>)]+')


def _extract_payload(html_text: str) -> dict:
    match = _PAYLOAD_RE.search(html_text)
    if not match:
        raise AssertionError("Embedded sqlitevet-data JSON script not found")
    return json.loads(match.group(1))


class TestHtmlDoc(unittest.TestCase):
    def test_safe_json_for_script_escapes_script_and_line_separators(self) -> None:
        data = {
            "close": "</script><script>alert(1)</script>",
            "amp": "a&b",
            "sep": "line\u2028para\u2029end",
        }
        encoded = safe_json_for_script(data)
        self.assertNotIn("</script>", encoded.lower())
        self.assertNotIn("<", encoded)
        self.assertNotIn(">", encoded)
        self.assertNotIn("&", encoded)
        self.assertNotIn("\u2028", encoded)
        self.assertNotIn("\u2029", encoded)
        self.assertIn("\\u2028", encoded)
        self.assertIn("\\u2029", encoded)
        self.assertEqual(json.loads(encoded), data)

    def test_rendered_html_has_no_external_urls_and_valid_payload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            v1 = build_v1_db(Path(tmp) / "v1.db")
            v2 = build_v2_db(Path(tmp) / "v2.db")

            html_no_diff = render_html_doc(str(v2), title="Demo DB")
            payload = _extract_payload(html_no_diff)
            self.assertEqual(payload["title"], "Demo DB")
            self.assertIn("generated_at", payload)
            self.assertIn("version", payload)
            self.assertIn("schema", payload)
            self.assertIn("audit", payload)
            self.assertIsNone(payload["diff"])

            # Strip out inline SVG namespace before checking for any external URLs.
            urls = [
                u for u in _URL_RE.findall(html_no_diff)
                if u != "http://www.w3.org/2000/svg"
            ]
            # Ignore JS single-line comment markers like "// Header" (match only URLs after host chars).
            external = [
                u for u in urls
                if u.startswith("http://") or u.startswith("https://") or re.match(r"^//[A-Za-z0-9]", u)
            ]
            self.assertEqual(external, [], f"Unexpected external URLs: {external}")

            html_with_diff = render_html_doc(str(v2), diff_old_path=str(v1), title="With Diff")
            payload_diff = _extract_payload(html_with_diff)
            self.assertIsNotNone(payload_diff["diff"])
            self.assertTrue(payload_diff["diff"]["has_changes"])
            self.assertEqual(payload_diff["diff"]["added_tables"], ["invoices"])
            self.assertEqual(payload_diff["diff"]["dropped_tables"], ["obsolete"])

    def test_xss_safety_with_hostile_schema_strings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = build_hostile_db(Path(tmp) / "hostile.db")
            hostile_title = '</title></script><script>alert("title")</script>&"'
            html_out = render_html_doc(str(db), title=hostile_title)

            # Title tag must be HTML-escaped.
            self.assertIn("&lt;/title&gt;&lt;/script&gt;", html_out)

            # Exactly two <script> tags exist in the whole document (data JSON + app JS).
            self.assertEqual(len(re.findall(r"<script\b", html_out, re.IGNORECASE)), 2)
            self.assertEqual(len(re.findall(r"</script>", html_out, re.IGNORECASE)), 2)
            self.assertNotIn("<img src=x", html_out)
            self.assertNotIn("<svg onload=", html_out)

            # Embedded JSON must still round-trip every hostile identifier accurately.
            payload = _extract_payload(html_out)
            self.assertEqual(payload["title"], hostile_title)
            table_names = [t["name"] for t in payload["schema"]["tables"]]
            self.assertIn("</script><img src=x onerror=alert(1)>", table_names)

    def test_title_with_payload_placeholder_is_not_expanded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = build_v1_db(Path(tmp) / "placeholder.db")
            tricky_title = "Report __PAYLOAD_JSON__ Summary"
            html_out = render_html_doc(str(db), title=tricky_title)
            title_match = re.search(r"<title>(.*?)</title>", html_out, re.DOTALL)
            self.assertIsNotNone(title_match)
            self.assertEqual(title_match.group(1), f"sqlitevet — {tricky_title}")
            self.assertEqual(_extract_payload(html_out)["title"], tricky_title)


if __name__ == "__main__":
    unittest.main()
