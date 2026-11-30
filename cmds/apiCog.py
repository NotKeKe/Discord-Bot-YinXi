import asyncio
import base64
import io
import os
import re
import traceback

import aiofiles
import aiohttp
import discord
from discord import app_commands
from discord.app_commands import Choice
from discord.ext import commands
from PIL import Image

from core.classes import Cog_Extension
from core.functions import (
    GIPHYKEY,
    create_basic_embed,
    unsplashKEY,
)
from core.translator import get_translate, load_translated, locale_str


class select_autocomplete:
    @staticmethod
    async def langs_for_gifs(_, interaction: discord.Interaction, current: str) -> list[Choice[str]]:
        try:
            langs = {
                "Arabic": "ar", "Bengali": "bn", "Chinese Simplified": "zh-CN", "Chinese Traditional": "zh-TW",
                "Czech": "cs", "Danish": "da", "Dutch": "nl", "English": "en", "Farsi": "fa",
                "Filipino": "tl", "Finnish": "fi", "French": "fr", "German": "de", "Hebrew": "he",
                "Hindi": "hi", "Hungarian": "hu", "Indonesian": "id", "Italian": "it", "Japanese": "ja",
                "Korean": "ko", "Malay": "ms", "Norwegian": "no", "Polish": "pl", "Portuguese": "pt",
                "Romanian": "ro", "Russian": "ru", "Spanish": "es", "Swedish": "sv", "Thai": "th",
                "Turkish": "tr", "Ukrainian": "uk", "Vietnamese": "vi"
            }

            items = list(langs.items())

            if current:
                return [Choice(name=lang, value=code) for lang, code in items if lang in current.lower().strip()][:25]
            else:
                return [Choice(name=lang, value=code) for lang, code in items][:25]

        except: 
            traceback.print_exc()
            return []



class ApiCog(Cog_Extension):
    async def cog_load(self):
        print(f'已載入「{__name__}」')

    @commands.hybrid_command(name=locale_str('unsplash_image'), description=locale_str('unsplash_image'), aliases=['photo', 'image', '看圖'])
    @app_commands.describe(query=locale_str('unsplash_image_query'), num=locale_str('unsplash_image_num'))
    async def unsplash_image(self, ctx: commands.Context, query: str | None = None, num: int = 1):
        async with ctx.typing():
            urls = []
            async with aiohttp.ClientSession() as session:
                if query:
                    async with session.get(f'https://api.unsplash.com/search/photos?query={query}&client_id={unsplashKEY}') as response:
                        data = await response.json()
                        for index, photo in enumerate(data['results'][:num]):
                            urls.append(f"作者: [{photo['user']['username']}](<{photo['user']['links']['html']}>)")
                            urls.append(f"[圖片連結{index+1}]({photo['urls']['regular']})")
                else:
                    async with session.get(f'https://api.unsplash.com/photos/random?client_id={unsplashKEY}') as response:
                        data = await response.json()
                        urls.append(f"作者: [{data['user']['username']}](<{data['user']['links']['html']}>)")
                        urls.append(f"[圖片連結]({data['urls']['regular']})")
            
            result = '\n'.join(urls)
            if not result:
                result = await get_translate('send_unsplash_no_results', ctx)

            # 針對 discord 的字數限制
            if len(str(result)) >= 2000:
                curr = ''

                for r in urls:
                    if len(curr + r + '\n') >= 2000:
                        await ctx.send(curr)
                        curr = ''
                    curr += r + '\n'

                result = curr

            await ctx.send(result)

    @commands.hybrid_command(name=locale_str('get_gifs'), description=locale_str('get_gifs'), aliases=['gif'])
    @app_commands.describe(query=locale_str('get_gifs_query'), num=locale_str('get_gifs_num'), lang=locale_str('get_gifs_lang'))
    @app_commands.autocomplete(lang = select_autocomplete.langs_for_gifs)
    async def get_gifs(self, ctx: commands.Context, query: str | None = None, num: int = 1, lang: str | None = None):
        async with ctx.typing():
            if num > 50:
                return await ctx.send(await get_translate('send_gif_too_many', ctx), ephemeral=True) 

            search_url = 'https://api.giphy.com/v1/gifs/search'
            random_url = 'https://api.giphy.com/v1/gifs/random'
            results = []

            async with aiohttp.ClientSession() as session:
                if query:
                    params = {'api_key': GIPHYKEY, 'q': query, 'limit': num}
                    if lang:
                        params['lang'] = lang
                    async with session.get(search_url, params=params) as resp:
                        data = await resp.json()
                        for item in data['data']:
                            results.append((item['title'], item['images']['original']['url']))
                else:
                    async with session.get(random_url, params={'api_key': GIPHYKEY}) as resp:
                        data = await resp.json()
                        results.append((data['data']['title'], data['data']['images']['original']['url']))
            
            if not results:
                return await ctx.send(await get_translate('send_gif_no_results', ctx))

            def strip_title(title: str) -> str:
                if isinstance(title, str): return title.strip()
                return None

            await ctx.send('\n'.join([
                    f'[{strip_title(title) if strip_title(title) else "gif"}]({url})' for title, url in results
                    ])
                )

    @commands.hybrid_command(name=locale_str('minecraft_server_status'), description=locale_str('minecraft_server_status'), aliases=['mc_status'])
    @app_commands.choices(edition=[Choice(name=edit, value=edit) for edit in ('java', 'bedrock')])
    @app_commands.describe(address=locale_str('minecraft_server_status_address'), edition=locale_str('minecraft_server_status_edition'))
    async def minecraft_server_status(self, ctx: commands.Context, address: str, edition: str = 'java'):
        try:
            if edition not in ('java', 'bedrock'): return await ctx.send(await get_translate('send_mc_status_invalid_edition', ctx))
            async with ctx.typing():
                async with aiohttp.ClientSession() as sess:
                    url = f'https://api.mcsrvstat.us/3/{address}' if edition == 'java' else f'https://api.mcsrvstat.us/bedrock/3/{address}'
                    async with sess.get(url) as resp:
                        if resp.status != 200: return await ctx.send(await get_translate('send_mc_status_api_error', ctx), ephemeral=True)
                        data = await resp.json()
                
                    ip = data.get('ip', 'None')
                    port = data.get('port', 'None')
                    hostname = data.get('hostname', 'None')

                    icon = data.get('icon', 'None')
                    gamemode = data.get('gamemode', 'None')
                    players = data.get('players', 'None') # dict
                    version = data.get('version', 'None')
                    plugins = data.get('plugins', 'None') # list
                    mods = data.get('mods', 'None') # list
                    online = None
                    max_player = None
                    file = None

                    if players != 'None':
                        online = players.get('online')
                        max_player = players.get('max')
                    if icon != 'None':
                        # 使用正則表達式去掉開頭的識別字串
                        base64_pattern = r"^data:image\/png;base64,"
                        clean_base64_data = re.sub(base64_pattern, "", icon)
                        if clean_base64_data:
                            # 解碼 Base64 並轉換為 PIL 圖像
                            image_bytes = base64.b64decode(clean_base64_data)
                            image = Image.open(io.BytesIO(image_bytes))

                            # 轉換為 Discord 可用的文件物件
                            image_buffer = io.BytesIO()
                            image.save(image_buffer, format="PNG")
                            image_buffer.seek(0)

                            # 建立 Discord Embed 並設定圖片
                            file = discord.File(image_buffer, filename="icon.png")

                '''i18n'''
                eb_template = await get_translate('embed_mc_server_status', ctx)
                eb_template = load_translated(eb_template)[0]
                title_str = eb_template['title']
                field = eb_template['fields']
                online_str = field[0]['name']
                ip_str = field[1]['name']
                host_name_str = field[2]['name']
                gamemode_str = field[3]['name']
                online_player_str = field[4]['name']
                max_player_str = field[5]['name']
                version_str = field[6]['name']
                plugins_str = field[7]['name']
                mods_str = field[8]['name']

                button_str = await get_translate('button_mc_status_show_details', ctx)
                ''''''

                eb = create_basic_embed(功能=title_str, color=ctx.author.color)
                view = discord.ui.View()

                eb.add_field(name=online_str, value=str(data.get('online')))
                eb.add_field(name=ip_str, value=f"{ip}:{port}")
                eb.add_field(name=host_name_str, value=hostname)
                eb.add_field(name=gamemode_str, value=gamemode)
                eb.add_field(name=online_player_str, value=online)
                eb.add_field(name=max_player_str, value=max_player)
                eb.add_field(name=version_str, value=version)
                def format_list_field(items, limit=1020):
                    if isinstance(items, list):
                        joined = ', '.join(item['name'] for item in items)
                        return (joined[:limit - 3] + '...') if len(joined) > limit else joined
                    return items
                eb.add_field(name=plugins_str, value=format_list_field(plugins))
                eb.add_field(name=mods_str, value=format_list_field(mods))
                eb.set_image(url="attachment://icon.png" if file else file)
                eb.set_footer(text=url)

                if 'None' in (mods, plugins) and ( isinstance(mods, list) or isinstance(plugins, list) ):
                    button = discord.ui.Button(label=button_str.format(type=mods_str if mods != 'None' else plugins_str), style=discord.ButtonStyle.blurple)
                    async def button_callback(interaction: discord.Interaction, *args):
                        text = '\n'.join([f"{item['name']} - {item['version']}" for item in (mods if mods != 'None' else plugins)])
                        path = './data/temp'
                        new_path = f'{path}/minecraft_server_status_{ctx.author.id}.txt'

                        async with aiofiles.open(new_path, mode='w', encoding='utf-8') as f:
                            await f.write(text)

                        file = discord.File(new_path, f'minecraft_server_status_{ctx.author.id}.txt')

                        await interaction.response.send_message(file=file)
                        await asyncio.sleep(300)
                        
                        try: os.remove(new_path)
                        except: ...
                    button.callback = button_callback # type: ignore
                    view.add_item(button)

                await ctx.send(embed=eb, file=file, view=view) # type: ignore
        except Exception as e:
            traceback.print_exc()
            return await ctx.send((await get_translate('send_mc_status_error', ctx)).format(reason=e))

async def setup(bot):
    await bot.add_cog(ApiCog(bot))
