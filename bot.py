import os
import discord
from discord.ext import commands
import aiohttp
import io
from PIL import Image
import pytesseract
import re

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
        "inventory", "settings", "home
