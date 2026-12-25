import os
import discord
from discord.ext import commands
import aiohttp
import io
from PIL import Image, ImageOps, ImageEnhance, ImageFilter
import pytesseract
import re
from datetime import datetime, timedelta, timezone
from itertools import product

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
            return user["id"], user["name"], f"https://www.roblox.com/users/{user['id']}/profile"

def generate_barcode_variants(name: str):
    """Генерирует варианты баркодного ника (i/l/1)"""
    if len(name) < 5:
        return [name]
    
    # Только если имя выглядит как баркод
    if not re.match(r'^[il1IL|]+$', name):
        return [name]
    
    variants = set()
    chars = []
    for c in name.lower():
        if c in "il1|":
            chars.append(["i", "l", "1"])
        else:
            chars.append([c])
    
    # Ограничиваем количество вариантов
    for combo in product(*chars):
        variant = "".join(combo)
        variants.add(variant)
        if len(variants) >= 15:
            break
    
    return list(variants)

def extract_possible_usernames(text: str):
    candidates = set()
    
    # Обычные ники
    for match in re.findall(r'[a-zA-Z0-9_]{3,20}', text):
        candidates.add(match)
    
    # Баркоды
    for match in re.findall(r'[il1IL|]{4,20}', text):
        candidates.add(match)
        for v in generate_barcode_variants(match):
            candidates.add(v)
    
    blacklist = {
        "roblox", "username", "profile", "player", "level", "friends", "join",
        "play", "game", "server", "online", "offline", "avatar", "inventory",
        "settings", "home", "catalog", "create", "messages", "health", "ping",
        "fps", "ms", "kills", "deaths", "score"
    }
    
    result = []
    seen = set()
    
    # Сначала длинные
    for name in sorted(candidates, key=len, reverse=True):
        lower = name.lower()
        if lower in blacklist or name.isdigit() or lower in seen:
            continue
        seen.add(lower)
        result.append(name)
    
    return result[:15]

def get_image_variants(image: Image.Image):
    variants = []
    
    gray = image.convert("L")
    
    # Обычный контраст
    contrast = ImageEnhance.Contrast(gray).enhance(2.8)
    variants.append(contrast)
    
    # Очень жёсткий чёрно-белый порог (хорошо для баркодов)
    threshold = contrast.point(lambda x: 0 if x < 140 else 255, "1")
    variants.append(threshold.convert("L"))
    
    # Инверсия
    inverted = ImageOps.invert(contrast)
    variants.append(inverted)
    
    # Ещё один порог
    threshold2 = gray.point(lambda x: 0 if x < 160 else 255, "1")
    variants.append(threshold2.convert("L"))
    
    return variants

def extract_possible_usernames(text: str):
    candidates = set()
    
    # Обычные ники
    for match in re.findall(r'[a-zA-Z0-9_]{3,20}', text):
        candidates.add(match)
    
    # Баркоды (много i/l/1)
    for match in re.findall(r'[il1IL|]{5,20}', text):
        candidates.add(match)
        for v in generate_barcode_variants(match):
            candidates.add(v)
    
    blacklist = {
        "roblox", "username", "profile", "player", "level", "friends", "join",
        "play", "game", "server", "online", "offline", "avatar", "inventory",
        "settings", "home", "catalog", "create", "messages", "health", "ping",
        "fps", "ms", "kills", "deaths", "score", "edui", "blun"
    }
    
    result = []
    seen = set()
    
    for name in sorted(candidates, key=len, reverse=True):
        lower = name.lower()
        if lower in blacklist or name.isdigit() or lower in seen:
            continue
        # Отсекаем совсем уж мусорные
        if len(set(lower)) <= 2 and len(name) < 8:
            continue
        seen.add(lower)
        result.append(name)
    
    return result[:12]
    
@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")
    print("------")

@bot.command(name="cmds")
async def cmds(ctx):
    embed = discord.Embed(title="Список команд бота", color=0x00A2FF)
    embed.add_field(name="!lookup", value="Скриншот + `!lookup` — найти игрока", inline=False)
    embed.add_field(name="!banformat ник", value="Формат бана по нику", inline=False)
    embed.add_field(name="!warning user type of abuse count", value="Пример: `!warning ник macro 2`", inline=False)
    embed.add_field(name="!tryouts время МСК", value="Шаблон Tryouts с таймстемпом", inline=False)
    embed.add_field(name="!battleroyales время МСК", value="Шаблон Battle Royales с таймстемпом", inline=False)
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

def get_msk_timestamp(time_str: str):
    try:
        hour, minute = map(int, time_str.split(":"))
    except:
        return None
    now_utc = datetime.now(timezone.utc)
    msk_tz = timezone(timedelta(hours=3))
    now_msk = now_utc.astimezone(msk_tz)
    target = now_msk.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now_msk:
        target += timedelta(days=1)
    return f"<t:{int(target.timestamp())}:F>"

@bot.command(name="warning")
async def warning(ctx, username: str = None, warn_type: str = None, level: str = None):
    if not username or not warn_type or not level:
        await ctx.reply("Использование: `!warning ник тип уровень`\nПример: `!warning Player123 macro 2`")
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
        await ctx.reply(f"Не нашёл `{username}`")
        return

    user_id, name, profile = result
    violation = f"{'Macro' if warn_type == 'macro' else 'Package'} Abuse W{level}"

    text = f"`Username` - **{name}**\n`User ID` - **{user_id}**\n`Violation` - **{violation}**\n"
    if level == "3":
        text += "`Duration` - **5 days**\n"
    text += f"\nProfile: {profile}"
    await ctx.reply(text)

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
    original = Image.open(io.BytesIO(img_bytes))

    all_text = ""
    configs = ["--psm 6", "--psm 7", "--psm 11", "--psm 13"]

    for img in get_image_variants(original):
        for config in configs:
            try:
                text = pytesseract.image_to_string(img, config=config)
                all_text += " " + text
            except:
                continue

    if not all_text.strip():
        await ctx.reply("Не удалось прочитать текст.")
        return

    candidates = extract_possible_usernames(all_text)

    if not candidates:
        await ctx.reply("Не нашёл возможных ников.")
        return

    await ctx.reply(f"Кандидаты: `{', '.join(candidates[:10])}`\nИщу...")

    found = []
    checked = set()

    for name in candidates:
        lower = name.lower()
        if lower in checked:
            continue
        checked.add(lower)

        result = await get_roblox_user(name)
        if result:
            found.append(result)

    if not found:
        await ctx.reply("Ни один ник не совпал с реальным аккаунтом.")
        return

    for i, (user_id, username, profile) in enumerate(found):
        embed = discord.Embed(title=f"Found: {username}", url=profile, color=0x00A2FF)
        embed.add_field(name="Profile", value=f"[Click here]({profile})", inline=False)
        embed.add_field(name="User ID", value=str(user_id), inline=True)
        embed.add_field(
            name="Ban Format",
            value=f"```\n`Username` - **{username}**\n`User ID` - **{user_id}**\n`Violation` - **[violation]**\n`Duration` - **[duration]**\n```",
            inline=False
        )
        if i == 0:
            await ctx.reply(embed=embed)
        else:
            await ctx.send(embed=embed)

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
    text = (
        f"`Username` - **{name}**\n"
        f"`User ID` - **{user_id}**\n"
        f"`Violation` - **[violation]**\n"
        f"`Duration` - **[duration]**\n\n"
        f"Profile: {profile}"
    )
    await ctx.reply(text)

bot.run(TOKEN)
