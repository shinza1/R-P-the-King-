import asyncio
import os
import secrets
from contextlib import asynccontextmanager

import discord
from discord import ui
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel

load_dotenv()

TOKEN = os.environ["DISCORD_TOKEN"]
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "change_me_please")
MOD_CHANNEL_ID = int(os.environ.get("MOD_CHANNEL_ID", "123456789012345678"))
MEMBER_ROLE_ID = int(os.environ.get("MEMBER_ROLE_ID", "234567890123456789"))

# ---------- Discord Bot ----------
intents = discord.Intents.default()
intents.members = True


class ApplicationModal(ui.Modal, title="Заявка в банду"):
    nickname = ui.TextInput(label="Ник в игре и SteamID", max_length=100)
    age_hours = ui.TextInput(label="Возраст / часы в GMod", max_length=50)
    reason = ui.TextInput(label="Почему именно к нам?", style=discord.TextStyle.paragraph, max_length=600)

    async def on_submit(self, interaction: discord.Interaction):
        mod_channel = interaction.guild.get_channel(MOD_CHANNEL_ID)
        if not mod_channel:
            await interaction.response.send_message("Канал модераторов не найден.", ephemeral=True)
            return

        embed = discord.Embed(title="Новая заявка", color=discord.Color.red())
        embed.add_field(name="Игрок", value=f"{interaction.user.mention} (`{interaction.user.id}`)", inline=False)
        embed.add_field(name="Ник / SteamID", value=self.nickname.value, inline=False)
        embed.add_field(name="Возраст / часы", value=self.age_hours.value, inline=False)
        embed.add_field(name="Причина", value=self.reason.value, inline=False)

        await mod_channel.send(embed=embed, view=ModReviewView(applicant_id=interaction.user.id))
        await interaction.response.send_message("Заявка отправлена модераторам.", ephemeral=True)


class RejectReasonModal(ui.Modal, title="Причина отказа"):
    reason = ui.TextInput(
        label="Причина (уйдёт игроку в ЛС)",
        style=discord.TextStyle.paragraph,
        required=False,
        default="Не подошли требования банды.",
        max_length=400,
    )

    def __init__(self, applicant_id: int, review_message: discord.Message):
        super().__init__()
        self.applicant_id = applicant_id
        self.review_message = review_message

    async def on_submit(self, interaction: discord.Interaction):
        member = interaction.guild.get_member(self.applicant_id)
        dm_status = "отправлено в ЛС"
        if member:
            try:
                await member.send(f"Твоя заявка отклонена. Причина: {self.reason.value}")
            except discord.Forbidden:
                dm_status = "ЛС закрыты"

        embed = self.review_message.embeds[0]
        embed.color = discord.Color.dark_grey()
        embed.add_field(name="Решение", value=f"Отклонил {interaction.user.mention} ({dm_status})", inline=False)
        await self.review_message.edit(embed=embed, view=None)
        await interaction.response.send_message("Заявка отклонена.", ephemeral=True)


class ModReviewView(ui.View):
    def __init__(self, applicant_id: int):
        super().__init__(timeout=None)
        self.applicant_id = applicant_id

    @ui.button(label="Принять", style=discord.ButtonStyle.success, custom_id="app_accept")
    async def accept(self, interaction: discord.Interaction, button: ui.Button):
        member = interaction.guild.get_member(self.applicant_id)
        role = interaction.guild.get_role(MEMBER_ROLE_ID)
        if not member or not role:
            await interaction.response.send_message("Не найден участник или роль.", ephemeral=True)
            return

        await member.add_roles(role, reason=f"Заявку одобрил {interaction.user}")
        try:
            await member.send(f"Заявка принята! Тебе выдана роль **{role.name}**.")
        except discord.Forbidden:
            pass

        embed = interaction.message.embeds[0]
        embed.color = discord.Color.green()
        embed.add_field(name="Решение", value=f"Принял {interaction.user.mention}", inline=False)
        await interaction.message.edit(embed=embed, view=None)
        await interaction.response.send_message("Роль выдана.", ephemeral=True)

    @ui.button(label="Отклонить", style=discord.ButtonStyle.danger, custom_id="app_reject")
    async def reject(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(RejectReasonModal(self.applicant_id, interaction.message))


class ApplyPanelView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(label="Подать заявку", style=discord.ButtonStyle.primary, custom_id="open_app_modal")
    async def open_modal(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(ApplicationModal())


class GangBot(discord.Client):
    def __init__(self):
        super().__init__(