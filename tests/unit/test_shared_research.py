import unittest
from unittest.mock import AsyncMock, patch

from agents.content.fact_checker import verify_sources
from core.exceptions import ValidationError
from services.research.citations import check_links, match_quotes
from services.research.sources import collect_sources

URL = "https://example.org/report"
QUOTE = "This example illustrates a shared research service for two workflows."


class SharedResearchTests(unittest.IsolatedAsyncioTestCase):
    @patch("services.research.http.fetch", new_callable=AsyncMock)
    async def test_report_and_video_can_use_the_same_evidence(self, fetch):
        fetch.return_value = URL, "text/plain", QUOTE
        rows, status = await collect_sources(topic="shared research", language="en", urls=[URL, URL])
        fetch.assert_awaited_once_with(URL)
        self.assertEqual(status, "DISABLED")
        report = dict(facts=[dict(url=URL, quote=QUOTE)], body=URL)
        cited = match_quotes(rows, report["facts"])
        check_links(report, cited)
        self.assertEqual(cited, {URL})
        video = dict(report, scenes=[dict(citations=[URL])])
        self.assertEqual(verify_sources(dict(sources=rows), video), cited)
        video["scenes"][0]["citations"] = ["https://example.org/other"]
        with self.assertRaises(ValidationError) as error:
            verify_sources(dict(sources=rows), video)
        self.assertEqual(error.exception.path, "$.scenes[0].citations[0]")

    def test_report_rejects_failed_sources_and_unsupported_claims(self):
        for status, quote, rule in [
            ("FAILED", QUOTE, "unknown_source"),
            ("OK", "This sentence was never in the original.", "unsupported_quote"),
        ]:
            with self.assertRaises(ValidationError) as error:
                match_quotes([dict(url=URL, excerpt=QUOTE, status=status)], [dict(url=URL, quote=quote)])
            self.assertEqual(error.exception.rule, rule)
        with self.assertRaisesRegex(ValidationError, "unknown_link"):
            check_links(dict(body=URL), set())
