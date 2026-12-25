import os
import discord
from discord.ext import commands
import aiohttp
import io
from PIL import Image
import pytesseract
import re

pytesseract.pytesseract.tesseract_cmd = "D:\bots\tes\tesseract.exe"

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

@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")
    print("------")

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
