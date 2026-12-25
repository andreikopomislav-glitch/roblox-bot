import os
import asyncio
import discord
from discord.ext import commands, tasks
import aiohttp
import io
from PIL import Image, ImageOps, ImageEnhance
import pytesseract
import re
from datetime import datetime, timedelta, timezone

pytesseract.pytesseract.tesseract_cmd = "/usr/bin/tesseract"

TOKEN = os.environ["TOKEN"]

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

# ---------- Настройки каналов команд ----------

# Через сколько после первой команды очищаются сообщения
CLEAR_AFTER = timedelta(hours=5)
# Автоочистка работает только в каналах cmds, cmds-1, cmds-2 и т.д.
CMDS_CHANNEL = re.compile(r"^cmds(-\d+)?$")

# ---------- Настройки наказаний ----------

# Правила с одним наказанием
FIXED_PUNISHMENTS = {
    3: "Blacklist",
    4: "Blacklist",
    7: "1 day mute",
    8: "1 day mute",
    9: "1 day mute",
    10: "Blacklist (server and game)",
    12: "1 hour mute",
}

# Правила, где наказание выбирается кнопкой: (текст на кнопке, наказание)
CHOICE_PUNISHMENTS = {
    1: [("1 hour", "1 hour mute"), ("1 day", "1 day mute"), ("7 days", "7 day mute")],
    2: [("5 сообщений", "1 hour mute"), ("15 сообщений", "1 day mute"), ("30 сообщений", "7 day mute")],
    5: [("1 hour", "1 hour mute"), ("Blacklist", "Blacklist")],
    6: [("1 day", "1 day mute"), ("7 days", "7 day mute")],
    11: [("1 hour", "1 hour mute"), ("1 day", "1 day mute"), ("7 days", "7 day mute"), ("Blacklist", "Blacklist")],
}

REPRIMAND_REASONS = [
    "Inaction",
    "Addressing players informally",
    "Unprofessionalism",
    "Insulting staff",
    "Bad attitude towards staff",
    "Speaking other language than the ticket's language",
    "Insulting players",
    "Bad attitude towards players",
    "Admin abuse",
]


# ---------- Кнопки ----------

class ChoiceButton(discord.ui.Button):
    def __init__(self, label: str, value: str):
        super().__init__(label=label, style=discord.ButtonStyle.primary)
        self.value = value

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.edit_message(content=self.view.make_text(self.value), view=None)
        self.view.stop()


class ChoiceView(discord.ui.View):
    def __init__(self, author_id: int, options, make_text):
        super().__init__(timeout=120)
        self.author_id = author_id
        self.make_text = make_text
        self.message = None
        for label, value in options:
            self.add_item(ChoiceButton(label, value))

    async def interaction_check(self, interaction: discord.Interaction):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Эти кнопки не для тебя.", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        if self.message:
            await self.message.edit(content="Время вышло, введи команду ещё раз.", view=None)


class ActionButton(discord.ui.Button):
    def __init__(self, label: str, value: str, action):
        super().__init__(label=label, style=discord.ButtonStyle.primary)
        self.value = value
        self.action = action

    async def callback(self, interaction: discord.Interaction):
        self.view.stop()
        await self.action(interaction, self.value)


class ButtonsView(discord.ui.View):
    def __init__(self, author_id: int, options, action):
        super().__init__(timeout=120)
        self.author_id = author_id
        self.message = None
        for label, value in options:
            self.add_item(ActionButton(label, value, action))

    async def interaction_check(self, interaction: discord.Interaction):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Эти кнопки не для тебя.", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        if self.message:
            await self.message.edit(content="Время вышло, введи команду ещё раз.", view=None)


# ---------- Вспомогательные функции ----------

async def get_roblox_user(username: str):
    url = "https://users.roblox.com/v1/usernames/users"
    payload = {
        "usernames": [username],
        "excludeBannedUsers": False
    }

    async with aiohttp.ClientSession() as session:
        async with session.post(url, json=payload) as resp:
            if resp.status != 200:
                return None
            data = await resp.json()
            if not data.get("data"):
                return None
            user = data["data"][0]
            return user["id"], user["name"], f"https://www.roblox.com/users/{user['id']}/profile"


def extract_possible_usernames(text: str):
    candidates = set(re.findall(r'[a-zA-Z0-9_]{3,20}', text))

    blacklist = {
        "roblox", "username", "profile", "player", "level", "friends", "join",
        "play", "game", "server", "online", "offline", "avatar", "inventory",
        "settings", "home", "catalog", "create", "messages", "health", "ping",
        "fps", "ms", "kills", "deaths", "score"
    }

    result = []
    seen = set()

    for name in sorted(candidates, key=len, reverse=True):
        lower = name.lower()
        if lower in blacklist or name.isdigit() or lower in seen:
            continue
        if len(set(lower)) <= 2 and len(name) < 7:
            continue
        seen.add(lower)
        result.append(name)

    return result[:15]


def get_image_variants(image: Image.Image):
    variants = []

    # Увеличиваем картинку
    w, h = image.size
    image = image.resize((int(w * 2.5), int(h * 2.5)), Image.LANCZOS)

    gray = image.convert("L")

    contrast = ImageEnhance.Contrast(gray).enhance(3.0)
    variants.append(contrast)

    bw1 = contrast.point(lambda x: 0 if x < 130 else 255, "1").convert("L")
    variants.append(bw1)

    bw2 = gray.point(lambda x: 0 if x < 150 else 255, "1").convert("L")
    variants.append(bw2)

    variants.append(ImageOps.invert(contrast))

    return variants


def run_ocr(img_bytes: bytes):
    original = Image.open(io.BytesIO(img_bytes))
    all_text = ""
    configs = ["--psm 6", "--psm 7", "--psm 11", "--psm 13"]

    for img in get_image_variants(original):
        for config in configs:
            try:
                all_text += " " + pytesseract.image_to_string(img, config=config)
            except Exception:
                continue

    return all_text


def get_msk_time(time_str: str, days: int = 0):
    """Время по МСК: сегодня (days=0) или завтра (days=1)."""
    now_msk = datetime.now(timezone(timedelta(hours=3)))
    try:
        hour, minute = map(int, time_str.split(":"))
        target = now_msk.replace(hour=hour, minute=minute, second=0, microsecond=0)
    except ValueError:
        return None
    return target + timedelta(days=days)


async def ask_day(ctx, time_str: str, make_text):
    today = get_msk_time(time_str)
    if today is None:
        await ctx.reply("Неправильный формат времени. Пример: `16:00`")
        return

    async def on_day(interaction: discord.Interaction, days: str):
        target = get_msk_time(time_str, int(days))
        timestamp = f"<t:{int(target.timestamp())}:F>"
        await interaction.response.defer()
        await interaction.message.delete()
        await interaction.channel.send(make_text(timestamp))

    view = ButtonsView(ctx.author.id, [("Today", "0"), ("Tomorrow", "1")], on_day)
    question = "Which day?"
    # Если это время сегодня уже прошло, кнопка Today недоступна
    if today <= datetime.now(timezone.utc):
        view.children[0].disabled = True
        question += " (this time has already passed today)"
    view.message = await ctx.reply(question, view=view)


# ---------- Автоочистка ----------

def is_command_message(message: discord.Message):
    if message.author.bot or not message.content.startswith("!"):
        return False
    parts = message.content[1:].split()
    return bool(parts) and bot.get_command(parts[0]) is not None


async def has_old_command(channel: discord.TextChannel):
    cutoff = discord.utils.utcnow() - CLEAR_AFTER
    async for message in channel.history(limit=None, before=cutoff, oldest_first=True):
        if not message.pinned and is_command_message(message):
            return True
    return False


async def purge_channel(channel):
    # Закреплённые сообщения остаются
    await channel.purge(limit=None, check=lambda m: not m.pinned)


@tasks.loop(minutes=5)
async def clear_command_channels():
    for guild in bot.guilds:
        for channel in guild.text_channels:
            if not CMDS_CHANNEL.match(channel.name):
                continue
            perms = channel.permissions_for(guild.me)
            if not (perms.view_channel and perms.read_message_history and perms.manage_messages):
                continue
            try:
                if await has_old_command(channel):
                    await purge_channel(channel)
            except discord.HTTPException as e:
                print(f"Не удалось очистить #{channel.name}: {e}")


@clear_command_channels.before_loop
async def before_clear():
    await bot.wait_until_ready()


async def setup_hook():
    clear_command_channels.start()


bot.setup_hook = setup_hook


# ---------- События ----------

@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")
    print("------")


# ---------- Команды ----------

@bot.command(name="cmds")
async def cmds(ctx):
    embed = discord.Embed(title="Список команд бота", color=0x00A2FF)
    embed.add_field(name="!lookup", value="Скриншот + `!lookup` — найти возможные ники", inline=False)
    embed.add_field(name="!banformat ник", value="Выдаёт полный формат бана по нику", inline=False)
    embed.add_field(name="!warning username macro w1", value="Пример: `!warning ник macro w1`", inline=False)
    embed.add_field(name="!mute id правило count", value="Пример: `!mute 123456789012345678 9 1`", inline=False)
    embed.add_field(name="!reprimand id [счет]", value="Выговор, причина выбирается кнопкой", inline=False)
    embed.add_field(name="!reprimand w id", value="Предупреждение", inline=False)
    embed.add_field(name="!demotion", value="Шаблон Demotion", inline=False)
    embed.add_field(name="!tryouts время МСК", value="Шаблон Tryouts с таймстемпом", inline=False)
    embed.add_field(name="!battleroyales время МСК", value="Шаблон Battle Royales с таймстемпом", inline=False)
    embed.add_field(name="!clear", value="Очистить все сообщения в канале", inline=False)
    embed.add_field(name="!cmds", value="Этот список", inline=False)
    await ctx.reply(embed=embed)


class ConfirmClearView(discord.ui.View):
    def __init__(self, author_id: int):
        super().__init__(timeout=30)
        self.author_id = author_id
        self.message = None

    async def interaction_check(self, interaction: discord.Interaction):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Эти кнопки не для тебя.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Да, очистить", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(content="Очищаю...", view=None)
        await purge_channel(interaction.channel)

    @discord.ui.button(label="Отмена", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(content="Отменено.", view=None)

    async def on_timeout(self):
        if self.message:
            await self.message.edit(content="Время вышло, чат не очищен.", view=None)


@bot.command(name="clear")
@commands.guild_only()
@commands.has_permissions(manage_messages=True)
@commands.bot_has_permissions(manage_messages=True, read_message_history=True)
async def clear(ctx):
    view = ConfirmClearView(ctx.author.id)
    view.message = await ctx.reply("Удалить все сообщения в этом канале?", view=view)


@clear.error
async def clear_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.reply("Нужно право «Управлять сообщениями».")
    elif isinstance(error, commands.BotMissingPermissions):
        await ctx.reply("Дай боту права Manage Messages и Read Message History.")
    else:
        raise error


@bot.command(name="mute")
async def mute(ctx, user: discord.User, rule: int, count: int):
    if rule not in range(1, 13):
        await ctx.reply("Правило должно быть от 1 до 12")
        return
    if count not in range(1, 7):
        await ctx.reply("Count должен быть от 1 до 6 (6-й мут = blacklist)")
        return

    def make_text(punishment):
        return (
            f"`Username` - **{discord.utils.escape_markdown(user.name)}**\n"
            f"`Discord` - **{user.id}**\n"
            f"`Reason` - **Breaking Rule Nr {rule}**\n"
            f"`Punishment` - **{punishment}**\n"
            f"`Count` - **{count}/5**"
        )

    # Больше 5 мутов = blacklist (на 5-е правило это может не распространяться)
    if count > 5 and rule not in (5, 10):
        await ctx.reply(make_text("Blacklist"))
        return

    if rule in FIXED_PUNISHMENTS:
        await ctx.reply(make_text(FIXED_PUNISHMENTS[rule]))
        return

    view = ChoiceView(ctx.author.id, CHOICE_PUNISHMENTS[rule], make_text)
    view.message = await ctx.reply(f"Правило {rule}: выбери наказание", view=view)


async def ask_reason(ctx, make_text):
    """Показывает кнопки с причинами и после нажатия отправляет формат."""
    async def on_reason(interaction: discord.Interaction, reason: str):
        await interaction.response.defer()
        await interaction.message.delete()
        # Новое сообщение, чтобы человеку пришло уведомление
        await interaction.channel.send(make_text(reason.lower()))

    view = ButtonsView(ctx.author.id, [(r, r) for r in REPRIMAND_REASONS], on_reason)
    view.message = await ctx.reply("Выбери причину:", view=view)


@bot.group(name="reprimand", invoke_without_command=True)
async def reprimand(ctx, user: discord.User, count: int = None):
    if count is not None and count not in (1, 2, 3):
        await ctx.reply("Счет должен быть `1`, `2` или `3`")
        return

    def make_text(reason, number):
        return f"# REPRIMAND {user.mention}\n> `Reason: {reason}`\n{number}/3"

    if count is not None:
        await ask_reason(ctx, lambda reason: make_text(reason, count))
        return

    # Счет не указан: после причины спрашиваем его кнопками
    async def on_reason(interaction: discord.Interaction, reason: str):
        async def on_count(second: discord.Interaction, number: str):
            await second.response.defer()
            await second.message.delete()
            await second.channel.send(make_text(reason.lower(), number))

        count_view = ButtonsView(ctx.author.id, [(f"{n}/3", n) for n in "123"], on_count)
        count_view.message = interaction.message
        await interaction.response.edit_message(content="Какой это выговор по счету?", view=count_view)

    view = ButtonsView(ctx.author.id, [(r, r) for r in REPRIMAND_REASONS], on_reason)
    view.message = await ctx.reply("Выбери причину:", view=view)


@reprimand.command(name="w")
async def reprimand_warning(ctx, user: discord.User):
    await ask_reason(ctx, lambda reason: f"# WARNING {user.mention}\n> `Reason: {reason}`")


@mute.error
async def mute_error(ctx, error):
    if isinstance(error, (commands.MissingRequiredArgument, commands.BadArgument)):
        await ctx.reply("Использование: `!mute id правило count`\nПример: `!mute 123456789012345678 9 1`")
    else:
        raise error


@reprimand.error
@reprimand_warning.error
async def reprimand_error(ctx, error):
    if isinstance(error, (commands.MissingRequiredArgument, commands.BadArgument)):
        await ctx.reply("Использование: `!reprimand id [счет]` или `!reprimand w id`\nПример: `!reprimand 123456789012345678 1`")
    else:
        raise error


@bot.command(name="demotion")
async def demotion(ctx):
    text = (
        "# DEMOTION\n"
        "> `Reason: max reprimands`\n"
        "> `Old rank:`\n"
        "> `New rank:`"
    )
    await ctx.send(text)


def tryouts_text(timestamp: str):
    return f"""# STAR TRYOUTS AT {timestamp} ⭐

## RULES:
No Full-Black Avatars.
No Package Abusing.
No animations while fighting.
Must have hair on.
DB, Rev.
No knives.
No off-roading.
No Cheating.
Clip everything with performance stats enabled.

Hosters: 

**Note: Those who aren't able to clip or clipping without performance stats enabled will not get qualified for the tryouts finals.**"""


@bot.command(name="tryouts")
async def tryouts(ctx, time: str = None):
    if not time:
        await ctx.reply("Использование: `!tryouts 16:00`")
        return
    await ask_day(ctx, time, tryouts_text)


def battleroyales_text(timestamp: str):
    return f"""# BATTLEROYALES AT {timestamp} ⭐

## RULES:
1. Do not macro around the map.
2. No package abuse.
3. No full-black avatar.
4. Use only Revolver, Double-Barrel, Tactical SG, SMG.
5. Do not eat (heal) while standing in killing zone.
6. Do not hide outside or under the map.
7. No teaming.
8. Do not use exploits such as fly, lock, wallhack etc.
9. No angles / wall shooting.
10. Must hair on.
11. Do not shoot anyone before landed, you will get disqualified for doing such thing.

** We are playing only 2 rounds and the winners will get a star **

Hosters:

Good luck."""


@bot.command(name="battleroyales")
async def battleroyales(ctx, time: str = None):
    if not time:
        await ctx.reply("Использование: `!battleroyales 16:00`")
        return
    await ask_day(ctx, time, battleroyales_text)


@bot.command(name="warning")
async def warning(ctx, username: str = None, warn_type: str = None, count: str = None):
    if not username or not warn_type or not count:
        await ctx.reply("Использование: `!warning ник тип счет`\nПример: `!warning Player123 macro w1`")
        return

    warn_type = warn_type.lower()
    count = count.lower().replace("w", "")

    if warn_type not in ["macro", "package"]:
        await ctx.reply("Тип должен быть `macro` или `package`")
        return
    if count not in ["1", "2", "3"]:
        await ctx.reply("Счет варнинга (какой по счету) должен быть `1`, `2` или `3`")
        return

    result = await get_roblox_user(username)
    if not result:
        await ctx.reply(f"Не нашёл `{username}`")
        return

    user_id, name, profile = result
    violation = f"{'Macro' if warn_type == 'macro' else 'Package'} Abuse W{count}"

    text = f"`Username` - **{name}**\n`User ID` - **{user_id}**\n`Violation` - **{violation}**\n"
    if count == "3":
        text += "`Duration` - **5 days**\n"
    await ctx.reply(text)
    await ctx.send(profile)


@bot.command(name="lookup")
async def lookup(ctx):
    if not ctx.message.attachments:
        await ctx.reply("Прикрепи скриншот + `!lookup`")
        return

    attachment = ctx.message.attachments[0]
    if not attachment.content_type or not attachment.content_type.startswith("image/"):
        await ctx.reply("Это не изображение.")
        return

    img_bytes = await attachment.read()
    # OCR в отдельном потоке, чтобы бот не зависал
    all_text = await asyncio.to_thread(run_ocr, img_bytes)

    if not all_text.strip():
        await ctx.reply("Не удалось прочитать текст.")
        return

    candidates = extract_possible_usernames(all_text)

    if not candidates:
        await ctx.reply("Не нашёл возможных ников.")
        return

    text = "**Возможные ники:**\n" + "\n".join(f"`{name}`" for name in candidates)
    text += "\n\n**Что увидел OCR:**\n```\n" + all_text[:900].strip() + "\n```"
    text += "\n\nЧтобы получить формат — `!banformat ник`"
    await ctx.reply(text)


async def ask(ctx, question: str):
    """Задаёт вопрос и ждёт ответ от автора команды в том же канале."""
    await ctx.reply(question)

    def check(m):
        return m.author == ctx.author and m.channel == ctx.channel and bool(m.content.strip())

    try:
        answer = await bot.wait_for("message", check=check, timeout=60)
    except asyncio.TimeoutError:
        await ctx.send("Время вышло, введи `!banformat` ещё раз.")
        return None

    # Новая команда или слово "отмена" прерывают вопросы
    text = answer.content.strip()
    if text.startswith("!") or text.lower() == "отмена":
        return None
    return text


@bot.command(name="banformat")
async def banformat(ctx, username: str = None):
    if not username:
        await ctx.reply("Использование: `!banformat ник`")
        return

    result = await get_roblox_user(username)
    if not result:
        await ctx.reply(f"Не нашёл `{username}`")
        return

    user_id, name, profile = result

    reason = await ask(ctx, "Какая причина? (например `lock`)")
    if reason is None:
        return
    duration = await ask(ctx, "На сколько дней бан? (например `27`)")
    if duration is None:
        return

    # Число превращается в дни, текст (например permanent) остаётся как есть
    if duration.isdecimal():
        duration = f"{duration} {'day' if int(duration) == 1 else 'days'}"

    text = (
        f"`Username` - **{name}**\n"
        f"`User ID` - **{user_id}**\n"
        f"`Violation` - **{reason}**\n"
        f"`Duration` - **{duration}**"
    )
    await ctx.send(text, allowed_mentions=discord.AllowedMentions.none())
    await ctx.send(profile)


bot.run(TOKEN)
