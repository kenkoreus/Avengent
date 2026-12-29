import os
from unittest.mock import patch

from infrastructure.repositories import Store
from services.research.http import checked, user_agent
from tests.support import PipelineFixture


class Quota(PipelineFixture):
    async def paused(self):
        self.settings.daily = 1
        await self.draft()
        key = await self.draft()
        self.assertEqual(self.db.job_info(key)["reason"], "DAILY_LIMIT")
        return key

    async def test_quota_admin(self):
        key = await self.paused()
        cmd = self.bot.tree.get_command("quota", guild=self.bot.guild)
        await cmd.callback(self.interaction, key.lower())
        text = self.interaction.edit_original_response.await_args.kwargs["content"]
        self.assertIn("1/1", text)
        self.assertIn("<t:", text)
        self.assertIn("0/6", text)
        self.interaction.edit_original_response.reset_mock()
        self.interaction.user.id = 999
        await cmd.callback(self.interaction)
        self.interaction.edit_original_response.assert_not_awaited()

    async def test_rollover(self):
        key = await self.paused()
        self.assertFalse(await self.step())
        old = self.db
        self.db = Store(old.path)
        with patch("infrastructure.repositories.now", return_value="2099-12-31T00:00:00+00:00"):
            self.assertTrue(await self.step())
            self.assertFalse(await self.step())
            self.assertIsNone(old.take(engine=None, settings=self.settings))
            self.assertEqual(self.db.get(key)["script_version"], 1)
            self.assertEqual(self.db.quota(self.settings, key)["used"], 1)
            self.assertEqual(self.db.quota(self.settings, key)["task"], 1)
            self.assertEqual(self.provider._send.await_count, 2)

    async def test_no_replay_other_pauses(self):
        key = await self.paused()
        with self.db.connection(True) as db:
            db.execute("UPDATE jobs SET reason='UNKNOWN' WHERE task_id=?", (key,))
        with patch("infrastructure.repositories.now", return_value="2099-01-01T00:00:00+00:00"):
            self.assertFalse(await self.step())
            self.assertEqual(self.db.get(key)["status"], "PAUSED")

    async def test_task_limit_preserved(self):
        key = await self.paused()
        self.settings.maximum = 1
        with self.db.connection(True) as db:
            db.execute("UPDATE calls SET task_id=?", (key,))
        with patch("infrastructure.repositories.now", return_value="2099-01-01T00:00:00+00:00"):
            self.assertFalse(await self.step())
            self.assertEqual(self.db.job_info(key)["reason"], "TASK_LIMIT")

    def test_contact_scope(self):
        with patch.dict(os.environ, WIKI_CONTACT="test@example.org"):
            self.assertIn("test@example.org", user_agent(checked("https://vi.wikipedia.org/wiki/Test")))
            self.assertNotIn("test@example.org", user_agent(checked("https://wikipedia.org.example.org")))
        with patch.dict(os.environ, WIKI_CONTACT="test@example.org\nX: test"):
            self.assertNotIn("test@example.org", user_agent(checked("https://vi.wikipedia.org")))

    def test_dst(self):
        from infrastructure.quota import window

        for date, hours in [("2026-03-08", 23), ("2026-11-01", 25)]:
            start, end = window(date + "T15:00:00+00:00")
            self.assertEqual((end - start).total_seconds(), hours * 3600)

    async def test_pacific_midnight(self):
        with patch("infrastructure.repositories.now", return_value="2026-12-29T23:59:00+00:00"):
            key = await self.paused()
        with patch("infrastructure.repositories.now", return_value="2026-12-30T07:59:59+00:00"):
            self.assertFalse(await self.step())
            self.assertEqual(self.db.quota(self.settings)["used"], 1)
        with patch("infrastructure.repositories.now", return_value="2026-12-30T08:00:00+00:00"):
            self.assertEqual(self.db.quota(self.settings)["used"], 0)
            self.assertTrue(await self.step())
            self.assertEqual(self.db.get(key)["script_version"], 1)

    async def test_rpm_restart(self):
        self.settings.rpm = 1
        with patch("infrastructure.repositories.now", return_value="2026-01-01T12:00:00+00:00"):
            await self.draft()
            key = await self.draft()
            self.assertEqual(self.db.job_info(key)["reason"], "RPM_LIMIT")
            self.assertEqual(self.db.quota(self.settings, key)["task"], 0)
            self.assertFalse(await self.step())
            self.db = Store(self.db.path)
            self.db.setup()
            self.assertEqual(self.db.quota(self.settings)["rpm"], 1)
            with self.db.connection(True) as db:
                db.execute("UPDATE jobs SET due=0 WHERE task_id=?", (key,))
        with patch("infrastructure.repositories.now", return_value="2026-01-01T12:01:01+00:00"):
            self.assertTrue(await self.step())
            self.assertEqual(self.db.get(key)["script_version"], 1)

    async def test_tpm(self):
        await self.draft()
        self.settings.tpm = self.db.quota(self.settings)["tpm"]
        key = await self.draft()
        self.assertEqual(self.db.job_info(key)["reason"], "TPM_LIMIT")
        self.assertEqual(self.db.quota(self.settings)["used"], 1)
        self.provider._send.assert_awaited_once()

    def test_old_utc_records(self):
        with self.db.connection(True) as db:
            db.execute("INSERT INTO calls(day,status) VALUES('2026-05-01','OK')")
        with patch("infrastructure.repositories.now", return_value="2026-05-02T06:00:00+00:00"):
            self.assertEqual(self.db.quota(self.settings)["used"], 1)
        with patch("infrastructure.repositories.now", return_value="2026-05-02T07:00:00+00:00"):
            self.assertEqual(self.db.quota(self.settings)["used"], 0)
