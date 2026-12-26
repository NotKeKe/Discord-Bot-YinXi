'''some commands only for me'''

from datetime import datetime
import discord
from discord.ext import commands
from discord import app_commands
from discord.app_commands import Choice
import traceback
import typing
import os
import sys
from dotenv import load_dotenv
import asyncio

from core.classes import Cog_Extension
from core.functions import testing_guildID, is_testing_guild, KeJCID


async def load_autocomplete(interaction: discord.Interaction, current: str) -> typing.List[Choice[str]]:
    files = [filename[:-3] for filename in os.listdir('./cmds') if filename.endswith('.py')]
    files.sort()

    if current:
        files = [filename for filename in files if current.lower().strip() in filename.lower()]

    # 限制最多回傳 25 個結果
    return [Choice(name=filename, value=filename) for filename in files[:25]]

class Load(Cog_Extension):
    @commands.Cog.listener()
    async def on_ready(self):
        print(f'已載入「{__name__}」')
        
    #reload command
    @commands.hybrid_command()
    @commands.has_permissions(administrator=True)
    @app_commands.describe(extension = "選擇一個category")
    @app_commands.autocomplete(extension = load_autocomplete)
    @app_commands.guilds(discord.Object(id=testing_guildID))
    async def reload(self, ctx: commands.Context, extension: str):
        '''只有克克能用的話  還需要幫助嗎:thinking:'''
        if str(ctx.author.id) != KeJCID: await ctx.send("你沒有權限使用該指令"); return
        
        message1 = await ctx.send(f'嘗試重載「{extension}」', ephemeral=True)
        try:
            await self.bot.reload_extension(f'cmds.{extension}')
        except Exception as e:
            message2 = await ctx.send(f"「{extension}」 未被重載", ephemeral=True)
            print("出錯 when reloading: ", e)
            return
        message2 = await ctx.send(f"「{extension}」 已被重載", ephemeral=True)

        await asyncio.sleep(30)
        try:
            await message1.delete()
            await message2.delete()
        except:...

    @commands.command(name='restart')
    @is_testing_guild()
    async def restart(self, ctx, type: str = 'os'):
        if str(ctx.author.id) != KeJCID: return

        message = await ctx.send('嘗試重啟bot...')
        from core.close_event import close_event
        await close_event()

        if type == 'pm2':
            os.system('pm2 restart DiscordBot')
        else:
            python = sys.executable
            os.execv(python, [python] + sys.argv)



async def setup(bot):
    await bot.add_cog(Load(bot))
