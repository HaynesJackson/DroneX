"""Focused display-title tests. Archive records are read-only."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/controllers/mavic2pro_patrol"))
import mission_archive as archive


class HistoryTitles(TestCase):
    def setUp(self):
        self.folder = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(archive, "archive_directory", return_value=Path(self.folder)))
        # Naming tests use small records. The existing suite covers schema validation.
        self.enterContext(patch.object(archive, "validate_record"))

    def record(self, i, name, legacy=None):
        run = f"{i:08x}" + "0" * 24
        report = {"run_id": run, "mission_name": name,
                  "display_name": legacy or name or f"Search mission {run[:8]}",
                  "completed_at": f"2026-01-{i:02d}T12:00:00+00:00"}
        archive.record_path(run).write_text(json.dumps({"report": report}), encoding="utf-8")
        return report

    def test_duplicates_and_unnamed_are_numbered_oldest_first(self):
        first = self.record(1, "May Lake")
        second = self.record(2, "May Lake")
        self.record(3, "May Lake")
        self.record(4, "")
        self.record(5, "")
        items, more, skipped = archive.list_reports()
        self.assertEqual([x["display_name"] for x in items],
                         ["Search mission (2)", "Search mission", "May Lake (3)", "May Lake (2)", "May Lake"])
        self.assertFalse(more)
        self.assertEqual(skipped, 0)
        self.assertEqual(archive.display_report(second)["display_name"], "May Lake (2)")
        self.assertEqual(archive.display_report(first)["display_name"], "May Lake")

    def test_pagination_and_newer_record_do_not_renumber_older_records(self):
        reports = [self.record(i, "Trail") for i in range(1, 13)]
        page, more, _ = archive.list_reports()
        self.assertTrue(more)
        self.assertEqual(page[0]["display_name"], "Trail (12)")
        rest, more, _ = archive.list_reports(page[-1])
        self.assertFalse(more)
        self.assertEqual([r["display_name"] for r in rest], ["Trail (2)", "Trail"])
        self.record(13, "Trail")
        self.assertEqual(archive.display_report(reports[1])["display_name"], "Trail (2)")
        self.assertEqual(archive.list_reports()[0][0]["display_name"], "Trail (13)")

    def test_raw_records_and_identity_are_unchanged(self):
        self.record(1, "Trail")
        second = self.record(2, "Trail")
        path = archive.record_path(second["run_id"])
        original = path.read_bytes()
        displayed = archive.display_report(second)
        self.assertEqual(displayed["display_name"], "Trail (2)")
        self.assertEqual(displayed["mission_name"], "Trail")
        self.assertEqual(displayed["run_id"], second["run_id"])
        archive.list_reports()
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(second["display_name"], "Trail")

    def test_literal_suffix_and_legacy_name_and_corrupt_file(self):
        self.record(1, "Trail")
        self.record(2, "Trail (2)")
        self.record(3, "Trail")
        self.record(4, None, legacy="Legacy named search")
        archive.record_path("f" * 32).write_text("invalid JSON")
        page, _, skipped = archive.list_reports()
        self.assertEqual([r["display_name"] for r in page],
                         ["Legacy named search", "Trail (3)", "Trail (2)", "Trail"])
        self.assertEqual(skipped, 1)
