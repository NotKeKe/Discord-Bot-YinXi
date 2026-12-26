import discord
from discord.ext import commands, tasks
from core.classes import Cog_Extension
from core.translator import locale_str, get_translate, load_translated
import os
import json
from datetime import datetime
import re
import traceback
import asyncio
from dotenv import load_dotenv

from cmds.skyblock_commands_foldor import skyblock_commands

# get env
api_key = os.getenv('tmp_hypixel_api_key')

sb = skyblock_commands.Skyblock(api_key=api_key)

def remove_color_codes(text): # 此段函式由Copliot生成
    return re.sub(r'§.', '', text)

class skyblock_main(Cog_Extension):

    @commands.Cog.listener()
    async def on_ready(self):
        print(f'已載入「{__name__}」')

    async def cog_unload(self):
        await sb.close()

    @commands.hybrid_command(name=locale_str('mc_uuid'), description=locale_str('mc_uuid'))
    @discord.app_commands.describe(username=locale_str('mc_uuid_username'))
    async def uuid(self, ctx, username: str):
        try:
            await ctx.send(await sb.get_uuid(player_name=username))
        except Exception as exception:
            await ctx.invoke(self.bot.get_command('errorresponse'), 檔案名稱=__name__, 指令名稱=ctx.command.name, exception=exception, user_send=False)

    @commands.hybrid_command(name=locale_str('mayor'), description=locale_str('mayor'))
    async def get_mayor(self, ctx):
        try:
            mayor, minister, lastUpdated = await sb.get_mayor()
            mayor_info = await sb.get_mayor_information()
            minister_info = await sb.get_minister_information()
            mayor_perks_info = await sb.get_mayor_perks_description()
            minister_perk_info = await sb.get_minister_perk_description()

            """下三行代碼為Copliot生成"""
            """清除mayor_perks_info中的 '§' 符號"""
            cleaned_mayor_perks_info = [remove_color_codes(info) for info in mayor_perks_info]
            combined_info = [f"{info}\n- {perk}" for info, perk in zip(mayor_info, cleaned_mayor_perks_info)]
            output = "\n".join(combined_info)

            """清除minister_perk_info中的cleaned_mayor_perks_info '§' 符號"""
            if minister is not None:
                cleaned_minister_perks_info = remove_color_codes(minister_perk_info)

            '''i18n'''
            eb_data = load_translated(await get_translate('embed_skyblock_mayor', ctx))[0]
            author = eb_data.get('author')
            footer = eb_data.get('footer').format(lastUpdated=lastUpdated)
            ''''''

            embed=discord.Embed(title=mayor, description=output, color=discord.Color.blue(), timestamp=datetime.now())
            embed.set_author(name=author, url=None)
            # embed.set_thumbnail(url=f'https://mc-heads.net/avatar/{username}')
            if minister is not None:
                embed.add_field(name=minister, value=f'{minister_info}\n- {cleaned_minister_perks_info}', inline=False)
            embed.set_footer(text=footer)
            await ctx.send(embed=embed)
        except Exception as exception:
            traceback.print_exc()

async def setup(bot):
    await bot.add_cog(skyblock_main(bot))
