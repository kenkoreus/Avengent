from yarl import URL

from avengent.domain import InvalidAction
from avengent.logging import log
from avengent.research import http


async def report(interaction, error):
    if isinstance(error, InvalidAction):
        msg = str(error)
    else:
        log("interaction_failed", error)
        msg = "Có lỗi khi xử lý. Kiểm tra /status trước khi thử lại."
    try:
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)
    except Exception as exc:
        log("error_response_failed", exc)


async def authorized(interaction):
    bot = interaction.client
    if interaction.user.id == bot.admin and interaction.guild_id == bot.guild.id:
        return True
    await interaction.response.send_message("Lệnh này chỉ dành cho Admin.", ephemeral=True)
    return False


async def attachment_text(file):
    if not file:
        return ""
    if (
        not file.filename.lower().endswith((".txt", ".md"))
        or file.size > 16384
        or URL(file.url).raw_host != "cdn.discordapp.com"
        or not file.url.startswith("https://")
    ):
        raise InvalidAction("Chỉ nhận .txt hoặc .md UTF-8 tối đa 16 KiB.")
    try:
        _, kind, text = await http.fetch(file.url, 16384, 0)
        if kind in ("text/plain", "text/markdown") and "\x00" not in text:
            return text
    except Exception:
        pass
    raise InvalidAction("Không thể đọc tệp văn bản.")
