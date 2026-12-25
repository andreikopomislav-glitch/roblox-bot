import os
import discord
from discord.ext import commands
import aiohttp
import io
from PIL import Image
import pytesseract
import re
from datetime import datetime, timedelta, timezone

pytesseract.pytesseract.tesseract_cmd = "/usr/bin/tesseract"

TOKEN = os.environ["TOKEN"]

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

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
            user_id = user["id"]
            name = user["name"]
            profile = f"https://www.roblox.com/users/{user_id}/profile"
            return user_id, name, profile

def extract_possible_usernames(text: str):
    candidates = re.findall(r'\b[a-zA-Z0-9_]{3,20}\b', text)
    
    blacklist = {
        "roblox", "username", "profile", "player", "level", "friends",
        "join", "play", "game", "server", "online", "offline", "avatar",
        "inventory", "settings", "home", "catalog", "create", "messages"
    }
    
    filtered = []
    for c in candidates:
        lower = c.lower()
        if lower not in blacklist and not c.isdigit():
            filtered.append(c)
    
    seen = set()
    result = []
    for name in sorted(filtered, key=len, reverse=True):
        if name.lower() not in seen:
            seen.add(name.lower())
            result.append(name)
    return result[:8]

def get_msk_timestamp(time_str: str):
    """Принимает время в формате ЧЧ:ММ и возвращает Discord timestamp по МСК"""
    try:
        hour, minute = map(int, time_str.split(":"))
    except:
        return None

    # Текущее время в UTC
    now_utc = datetime.now(timezone.utc)
    
    # МСК = UTC+3
    msk_tz = timezone(timedelta(hours=3))
    now_msk = now_utc.astimezone(msk_tz)

    # Создаём время на сегодня в МСК
    target = now_msk.replace(hour=hour, minute=minute, second=0, microsecond=0)

    # Если время уже прошло — берём завтра
    if target <= now_msk:
        target += timedelta(days=1)

    # Переводим в Unix timestamp
    unix = int(target.timestamp())
    return f"<t:{unix}:F>"

@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")
    print("------")

@bot.command(name="cmds")
async def cmds(ctx):
    embed = discord.Embed(title="Список команд бота", color=0x00A2FF)
    embed.add_field(name="!lookup", value="Скриншот + `!lookup` — найти игрока", inline=False)
    embed.add_field(name="!banformat ник", value="Формат бана по нику", inline=False)
    embed.add_field(name="!warning user type of abuse count", value="Пример: `!warning username macro w1` или `package w1`", inline=False)
    embed.add_field(name="!tryouts время МСК", value="Шаблон Tryouts с таймстемпом (МСК)", inline=False)
    embed.add_field(name="!battleroyales время МСК", value="Шаблон Battle Royales с таймстемпом (МСК)", inline=False)
    embed.add_field(name="!cmds", value="Этот список", inline=False)
    await ctx.reply(embed=embed)

@bot.command(name="tryouts")
async def tryouts(ctx, time: str = None):
    if not time:
        await ctx.reply("Использование: `!tryouts 16:00`")
        return

    timestamp = get_msk_timestamp(time)
    if not timestamp:
        await ctx.reply("Неправильный формат времени. Пример: `16:00`")
        return

    text = f"""# STAR TRYOUTS AT {timestamp} ⭐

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

    await ctx.send(text)

@bot.command(name="battleroyales")
async def battleroyales(ctx, time: str = None):
    if not time:
        await ctx.reply("Использование: `!battleroyales 16:00`")
        return

    timestamp = get_msk_timestamp(time)
    if not timestamp:
        await ctx.reply("Неправильный формат времени. Пример: `16:00`")
        return

    text = f"""# BATTLEROYALES AT {timestamp} ⭐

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

    await ctx.send(text)

@bot.command(name="warning")
async def warning(ctx, username: str = None, warn_type: str = None, level: str = None):
    if not username or not warn_type or not level:
        await ctx.reply(
            "Использование:\n`!warning никнейм тип уровень`\n\n"
            "Примеры:\n`!warning Player123 macro 1`\n`!warning Player123 package 3`"
        )
        return

    warn_type = warn_type.lower()
    level = level.lower().replace("w", "")

    if warn_type not in ["macro", "package"]:
        await ctx.reply("Тип должен быть `macro` или `package`")
        return

    if level not in ["1", "2", "3"]:
        await ctx.reply("Уровень должен быть `1`, `2` или `3`")
        return

    result = await get_roblox_user(username)
    if not result:
        await ctx.reply(f"Не нашёл пользователя `{username}`")
        return

    user_id, name, profile = result

    if warn_type == "macro":
        violation = f"Macro Abuse W{level}"
    else:
        violation = f"Package Abuse W{level}"

    text = (
        f"`Username` - **{name}**\n"
        f"`User ID` - **{user_id}**\n"
        f"`Violation` - **{violation}**\n"
    )

    if level == "3":
        text += f"`Duration` - **5 days**\n"

    text += f"\nProfile: {profile}"
    await ctx.reply(text)

@bot.command(name="lookup")
async def lookup(ctx):
    if not ctx.message.attachments:
        await ctx.reply("Please upload a screenshot together with the command `!lookup`")
        return

    attachment = ctx.message.attachments[0]
    if not attachment.content_type or not attachment.content_type.startswith("image/"):
        await ctx.reply("That doesn't look like an image.")
        return

    img_bytes = await attachment.read()
    image = Image.open(io.BytesIO(img_bytes))

    try:
        text = pytesseract.image_to_string(image)
    except Exception as e:
        await ctx.reply(f"OCR failed: `{e}`\nMake sure Tesseract is installed.")
        return

    if not text.strip():
        await ctx.reply("Couldn't read any text from the image.")
        return

    candidates = extract_possible_usernames(text)

    if not candidates:
        await ctx.reply("No possible usernames found in the screenshot.")
        return

    await ctx.reply(f"Found possible usernames: `{', '.join(candidates)}`\nLooking them up...")

    found = []
    for name in candidates:
        result = await get_roblox_user(name)
        if result:
            found.append(result)

    if not found:
        await ctx.reply("None of the detected names matched a real Roblox account.")
        return

    embeds = []
    for user_id, username, profile in found:
        embed = discord.Embed(
            title=f"Found: {username}",
            url=profile,
            color=0x00A2FF
        )
        embed.add_field(name="Profile", value=f"[Click here]({profile})", inline=False)
        embed.add_field(name="User ID", value=str(user_id), inline=True)
        embed.add_field(
            name="Ban Format (copy)",
            value=(
                f"```\n"
                f"`Username` - **{username}**\n"
                f"`User ID` - **{user_id}**\n"
                f"`Violation` - **[violation]**\n"
                f"`Duration` - **[duration]**\n"
                f"```"
            ),
            inline=False
        )
        embeds.append(embed)

    await ctx.reply(embed=embeds[0])
    if len(embeds) > 1:
        for emb in embeds[1:]:
            await ctx.send(embed=emb)

@bot.command(name="banformat")
async def banformat(ctx, username: str = None):
    if not username:
        await ctx.reply("Usage: `!banformat UsernameHere`")
        return

    result = await get_roblox_user(username)
    if not result:
        await ctx.reply(f"Could not find Roblox user `{username}`")
        return

    user_id, name, profile = result

    text = (
        f"`Username` - **{name}**\n"
        f"`User ID` - **{user_id}**\n"
        f"`Violation` - **[violation]**\n"
        f"`Duration` - **[duration]**\n\n"
        f"Profile: {profile}"
    )
    await ctx.reply(text)

bot.run(TOKEN)
