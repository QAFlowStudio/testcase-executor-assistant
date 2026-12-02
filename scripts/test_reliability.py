"""Tests for crash-safe persistence helpers."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from reliability import atomic_write_text
from execution_records import write_json


class AtomicWriteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_creates_parent_and_writes_utf8(self):
        target = self.root / "nested" / "events.jsonl"
        atomic_write_text(target, "第一行\n第二行\n")
        self.assertEqual(target.read_text(encoding="utf-8"), "第一行\n第二行\n")

    def test_replaces_existing_file_without_changing_permissions(self):
        target = self.root / "result.json"
        target.write_text("old", encoding="utf-8")
        if os.name != "nt":
            target.chmod(0o640)
        atomic_write_text(target, "new")
        self.assertEqual(target.read_text(encoding="utf-8"), "new")
        if os.name != "nt":
            self.assertEqual(target.stat().st_mode & 0o777, 0o640)

    def test_failed_replace_keeps_original_and_cleans_temporary_file(self):
        target = self.root / "events.jsonl"
        target.write_text("original\n", encoding="utf-8")
        with patch("reliability.os.replace", side_effect=OSError("synthetic replace failure")):
            with self.assertRaisesRegex(OSError, "synthetic replace failure"):
                atomic_write_text(target, "replacement\n")
        self.assertEqual(target.read_text(encoding="utf-8"), "original\n")
        self.assertEqual(list(self.root.glob(".events.jsonl.*.tmp")), [])

    def test_execution_json_uses_atomic_writer(self):
        target = self.root / "manifest.json"
        with patch("execution_records.atomic_write_text", wraps=atomic_write_text) as writer:
            write_json(target, {"run_id": "atomic-json"})
        writer.assert_called_once()
        self.assertIn('"run_id": "atomic-json"', target.read_text(encoding="utf-8"))

    def test_failed_write_preserves_existing_json_artifact(self):
        target = self.root / "report.json"
        target.write_text('{"state":"old"}\\n', encoding="utf-8")
        with patch("reliability.os.replace", side_effect=OSError("disk unavailable")):
            with self.assertRaisesRegex(OSError, "disk unavailable"):
                write_json(target, {"state": "new"})
        self.assertEqual(target.read_text(encoding="utf-8"), '{"state":"old"}\\n')

    def test_empty_content_is_a_valid_atomic_replacement(self):
        target = self.root / "empty.txt"
        atomic_write_text(target, "")
        self.assertEqual(target.read_bytes(), b"")


if __name__ == "__main__":
    unittest.main()
