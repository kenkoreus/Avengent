import asyncio

import discord

from agents.content.writer import FIELDS
from core.exceptions import InvalidAction
from core.logging import log
from integrations.discord.interactions import authorized, report


class Revision(discord.ui.Modal, title="Revise script"):
    sections = discord.ui.TextInput(
        label="Sections (comma separated)", max_length=200, placeholder="hook, scenes, facts"
    )
    feedback = discord.ui.TextInput(label="Feedback", style=discord.TextStyle.paragraph, max_length=1200)

    def __init__(self, view):
        super().__init__(timeout=600)
        self.review = view

    async def on_submit(self, interaction):
        if not await authorized(interaction):
            return
        keys = list(dict.fromkeys(k.strip() for k in self.sections.value.split(",")))
        if not set(keys) <= FIELDS.keys() or not self.feedback.value.strip():
            raise InvalidAction("Sections: " + ", ".join(FIELDS))
        await self.review.decide(interaction, "revise", dict(sections=keys, feedback=self.feedback.value))

    async def on_error(self, interaction, error):
        await report(interaction, error)


class ApprovalView(discord.ui.View):
    def __init__(self, task_id, version):
        super().__init__(timeout=None)
        self.task_id, self.version = task_id, version
        for label, style in [
            ("Approve", discord.ButtonStyle.success),
            ("Revise", discord.ButtonStyle.secondary),
            ("Reject", discord.ButtonStyle.danger),
        ]:
            action = label.lower()
            button = discord.ui.Button(
                label=label, style=style, custom_id=f"avengent:{action}:{task_id}:{version}"
            )
            button.callback = self.callback_for(action)
            self.add_item(button)

    def callback_for(self, action):
        async def perform(interaction):
            if not await authorized(interaction):
                return
            if (
                action == "revise"
                and interaction.client.settings
                and await asyncio.to_thread(interaction.client.store.job_info, self.task_id)
            ):
                await interaction.response.send_modal(Revision(self))
                return
            await self.decide(interaction, action)

        return perform

    async def decide(self, interaction, action, feedback=None):
        await interaction.response.defer()
        settings = interaction.client.settings
        limits = (settings.maximum, settings.daily) if settings and feedback else None
        status = await asyncio.to_thread(
            interaction.client.store.decide,
            self.task_id,
            self.version,
            interaction.user.id,
            action,
            feedback,
            limits,
            voice=interaction.client.projects is not None,
        )
        for item in self.children:
            item.disabled = True
        try:
            await interaction.edit_original_response(view=self)
        except Exception as exc:
            log("disable_failed", exc, task=self.task_id)
        self.stop()
        msg = f"✅ {self.task_id}: {status}."
        if action == "approve":
            msg += (
                " Đã xếp hàng tạo giọng Xuân Vĩnh."
                if interaction.client.projects is not None
                else " Chưa có video nào được sản xuất/upload."
            )
        await interaction.followup.send(msg)

    async def on_error(self, interaction, error, item):
        await report(interaction, error)
