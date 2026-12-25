import asyncio
import os
import secrets
from contextlib import asynccontextmanager

import discord
from discord import ui
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, Field

load_dotenv()

TOKEN = os.environ.get("DISCORD_TOKEN", "")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "change_me_please")
MOD_CHANNEL_ID = int(os.environ.get("MOD_CHANNEL_ID", "0"))
MEMBER_ROLE_ID = int(os.environ.get("MEMBER_ROLE_ID", "0"))
GUILD_ID = int(os.environ.get("GUILD_ID", "0"))  # optional, for faster lookups

# ---------- Discord Bot ----------
intents = discord.Intents.default()
intents.members = True
intents.message_content = True


class ApplicationModal(ui.Modal, title="Заявка в банду"):
    nickname = ui.TextInput(label="Ник в игре и SteamID", max_length=100)
    age_hours = ui.TextInput(label="Возраст / часы в GMod", max_length=50)
    reason = ui.TextInput(
        label="Почему именно к нам?",
        style=discord.TextStyle.paragraph,
        max_length=600,
    )

    async def on_submit(self, interaction: discord.Interaction):
        mod_channel = interaction.guild.get_channel(MOD_CHANNEL_ID)
        if not mod_channel:
            await interaction.response.send_message(
                "Канал модераторов не найден.", ephemeral=True
            )
            return

        embed = discord.Embed(title="Новая заявка", color=discord.Color.purple())
        embed.add_field(
            name="Игрок",
            value=f"{interaction.user.mention} (`{interaction.user.id}`)",
            inline=False,
        )
        embed.add_field(name="Ник / SteamID", value=self.nickname.value, inline=False)
        embed.add_field(name="Возраст / часы", value=self.age_hours.value, inline=False)
        embed.add_field(name="Причина", value=self.reason.value, inline=False)
        embed.set_footer(text="RIP THE KING · Обычный Дарк РП 3")

        await mod_channel.send(
            embed=embed, view=ModReviewView(applicant_id=interaction.user.id)
        )
        await interaction.response.send_message(
            "Заявка отправлена модераторам.", ephemeral=True
        )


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
                await member.send(
                    f"Твоя заявка в **RIP THE KING** отклонена.\n"
                    f"Причина: {self.reason.value}"
                )
            except discord.Forbidden:
                dm_status = "ЛС закрыты"

        embed = self.review_message.embeds[0]
        embed.color = discord.Color.dark_grey()
        embed.add_field(
            name="Решение",
            value=f"Отклонил {interaction.user.mention} ({dm_status})",
            inline=False,
        )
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
            await interaction.response.send_message(
                "Не найден участник или роль.", ephemeral=True
            )
            return

        await member.add_roles(role, reason=f"Заявку одобрил {interaction.user}")
        try:
            await member.send(
                f"Заявка в **RIP THE KING** принята!\n"
                f"Тебе выдана роль **{role.name}**.\n"
                f"Добро пожаловать в банду."
            )
        except discord.Forbidden:
            pass

        embed = interaction.message.embeds[0]
        embed.color = discord.Color.green()
        embed.add_field(
            name="Решение",
            value=f"Принял {interaction.user.mention}",
            inline=False,
        )
        await interaction.message.edit(embed=embed, view=None)
        await interaction.response.send_message("Роль выдана.", ephemeral=True)

    @ui.button(label="Отклонить", style=discord.ButtonStyle.danger, custom_id="app_reject")
    async def reject(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(
            RejectReasonModal(self.applicant_id, interaction.message)
        )


class ApplyPanelView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(
        label="Подать заявку",
        style=discord.ButtonStyle.primary,
        custom_id="open_app_modal",
    )
    async def open_modal(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(ApplicationModal())


class GangBot(discord.Client):
    def __init__(self):
        super().__init__(intents=intents)
        self.tree = discord.app_commands.CommandTree(self)

    async def setup_hook(self):
        # Persistent views survive bot restarts
        self.add_view(ApplyPanelView())
        self.add_view(ModReviewView(applicant_id=0))  # placeholder, real id in custom_id flow

    async def on_ready(self):
        print(f"[BOT] Logged in as {self.user} (ID: {self.user.id})")
        await self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.watching,
                name="RIP THE KING · Дарк РП 3",
            )
        )

    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return
        # Admin command to post the apply panel
        if message.content.strip() == "!panel" and message.author.guild_permissions.administrator:
            embed = discord.Embed(
                title="RIP THE KING",
                description=(
                    "**Обычный Дарк РП 3**\n\n"
                    "Хочешь в банду? Жми кнопку ниже и заполни заявку.\n"
                    "Модераторы рассмотрят её в ближайшее время."
                ),
                color=discord.Color.purple(),
            )
            embed.set_footer(text="Заявки обрабатываются вручную")
            await message.channel.send(embed=embed, view=ApplyPanelView())
            try:
                await message.delete()
            except discord.Forbidden:
                pass


bot = GangBot()


# ---------- FastAPI (website + web form) ----------
security = HTTPBasic()


def check_admin(credentials: HTTPBasicCredentials = Depends(security)):
    correct = secrets.compare_digest(credentials.password, ADMIN_PASSWORD)
    if not (credentials.username == "admin" and correct):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username


class WebApplication(BaseModel):
    nickname: str = Field(..., min_length=2, max_length=100)
    age_hours: str = Field(..., min_length=1, max_length=50)
    reason: str = Field(..., min_length=5, max_length=600)
    discord_tag: str = Field(..., min_length=2, max_length=40)  # e.g. user#0000 or @user


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not TOKEN:
        print("[WARN] DISCORD_TOKEN not set — bot will not start")
        yield
        return

    bot_task = asyncio.create_task(bot.start(TOKEN))
    print("[API] FastAPI started, Discord bot launching...")
    yield
    await bot.close()
    bot_task.cancel()
    try:
        await bot_task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="RIP THE KING", lifespan=lifespan)

INDEX_HTML = """<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>RIP THE KING · Заявка</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Cinzel:wght@600;700&family=Inter:wght@400;500;600&display=swap" rel="stylesheet" />
  <style>
    :root {
      --bg: #07050c;
      --card: #0f0a18;
      --purple: #a855f7;
      --purple-bright: #c084fc;
      --purple-dim: #6b21a8;
      --red: #ef4444;
      --text: #e9e4f5;
      --muted: #9b8fb8;
      --border: rgba(168, 85, 247, 0.35);
      --glow: 0 0 40px rgba(168, 85, 247, 0.25);
    }

    * { box-sizing: border-box; margin: 0; padding: 0; }

    body {
      min-height: 100vh;
      font-family: 'Inter', system-ui, sans-serif;
      background: var(--bg);
      color: var(--text);
      overflow-x: hidden;
    }

    /* animated background orbs */
    .bg-orbs {
      position: fixed;
      inset: 0;
      pointer-events: none;
      z-index: 0;
      overflow: hidden;
    }
    .orb {
      position: absolute;
      border-radius: 50%;
      filter: blur(80px);
      opacity: 0.35;
      animation: float 18s ease-in-out infinite;
    }
    .orb-1 {
      width: 420px; height: 420px;
      background: radial-gradient(circle, #7c3aed 0%, transparent 70%);
      top: -10%; left: -8%;
    }
    .orb-2 {
      width: 320px; height: 320px;
      background: radial-gradient(circle, #4c1d95 0%, transparent 70%);
      bottom: -5%; right: -5%;
      animation-delay: -6s;
    }
    .orb-3 {
      width: 200px; height: 200px;
      background: radial-gradient(circle, #c026d3 0%, transparent 70%);
      top: 40%; right: 15%;
      animation-delay: -12s;
      opacity: 0.2;
    }
    @keyframes float {
      0%, 100% { transform: translate(0, 0) scale(1); }
      33% { transform: translate(30px, -20px) scale(1.05); }
      66% { transform: translate(-20px, 15px) scale(0.95); }
    }

    .wrap {
      position: relative;
      z-index: 1;
      max-width: 520px;
      margin: 0 auto;
      padding: 48px 20px 64px;
    }

    header {
      text-align: center;
      margin-bottom: 36px;
    }

    .crown {
      font-size: 2.2rem;
      line-height: 1;
      margin-bottom: 8px;
      filter: drop-shadow(0 0 12px rgba(168, 85, 247, 0.6));
    }

    h1 {
      font-family: 'Cinzel', serif;
      font-weight: 700;
      font-size: clamp(1.8rem, 6vw, 2.4rem);
      letter-spacing: 0.06em;
      background: linear-gradient(135deg, #e9d5ff 0%, #a855f7 45%, #c084fc 100%);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
      background-clip: text;
      text-shadow: none;
      filter: drop-shadow(0 0 20px rgba(168, 85, 247, 0.4));
    }

    .subtitle {
      margin-top: 10px;
      font-size: 0.95rem;
      color: var(--red);
      font-weight: 600;
      letter-spacing: 0.12em;
      text-transform: uppercase;
      text-shadow: 0 0 12px rgba(239, 68, 68, 0.5);
    }

    .tagline {
      margin-top: 14px;
      color: var(--muted);
      font-size: 0.9rem;
      line-height: 1.5;
    }

    .card {
      background: linear-gradient(160deg, rgba(20, 12, 32, 0.95) 0%, rgba(12, 8, 20, 0.98) 100%);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 28px 24px;
      box-shadow: var(--glow), 0 8px 32px rgba(0,0,0,0.5);
      backdrop-filter: blur(12px);
    }

    .card h2 {
      font-family: 'Cinzel', serif;
      font-size: 1.15rem;
      font-weight: 600;
      letter-spacing: 0.04em;
      margin-bottom: 22px;
      color: var(--purple-bright);
      text-align: center;
    }

    label {
      display: block;
      font-size: 0.8rem;
      font-weight: 500;
      color: var(--muted);
      margin-bottom: 6px;
      letter-spacing: 0.03em;
    }

    .field { margin-bottom: 18px; }

    input, textarea {
      width: 100%;
      padding: 12px 14px;
      border-radius: 10px;
      border: 1px solid rgba(168, 85, 247, 0.25);
      background: rgba(8, 5, 14, 0.8);
      color: var(--text);
      font-family: inherit;
      font-size: 0.95rem;
      transition: border-color 0.2s, box-shadow 0.2s;
      outline: none;
    }
    input:focus, textarea:focus {
      border-color: var(--purple);
      box-shadow: 0 0 0 3px rgba(168, 85, 247, 0.2);
    }
    textarea { min-height: 110px; resize: vertical; }

    button[type="submit"] {
      width: 100%;
      margin-top: 8px;
      padding: 14px;
      border: none;
      border-radius: 10px;
      font-family: 'Cinzel', serif;
      font-size: 1rem;
      font-weight: 700;
      letter-spacing: 0.08em;
      cursor: pointer;
      color: #fff;
      background: linear-gradient(135deg, #7c3aed 0%, #a855f7 50%, #c026d3 100%);
      box-shadow: 0 4px 24px rgba(168, 85, 247, 0.4);
      transition: transform 0.15s, box-shadow 0.15s, filter 0.15s;
    }
    button[type="submit"]:hover:not(:disabled) {
      transform: translateY(-2px);
      box-shadow: 0 6px 32px rgba(168, 85, 247, 0.55);
      filter: brightness(1.08);
    }
    button[type="submit"]:disabled {
      opacity: 0.6;
      cursor: not-allowed;
    }

    .msg {
      margin-top: 16px;
      padding: 12px 14px;
      border-radius: 10px;
      font-size: 0.9rem;
      text-align: center;
      display: none;
    }
    .msg.ok {
      display: block;
      background: rgba(34, 197, 94, 0.15);
      border: 1px solid rgba(34, 197, 94, 0.4);
      color: #86efac;
    }
    .msg.err {
      display: block;
      background: rgba(239, 68, 68, 0.12);
      border: 1px solid rgba(239, 68, 68, 0.35);
      color: #fca5a5;
    }

    footer {
      margin-top: 28px;
      text-align: center;
      font-size: 0.75rem;
      color: var(--muted);
      opacity: 0.7;
    }

    .divider {
      height: 1px;
      background: linear-gradient(90deg, transparent, var(--border), transparent);
      margin: 20px 0;
    }
  </style>
</head>
<body>
  <div class="bg-orbs">
    <div class="orb orb-1"></div>
    <div class="orb orb-2"></div>
    <div class="orb orb-3"></div>
  </div>

  <div class="wrap">
    <header>
      <div class="crown">♛</div>
      <h1>RIP THE KING</h1>
      <p class="subtitle">Обычный Дарк РП 3</p>
      <p class="tagline">Заполни заявку — модераторы рассмотрят её<br>и напишут тебе в Discord.</p>
    </header>

    <div class="card">
      <h2>Подать заявку</h2>
      <form id="appForm">
        <div class="field">
          <label for="discord_tag">Discord (тег или @ник)</label>
          <input id="discord_tag" name="discord_tag" required maxlength="40"
                 placeholder="например: player#1234 или @player" />
        </div>
        <div class="field">
          <label for="nickname">Ник в игре + SteamID</label>
          <input id="nickname" name="nickname" required maxlength="100"
                 placeholder="Nick · STEAM_0:1:xxxxxxxx" />
        </div>
        <div class="field">
          <label for="age_hours">Возраст / часы в GMod</label>
          <input id="age_hours" name="age_hours" required maxlength="50"
                 placeholder="18 / 400 часов" />
        </div>
        <div class="field">
          <label for="reason">Почему именно к нам?</label>
          <textarea id="reason" name="reason" required maxlength="600"
                    placeholder="Расскажи коротко, зачем хочешь в банду..."></textarea>
        </div>
        <button type="submit" id="submitBtn">ОТПРАВИТЬ ЗАЯВКУ</button>
      </form>
      <div id="msg" class="msg"></div>
    </div>

    <footer>RIP THE KING · Garry's Mod DarkRP</footer>
  </div>

  <script>
    const form = document.getElementById('appForm');
    const msg = document.getElementById('msg');
    const btn = document.getElementById('submitBtn');

    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      msg.className = 'msg';
      msg.textContent = '';
      btn.disabled = true;
      btn.textContent = 'Отправка...';

      const data = {
        discord_tag: form.discord_tag.value.trim(),
        nickname: form.nickname.value.trim(),
        age_hours: form.age_hours.value.trim(),
        reason: form.reason.value.trim(),
      };

      try {
        const res = await fetch('/api/apply', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(data),
        });
        const body = await res.json().catch(() => ({}));
        if (!res.ok) {
          throw new Error(body.detail || 'Ошибка сервера');
        }
        msg.className = 'msg ok';
        msg.textContent = 'Заявка отправлена! Жди ответа в Discord.';
        form.reset();
      } catch (err) {
        msg.className = 'msg err';
        msg.textContent = err.message || 'Не удалось отправить. Попробуй позже.';
      } finally {
        btn.disabled = false;
        btn.textContent = 'ОТПРАВИТЬ ЗАЯВКУ';
      }
    });
  </script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
async def index():
    return HTMLResponse(INDEX_HTML)


@app.post("/api/apply")
async def submit_application(payload: WebApplication):
    if not bot.is_ready():
        raise HTTPException(status_code=503, detail="Бот ещё не готов. Попробуй через минуту.")

    if MOD_CHANNEL_ID == 0:
        raise HTTPException(status_code=500, detail="MOD_CHANNEL_ID не настроен.")

    channel = bot.get_channel(MOD_CHANNEL_ID)
    if channel is None:
        try:
            channel = await bot.fetch_channel(MOD_CHANNEL_ID)
        except Exception:
            raise HTTPException(status_code=500, detail="Канал модераторов не найден.")

    embed = discord.Embed(
        title="Новая заявка (сайт)",
        color=discord.Color.purple(),
    )
    embed.add_field(name="Discord", value=payload.discord_tag, inline=False)
    embed.add_field(name="Ник / SteamID", value=payload.nickname, inline=False)
    embed.add_field(name="Возраст / часы", value=payload.age_hours, inline=False)
    embed.add_field(name="Причина", value=payload.reason, inline=False)
    embed.set_footer(text="RIP THE KING · форма с сайта")

    # Web applications don't have a Discord user id yet — no accept/reject buttons with role grant
    # Moderators handle these manually or match by Discord tag
    await channel.send(embed=embed)

    return {"ok": True, "message": "Заявка отправлена"}


@app.get("/health")
async def health():
    return {
        "bot_ready": bot.is_ready() if TOKEN else False,
        "user": str(bot.user) if bot.is_ready() else None,
    }


# Optional: protected endpoint to post the apply panel into a channel
class PanelRequest(BaseModel):
    channel_id: int


@app.post("/admin/panel")
async def post_panel(req: PanelRequest, _: str = Depends(check_admin)):
    if not bot.is_ready():
        raise HTTPException(503, "Bot not ready")
    channel = bot.get_channel(req.channel_id)
    if not channel:
        channel = await bot.fetch_channel(req.channel_id)
    embed = discord.Embed(
        title="RIP THE KING",
        description=(
            "**Обычный Дарк РП 3**\n\n"
            "Хочешь в банду? Жми кнопку ниже и заполни заявку."
        ),
        color=discord.Color.purple(),
    )
    await channel.send(embed=embed, view=ApplyPanelView())
    return {"ok": True}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="0.0.0.0", port=int(os.environ.get("PORT", "8000")), reload=False)
