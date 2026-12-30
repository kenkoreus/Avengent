"""Billing guard contract tests. No network or real credentials."""

import json
import os
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from core.config import Settings
from core.exceptions import Pause
from services.llm.gemini import Gemini
from tests.support import response

TEXT = dict(contents=[dict(parts=[dict(text="hello")])], generationConfig=dict(maxOutputTokens=10))
LOOKUP = dict(parent="projects/123/locations/global", name="projects/123/locations/global/keys/mock")
UNLINKED = dict(
    projectId="example-project",
    name="projects/example-project/billingInfo",
    billingEnabled=False,
    billingAccountName="",
)
CREDS = dict(type="authorized_user", refresh_token="dummy", client_id="dummy", client_secret="dummy")


class Guard(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.provider = Gemini(Settings("gemini-3.1-flash-lite", "dummy"))
        self.provider._send = AsyncMock(return_value=("OK", 1, 1))
        self.reserve = AsyncMock()
        self.enterContext(
            patch.dict(
                os.environ, {"APPDATA": str(Path.cwd()), "AVENGENT_PROJECT_ID": "example-project"}, clear=True
            )
        )
        self.read = self.enterContext(
            patch.object(Path, "read_text", autospec=True, return_value=json.dumps(CREDS))
        )
        self.session = Mock()
        self.enterContext(
            patch("services.llm.gemini.aiohttp.ClientSession")
        ).return_value.__aenter__.return_value = self.session
        self.session.post.return_value = response({"access_token": "dummy"})

    async def blocked(self, reason="BILLING_UNVERIFIED"):
        with self.assertRaisesRegex(Pause, "^" + reason + "$"):
            await self.provider.generate(TEXT, before_send=self.reserve)
        self.reserve.assert_not_awaited()
        self.provider._send.assert_not_awaited()

    async def test_fresh_check_each_call(self):
        self.session.get.side_effect = [
            response(LOOKUP),
            response(UNLINKED),
            response(LOOKUP),
            response(dict(UNLINKED, billingEnabled=True)),
        ]
        await self.provider.generate(TEXT)
        self.provider._send.assert_awaited_once()
        self.provider._send.reset_mock()
        await self.blocked("BILLING_BLOCKED")
        self.assertEqual(
            self.session.get.call_args.args[0],
            "https://cloudbilling.googleapis.com/v1/projects/123/billingInfo",
        )
        for call in self.session.get.call_args_list + self.session.post.call_args_list:
            self.assertFalse(call.kwargs["allow_redirects"])

    async def test_closed_account_still_linked(self):
        self.session.get.side_effect = [
            response(LOOKUP),
            response(dict(UNLINKED, billingAccountName="billingAccounts/mock")),
        ]
        await self.blocked("BILLING_BLOCKED")

    async def test_inconclusive_or_wrong_project(self):
        for data in (
            {"serviceTier": "STANDARD"},
            {"billingEnabled": False},
            dict(UNLINKED, billingEnabled=0),
            dict(UNLINKED, billingAccountName=None),
            dict(UNLINKED, billingEnabled="false"),
            dict(UNLINKED, projectId="other", name="projects/other/billingInfo"),
            dict(UNLINKED, name="projects/other/billingInfo"),
        ):
            self.session.get.side_effect = [response(LOOKUP), response(data)]
            await self.blocked()

    async def test_expired_or_denied(self):
        with self.assertLogs() as logs:
            self.session.post.return_value = response({"error": "private"}, 401)
            await self.blocked()
            self.session.post.return_value = response({"access_token": "dummy"})
            self.session.get.side_effect = [response(LOOKUP), response({"error": "private"}, 403)]
            await self.blocked()
            self.session.get.side_effect = TimeoutError("private")
            await self.blocked()
        self.assertNotIn("private", str(logs.output))

    async def test_key_project_mismatch(self):
        for key in ("", "projects/999/locations/global/keys/mock"):
            self.session.get.return_value = response(dict(LOOKUP, name=key))
            await self.blocked()

    async def test_explicit_adc_path(self):
        path = Path.cwd() / "example.json"
        os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(path)
        self.session.get.side_effect = [response(LOOKUP), response(UNLINKED)]
        await self.provider.preflight()
        self.assertEqual(self.read.call_args.args[0], path)
        self.read.return_value = '{"type":"service_account"}'
        await self.blocked()
