import sqlite3
import unittest
from datetime import datetime, timezone

from agents.content.critic import enrich
from agents.content.report import markdown
from infrastructure.database import SCHEMA
from infrastructure.repositories import Store
from services.research.evidence import conflicts, index_sources
from services.research.extract import extract
from tests.unit.test_quality import QUOTE, URL, example
from tools.knowledge import search


class ResearchReview(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA.read_text("utf8"))

    def test_metadata(self):
        meta = {}
        extract(
            "text/html",
            '<meta name="author" content="Ana"><meta property="article:modified_time" content="2025-01-01"><meta property="article:published_time" content="2024-02-30"><meta name="citation_publication_date" content="2024/02/29">',
            "",
            meta,
        )
        self.assertEqual(meta, dict(author="Ana", published="2024-02-29"))
        row = dict(example()["sources"][0], title="A", **meta)
        Store.save_sources(self.db, "a", [row], refresh=True)
        Store.save_sources(self.db, "a", [dict(row, author="Other")], refresh=True)
        self.assertEqual(
            self.db.execute("select author,published from source_details").fetchone(), ("Ana", "2024-02-29")
        )

    def test_report(self):
        brief = example()
        brief["scenes"][0]["narration"] += " Ví dụ khác."
        brief["sources"][0].update(author="Ana", published="2025-01-01")
        other = "https://another.org"
        brief["sources"].append(dict(brief["sources"][0], url=other, excerpt=QUOTE + " More."))
        brief["facts"].append(dict(url=other, quote=QUOTE))
        brief["scenes"][0]["citations"].append(other)
        output = markdown(enrich(brief), "a", 1)
        for label in ("Khớp nguyên văn #1", "Chưa xác minh câu này", "trùng tác giả", "2025-01-01"):
            self.assertIn(label, output)

    def test_cross_language(self):
        idx, _ = index_sources({URL: "Acme revenue increased 20% in 2025."})
        self.assertEqual(
            conflicts("Acme doanh thu giảm 10% năm 2025.", idx)[URL], ["chiều thay đổi", "số liệu"]
        )

    def test_scope_and_expiration(self):
        for task, day in [("a", "01"), ("a", "02"), ("b", "03")]:
            Store.save_sources(
                self.db,
                task,
                [
                    dict(
                        url=URL + day,
                        fetched=f"2026-01-{day}T00:00:00+00:00",
                        title="A",
                        excerpt=day,
                        status="OK",
                    )
                ],
            )

        def score(payload, frames):
            self.assertEqual(payload["narration"], ["test", "02"])
            return [0.7]

        result = search(self.db, "a", "test", clock=datetime(2026, 1, 31, tzinfo=timezone.utc), scorer=score)
        self.assertEqual(result[0]["url"], URL + "02")

    def test_semantic_review_is_advisory(self):
        from services.research.semantic import suggest

        brief = example()
        quote = "Revenue at Acme increased by 20%."
        brief["sources"][0]["excerpt"] = quote
        brief["facts"][0]["quote"] = quote
        brief["scenes"][0]["narration"] = "Tại Acme doanh thu giảm 10%."
        result = enrich(brief)
        claim = result["quality"]["claims"][0]
        suggest(result, lambda payload, frames: [[0.9]])
        self.assertEqual(claim["status"], "CHECK_MEANING")
        self.assertEqual(claim["compare"], ["chiều thay đổi", "số liệu"])
        self.assertIn("Gợi ý đọc trích dẫn #1", markdown(result, "A", 1))

    def test_bad_matrix_and_low_score(self):
        from services.research.semantic import suggest

        brief = example()
        brief["scenes"][0]["narration"] = "Another sentence."
        for matrix, status in [([[0.81]], "RANKED"), ([[float("nan")]], "UNAVAILABLE"), ([], "UNAVAILABLE")]:
            result = enrich(brief)
            suggest(result, lambda payload, frames: matrix)
            self.assertEqual(result["quality"]["semantic_review"], status)
            self.assertNotIn("suggested_quote", result["quality"]["claims"][0])

    def test_provenance(self):
        from services.research.evidence import shared_origins

        text = " ".join(str(i) for i in range(25))
        notes = {"a": [], "b": []}
        rows = [dict(url=u, excerpt=text + u, published="2026-01-02", fetched="2026-01-01") for u in notes]
        shared_origins(rows, set(notes), notes)
        for signals in notes.values():
            self.assertIn("gần trùng", str(signals))
            self.assertIn("ngày đăng sau", str(signals))

    def test_margin_and_percent(self):
        from services.research.semantic import suggest

        b = example()
        facts = ["Output rose 15 percent.", "Traffic fell 10 percent."]
        b["sources"][0]["excerpt"] = " ".join(facts)
        b["facts"] = [dict(url=URL, quote=q) for q in facts]
        b["scenes"][0]["narration"] = "Sản lượng tăng 15 phần trăm."
        result = enrich(b)
        claim = result["quality"]["claims"][0]
        suggest(result, lambda payload, frames: [[0.91, 0.84]])
        self.assertEqual(claim["compare"], [])
        suggest(result, lambda payload, frames: [[0.86, 0.84]])
        self.assertNotIn("suggested_quote", claim)

    def test_benchmark_counts(self):
        from tools.benchmark_review import evaluate

        def mock(payload, frames):
            count = payload["split"]
            return [
                [0.99 if i // 3 == j and i % 3 != 2 else 0.4 for j in range(count // 3)] for i in range(count)
            ]

        self.assertEqual(
            evaluate(mock),
            dict(top_match=16, wrong_source=0, missed=0, warnings=8, false_warning=0, unrelated_match=0),
        )
