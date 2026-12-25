import os
import discord
from discord.ext import commands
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
    # Основной поиск
    candidates = re.findall(r'\b[a-zA-Z0-9_]{3,20}\b', text)
    
    # Дополнительно ищем длинные "баркоды" (много i, l, 1)
    barcode_like = re.findall(r'[il1|I]{5,20}', text, re.IGNORECASE)
    candidates.extend(barcode_like)

    blacklist = {
        "roblox", "username", "profile", "player", "level", "friends",
        "join", "play", "game", "server", "online", "offline", "avatar",
        "inventory", "settings", "home", "catalog", "create", "messages",
        "health", "ping", "fps", "ms"
    }
    
    filtered = []
    for c in candidates:
        lower = c.lower()
        if lower in blacklist:
            continue
        if c.isdigit():
            continue
        # Разрешаем даже очень "баркодные" ники
        filtered.append(c)
    
    # Убираем дубликаты, оставляем самые длинные первыми
    seen = set()
    result = []
    for name in sorted(filtered, key=len, reverse=True):
        key = name.lower()
        if key not in seen:
            seen.add(key)
            result.append(name)
    
    return result[:12]  # Берём чуть больше кандидатов

def preprocess_image(image: Image.Image) -> Image.Image:
    """Улучшаем картинку для OCR, особенно для баркодов"""
    # Конвертируем в ч/б
    image = image.convert("L")
    
    # Увеличиваем контраст
    enhancer = ImageEnhance.Contrast(image)
    image = enhancer.enhance(2.0)
    
    # Немного увеличиваем резкость
    enhancer = ImageEnhance.Sharpness(image)
    image = enhancer.enhance(2.0)
    
    return image

@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")
    print("------")

@bot.command(name="cmds")
async def cmds(ctx):
    embed = discord.Embed(title="Список команд бота", color=0x00A2FF)
    embed.add_field(name="!lookup", value="Скриншот + `!lookup` — найти игрока", inline=False)
    embed.add_field(name="!banformat ник", value="Формат бана по нику", inline=False)
    embed.add_field(name="!warning user type of abuse count", value="Пример: `!warning ник macro 2` или `package 3`", inline=False)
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

    unix = int(target.timestamp())
    return f"<t:{unix}:F>"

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
        await ctx.reply("Прикрепи скриншот вместе с командой `!lookup`")
        return

    attachment = ctx.message.attachments[0]
    if not attachment.content_type or not attachment.content_type.startswith("image/"):
        await ctx.reply("Это не похоже на изображение.")
        return

    img_bytes = await attachment.read()
    image = Image.open(io.BytesIO(img_bytes))

    # Улучшаем картинку перед OCR
    image = preprocess_image(image)

    try:
        text = pytesseract.image_to_string(image, config="--psm 6")
    except Exception as e:
        await ctx.reply(f"OCR failed: `{e}`")
        return

    if not text.strip():
        await ctx.reply("Не удалось прочитать текст со скриншота.")
        return

    candidates = extract_possible_usernames(text)

    if not candidates:
        await ctx.reply("Не нашёл возможных никнеймов на скриншоте.")
        return

    await ctx.reply(f"Возможные ники: `{', '.join(candidates)}`\nИщу...")

    found = []
    for name in candidates:
        result = await get_roblox_user(name)
        if result:
            found.append(result)

    if not found:
        await ctx.reply("Ни один из найденных ников не совпал с реальным аккаунтом Roblox.")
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
        await ctx.reply("Использование: `!banformat UsernameHere`")
        return

    result = await get_roblox_user(username)
    if not result:
        await ctx.reply(f"Не нашёл пользователя `{username}`")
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
