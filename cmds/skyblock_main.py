import discord
from discord.ext import commands, tasks
from core.classes import Cog_Extension
import os
import json
from datetime import datetime
import re
import traceback
import asyncio
from dotenv import load_dotenv

from cmds.skyblock_commands_foldor import skyblock_commands

# get env
load_dotenv()
TOKEN = os.getenv('DISCORD_TOKEN')
KeJC_ID = int(os.getenv('KeJC_ID'))
api_key = os.getenv('tmp_hypixel_api_key')

current_directory = os.getcwd()
with open(f"{current_directory}/setting.json", "r") as jfile:
    jdata = json.load(jfile)

sb = skyblock_commands.Skyblock(api_key=api_key)

def remove_color_codes(text): # 此段函式由Copliot生成
    return re.sub(r'§.', '', text)

class skyblock_main(Cog_Extension):

    @commands.Cog.listener()
    async def on_ready(self):
        print(f'已載入「{__name__}」')

    @tasks.loop(hours=2)  # 每 2 小時執行一次
    async def update_embed_task(self):
        try:
            messsage_channel = int(jdata['skyblock_events'])
            channel = self.bot.get_channel(messsage_channel)
        except:
            try: 
                user = await self.bot.fetch_user(int(jdata['KeJC_ID']))
                await user.send("無法取得頻道") 
                return
            except discord.Forbidden: 
                return
        # await self.bot.get_user(int(jdata['KeJC_ID'])).send("已開始追蹤New Year Celebration活動")

        delay = sb.time_until_new_year_celebration()
        if delay < 7200:
            await asyncio.sleep(delay)
            await channel.send("New Year Cake!")

    @commands.hybrid_command(name="uuid", description="取得玩家的uuid")
    @discord.app_commands.describe(username="輸入使用者名稱(ID)")
    async def uuid(self, ctx, username: str):
        try:
            await ctx.send(sb.get_uuid(player_name=username))
        except Exception as exception:
            await ctx.invoke(self.bot.get_command('errorresponse'), 檔案名稱=__name__, 指令名稱=ctx.command.name, exception=exception, user_send=False)

    @commands.hybrid_command(name="mayor", description="取得當前skyblock的市長")
    async def get_mayor(self, ctx):
        try:
            mayor, minister, lastUpdated = sb.get_mayor()
            mayor_info = sb.get_mayor_information()
            minister_info = sb.get_minister_information()
            mayor_perks_info = sb.get_mayor_perks_description()
            minister_perk_info = sb.get_minister_perk_description()

            """下三行代碼為Copliot生成"""
            """清除mayor_perks_info中的 '§' 符號"""
            cleaned_mayor_perks_info = [remove_color_codes(info) for info in mayor_perks_info]
            combined_info = [f"{info}\n- {perk}" for info, perk in zip(mayor_info, cleaned_mayor_perks_info)]
            output = "\n".join(combined_info)

            """清除minister_perk_info中的cleaned_mayor_perks_info '§' 符號"""
            if minister is not None:
                cleaned_minister_perks_info = remove_color_codes(minister_perk_info)

            embed=discord.Embed(title=mayor, description=output, color=discord.Color.blue(), timestamp=datetime.now())
            embed.set_author(name="取得現在的skyblock市長 以及副市長", url=None)
            # embed.set_thumbnail(url=f'https://mc-heads.net/avatar/{username}')
            if minister is not None:
                embed.add_field(name=minister, value=f'{minister_info}\n- {cleaned_minister_perks_info}', inline=False)
            embed.set_footer(text=f"API 更新時間{lastUpdated}")
            await ctx.send(embed=embed)
        except Exception as exception:
            traceback.print_exc()

async def setup(bot):
    await bot.add_cog(skyblock_main(bot))
