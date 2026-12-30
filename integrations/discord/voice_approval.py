"""Persistent controls for approved script audio."""

import asyncio
import re

import discord

from core.exceptions import InvalidAction
from core.logging import log
from integrations.discord.interactions import authorized, report


class VoiceRegenerate(discord.ui.Modal, title="Tạo lại audio"):
    scene = discord.ui.TextInput(
        label="0 mở đầu, 1… số cảnh, trống để tạo lại hết", required=False, max_length=4
    )

    def __init__(self, view):
        super().__init__(timeout=600)
        self.review = view

    async def on_submit(self, interaction):
        if not await authorized(interaction):
            return
        value = self.scene.value.strip()
        if value and not re.fullmatch(r"[0-9]{1,4}", value):
            raise InvalidAction("Nhập số cảnh từ 0 hoặc để trống.")
        await self.review.decide(interaction, "regenerate", int(value) if value else None)

    async def on_error(self, interaction, error):
        await report(interaction, error)


class VoiceApprovalView(discord.ui.View):
    def __init__(self, task, version):
        super().__init__(timeout=None)
        self.task, self.version = task, version
        for label, action, style in [
            ("Duyệt giọng đọc", "approve", discord.ButtonStyle.success),
            ("Tạo lại audio", "regenerate", discord.ButtonStyle.secondary),
            ("Từ chối", "reject", discord.ButtonStyle.danger),
        ]:
            button = discord.ui.Button(
                label=label, style=style, custom_id=f"avengent:voice:{action}:{task}:{version}"
            )

            async def callback(interaction, action=action):
                if not await authorized(interaction):
                    return
                if action == "regenerate":
                    await interaction.response.send_modal(VoiceRegenerate(self))
                else:
                    await self.decide(interaction, action)

            button.callback = callback
            self.add_item(button)

    async def decide(self, interaction, action, scene=None):
        await interaction.response.defer(ephemeral=True)
        status = await asyncio.to_thread(
            interaction.client.store.decide_voice, self.task, self.version, interaction.user.id, action, scene
        )
        for child in self.children:
            child.disabled = True
        try:
            await interaction.message.edit(view=self)
        except Exception as exc:
            log("voice_disable_failed", exc, task=self.task, version=self.version)
        await interaction.followup.send(
            f"Đã xếp hàng tạo lại audio v{self.version + 1}."
            if action == "regenerate"
            else f"{self.task}: {status}.",
            ephemeral=True,
        )

    async def on_error(self, interaction, error, item):
        await report(interaction, error)
