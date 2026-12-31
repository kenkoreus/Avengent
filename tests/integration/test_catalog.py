import json
import unittest
from io import BytesIO

from agents.production.artifacts import AGENT_ID, record
from core.artifacts import manifest
from infrastructure.artifact_catalog import Catalog, entry
from tests.integration import test_operations_api as base


class CatalogTests(unittest.IsolatedAsyncioTestCase):
    request = base.ApiTests.request

    def setUp(self):
        base.ApiTests.setUp(self)
        self.base = "/v1/agents/" + AGENT_ID + "/artifacts"
        self.folder = self.projects / self.key / "renders/v1/voice-1/abcdef123456"
        self.folder.mkdir(parents=True)
        record(self.folder, self.key, 1, 1, "video", self.folder.name)
        for name in ("video.mp4", "thumbnail.jpg", "voice.srt", "quality.json", "secret.json"):
            (self.folder / name).write_bytes(name.encode())
        voice = self.projects / self.key / "audio/v1"
        voice.mkdir(parents=True)
        record(voice, self.key, 1, 1, "voice", 1)
        (voice / "narration.wav").write_bytes(b"audio")

    async def refresh(self):
        response = await self.request(self.admin, self.base + "/refresh/" + self.key, post=True)
        self.assertEqual(response.status, 200)
        return json.loads(response.text)["added"]

    async def listing(self, who):
        response = await self.request(who, self.base)
        self.assertEqual(response.status, 200)
        return json.loads(response.text)["items"]

    async def test_version_visibility_and_old_links(self):
        self.assertEqual(await self.refresh(), 6)
        self.assertEqual(await self.refresh(), 0)
        self.assertEqual(await self.listing(self.viewer), [])
        for item in await self.listing(self.admin):
            path = self.base + "/" + item["entry_id"]
            self.assertEqual((await self.request(self.viewer, path + "/share", post=True)).status, 403)
            self.assertEqual((await self.request(self.viewer, path + "/download")).status, 404)
            self.assertEqual((await self.request(self.admin, path + "/share", post=True)).status, 200)
            download = await self.request(self.viewer, path + "/download")
            self.assertEqual(download.status, 200)
            self.assertEqual(download.headers["Cache-Control"], "no-store")
            if item["kind"] == "script":
                self.assertEqual(download.body, b"Private draft")
            self.assertEqual((await self.request(self.admin, path + "/revoke", post=True)).status, 200)
            self.assertEqual((await self.request(self.viewer, path + "/download")).status, 404)
        self.assertEqual(await self.listing(self.viewer), [])
        self.assertEqual(self.db.get(self.key)["status"], "WAITING_SCRIPT_APPROVAL")

    async def test_replacement_cannot_inherit_access(self):
        await self.refresh()
        old = next(i for i in await self.listing(self.admin) if i["kind"] == "video")
        path = self.base + "/" + old["entry_id"]
        await self.request(self.admin, path + "/share", post=True)
        (self.folder / "video.mp4").write_bytes(b"replaced!")
        self.assertEqual((await self.request(self.viewer, path + "/download")).status, 404)
        self.assertEqual(await self.refresh(), 1)
        visible = await self.listing(self.viewer)
        self.assertEqual([i["entry_id"] for i in visible], [old["entry_id"]])
        self.assertNotIn("location", visible[0])

    async def test_script_revision_is_private(self):
        await self.refresh()
        old = next(i for i in await self.listing(self.admin) if i["kind"] == "script")
        path = self.base + "/" + old["entry_id"]
        await self.request(self.admin, path + "/share", post=True)
        self.db.decide(self.key, 1, 123, "revise")
        self.db.submit(self.key, 123, "v2", 321)
        self.assertEqual(await self.refresh(), 1)
        self.assertEqual((await self.request(self.viewer, path + "/download")).body, b"Private draft")
        self.assertEqual([i["version"] for i in await self.listing(self.viewer)], ["1"])

    async def test_scope_and_wrong_manifest(self):
        marker = self.folder / "artifact.json"
        data = json.loads(marker.read_text())
        data["agent_id"] = "other"
        marker.write_text(json.dumps(data))
        self.assertEqual(await self.refresh(), 2)
        catalog = Catalog(self.db)
        foreign = entry(
            manifest(agent_id="other", task_id=self.key, kind="script", version="1", run_key="script-1"),
            "",
            BytesIO(b"other"),
        )
        catalog.index([foreign])
        key = foreign["entry_id"]
        catalog.visibility("other", key, 1, True)
        self.assertEqual(await self.listing(self.viewer), [])
        self.assertEqual((await self.request(self.admin, self.base + "/" + key + "/download")).status, 404)
        self.assertEqual(
            (await self.request(self.admin, self.base + "/" + key + "/share", post=True)).status, 404
        )

    async def test_large_download_and_private_files(self):
        (self.folder / "video.mp4").write_bytes(b"x" * 1200000)
        await self.refresh()
        old = next(i for i in await self.listing(self.admin) if i["kind"] == "video")
        path = self.base + "/" + old["entry_id"]
        await self.request(self.admin, path + "/share", post=True)
        result = await self.request(self.viewer, path + "/download")
        self.assertEqual(result.status, 200)
        self.assertEqual(result.content_length, 1200000)
        chunks = [call.args[0] for call in self.http_writer.write.call_args_list]
        self.assertEqual(b"".join(chunks), b"x" * 1200000)
        self.http_writer.write_eof.assert_called_once()

    async def test_migration_and_page_boundary(self):
        self.db.setup_catalog()
        catalog = Catalog(self.db)
        entries = [
            entry(
                manifest(agent_id=AGENT_ID, task_id=self.key, kind="script", version=str(n), run_key=str(n)),
                "",
                BytesIO(b"sample"),
            )
            for n in range(101)
        ]
        self.assertEqual(catalog.index(entries), 101)
        first = catalog.page(AGENT_ID, True)
        self.assertEqual(len(first["items"]), 100)
        self.assertEqual(len(catalog.page(AGENT_ID, True, first["next"])["items"]), 1)
        with self.assertRaises(FileNotFoundError):
            catalog.page(AGENT_ID, False, first["next"])
