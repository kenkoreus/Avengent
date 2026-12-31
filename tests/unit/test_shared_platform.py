import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from agents.production.artifacts import record
from core.config import ROOT
from core.exceptions import ValidationError
from infrastructure.storage import DirectoryMetadata, project_root
from services.editorial import TEXT, array, merge_patch, revision_plan, score_issues, select_fields
from services.media.metrics import blur_summary, motion_stats


class SharedPlatform(unittest.TestCase):
    def test_report_revision(self):
        fields = dict(title=TEXT, paragraphs=array(TEXT), year={"type": "integer"})
        report = dict(title="Tháng 1", paragraphs=["a", "b"], year=2026)
        issues = [dict(code="detail", paragraph=2)] * 2
        score, deductions = score_issues(
            issues, {"detail": 15}, proportional={"detail"}, unit_key="paragraph", unit_count=2
        )
        self.assertEqual(score, 92)
        names, guidance = revision_plan(
            dict(deductions=deductions, issues=issues), {"detail": ("paragraphs", "Explain")}
        )
        self.assertEqual(guidance, ["Explain"])
        selection = select_fields(fields, names)
        self.assertEqual(list(selection), ["paragraphs"])
        selection["paragraphs"]["items"]["description"] = "report"
        self.assertNotIn("description", TEXT)
        updated = merge_patch(fields, report, {"paragraphs": ["a", "expanded"]})
        self.assertEqual(updated["year"], 2026)
        self.assertEqual(report["paragraphs"], ["a", "b"])

    def test_report_schema(self):
        for invalid in ({"name": ""}, {"name": "x", "extra": "y"}, {}):
            with self.assertRaises(ValidationError):
                merge_patch({"name": TEXT}, {}, invalid)

    def test_animation_metrics(self):
        self.assertEqual(motion_stats([0, 0, 0, 5], 25)["longest_static_ms"], 80)
        self.assertEqual(blur_summary(b"lavfi.blur=nan\nlavfi.blur=10")["soft_samples"], 1)

    def test_project_volume(self):
        self.assertEqual(project_root({}), ROOT / "data/projects")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp).resolve()
            self.assertEqual(project_root({"PROJECTS_PATH": str(path)}), path)
            for invalid in ("relative", path / "missing", ROOT, path.anchor):
                with self.assertRaises(ValueError):
                    project_root({"PROJECTS_PATH": str(invalid)})

    def test_write_once_and_adapter(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            args = (folder, "AVG-ABCD1234", 1, 2, "voice", 2)
            record(*args)
            with self.assertRaises(FileExistsError):
                record(*args)
            other = Mock()
            record(*args, storage=other)
            name, payload = other.create.call_args.args
            self.assertEqual((folder / name).read_bytes(), payload)
            self.assertEqual(json.loads(payload)["visibility"], "private")
            for invalid in ("../escape.json", "C:bad.json", "a/b.json", "con.json"):
                with self.assertRaises(ValueError):
                    DirectoryMetadata(folder).create(invalid, b"{}")
