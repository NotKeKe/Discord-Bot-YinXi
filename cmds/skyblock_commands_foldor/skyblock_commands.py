"""
### A simple API wrapper for Hypixel Skyblock.

(c) 2023-present NKA Development Organization
"""
# Imports
import httpx
# from json import loads as parse
from orjson import loads as parse
# By NotKeKe
from datetime import datetime

# Functions
class Skyblock:
    """Used for accessing the Skyblock API."""
    def __init__(self, api_key: str | None):
        self.api_key = api_key
        self.client = httpx.AsyncClient()

    async def close(self):
        await self.client.aclose()

    async def get_uuid(self, player_name: str) -> str:
        """Fetches the UUID of a player based on their username."""
        response = await self.client.get(f"https://api.mojang.com/users/profiles/minecraft/{player_name}")
        content = parse(response.content)
        if('id' in content): return content['id']
        else: return 'Wrong ID'

    # By. NotKeKe

    async def get_mayor(self) -> tuple[str, str | None, str]:
        """回傳現在的市長、minister、資訊更新時間"""
        response = await self.client.get("https://api.hypixel.net/resources/skyblock/election")
        mayor_info = parse(response.content)
        mayor = mayor_info['mayor']['name']
        minister = mayor_info['mayor']['minister']['name'] if 'minister' in mayor_info['mayor'] else None
        未整理的時間 = datetime.fromtimestamp(mayor_info["lastUpdated"] / 1000)
        lastUpdated = 未整理的時間.strftime("%Y-%m-%d %H:%M:%S")
        return mayor, minister, lastUpdated
    
    async def get_mayor_information(self) -> list:
        """回傳市長的增益"""
        response = await self.client.get("https://api.hypixel.net/resources/skyblock/election")
        mayor_info = parse(response.content)
        info = list()
        for i in range(len(mayor_info['mayor']['perks'])):
            info.append(mayor_info['mayor']['perks'][i]['name'])
        return info
    
    async def get_minister_information(self) -> str | None:
        """回傳副市長的增益"""
        response = await self.client.get("https://api.hypixel.net/resources/skyblock/election")
        mayor_info = parse(response.content)
        info = mayor_info['mayor']['minister']['perk']['name'] if 'minister' in mayor_info['mayor'] else None
        return info

    async def get_mayor_perks_description(self) -> list:
        """回傳市長的增益描述"""
        response = await self.client.get("https://api.hypixel.net/resources/skyblock/election")
        mayor_info = parse(response.content)
        info = list()
        for i in range(len(mayor_info['mayor']['perks'])):
            info.append(mayor_info['mayor']['perks'][i]['description'])
        return info
    
    async def get_minister_perk_description(self) -> str | None:
        """回傳副市長的增益描述"""
        response = await self.client.get("https://api.hypixel.net/resources/skyblock/election")
        mayor_info = parse(response.content)
        info = mayor_info['mayor']['minister']['perk']['description'] if 'minister' in mayor_info['mayor'] else None
        return info
