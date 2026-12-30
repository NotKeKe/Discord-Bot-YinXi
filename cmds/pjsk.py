import asyncio
import logging
import math
import re
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, cast

import aiohttp
import discord
from discord import Interaction, app_commands
from discord.ext import commands, tasks
from motor.motor_asyncio import AsyncIOMotorCursor
from pymongo import UpdateOne

from cmds.keep import cancel_keep, create_keep
from core.functions import UnixToReadable, create_basic_embed
from core.mongodb import MongoDB_DB
from core.translator import get_translate, load_translated, locale_str

logger = logging.getLogger(__name__)

sekai_best_url = 'https://sekai.best/'
sekai_best_icon_url = 'https://avatars.githubusercontent.com/u/72262118?s=48&v=4'

ALL_DIFFS = ["easy", "normal", "hard", "expert", "master", "append"]
SONG_KEEP_CUSTOM_ID = 'pjsk_song_keep'
TAIPEI_TIMEZONE = timezone(timedelta(hours=8))

db = MongoDB_DB.pjsk
collection = MongoDB_DB.pjsk['songs']


def publish_at_to_seconds(timestamp: Any) -> float | None:
    '''將 PJSK 的 publishedAt (毫秒或秒) 轉成 epoch 秒。'''
    try:
        seconds = float(timestamp)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(seconds) or seconds <= 0:
        return None
    if seconds > 10**10:
        seconds /= 1000
    return seconds


def format_publish_at(timestamp: Any) -> str:
    '''以台灣時間顯示 PJSK 的發布時間。'''
    seconds = publish_at_to_seconds(timestamp)
    if seconds is None:
        return UnixToReadable(timestamp)
    return datetime.fromtimestamp(seconds, TAIPEI_TIMEZONE).strftime('%Y-%m-%d %H:%M:%S')

# async def song_autocomplete(inter: Interaction, current: str) -> list[Choice[str]]:
#     await collection.find({
#         '$or': [
#             {"songName": {"$regex": current, "$options": "i"}},
#             {"lyricist": {"$regex": current, "$options": "i"}},
#             {"composer": {"$regex": current, "$options": "i"}},
#             {"arranger": {"$regex": current, "$options": "i"}}
#         ]
#     })

def get_descrip_of_info_embed(item: dict, descrips: list, descrip_template: str):
    """
    Args:
        item (dict): A item including song_name, difficulty...
        descrips (list): 最終用於 embed 內的描述 list
        descrip_template (str): 轉換單個 item 的 str template
    """    
    song_name = item.get('songName')
    music_chart_url = item.get('musicChartUrl')
    difficulty = '\n'.join([
        f"[{diff}]({music_chart_url.get(diff)}) | Lv.{value.get('level')} | 🎵 {value.get('noteCount')}"
        for diff, value in item.get('musicDifficulty').items()
    ])
    image_url = item.get('imageUrl')
    video_url = item.get('musicVideoUrl')
    music_tag = '\n'.join(item.get('musicTag'))
    publish_at = format_publish_at(item.get('publishAt', 0))
    lyricist = item.get('lyricist')
    composer = item.get('composer')
    arranger = item.get('arranger')

    descrips.append(descrip_template.format(
        song_name=song_name,
        difficulty=difficulty,
        image_url=image_url,
        video_url=video_url,
        music_tag=music_tag,
        publish_at=publish_at,
        lyricist=lyricist,
        composer=composer,
        arranger=arranger,
    ))

async def create_info_embed(ctx: commands.Context, cursor: AsyncIOMotorCursor):
    '''
    cursor: collection.find()
    '''
    embed = create_basic_embed()
    descrips = []

    '''i18n'''
    eb_text = load_translated(await get_translate('embed_pjsk_global_full_info', ctx))[0]
    footer = eb_text.get('footer')
    descrip = eb_text.get('description')
    ''''''

    async for item in cursor:
        get_descrip_of_info_embed(item, descrips, descrip)
        
    embed.description = '\n\n'.join(descrips)
    embed.set_author(name='sekai.best', url=sekai_best_url, icon_url=sekai_best_icon_url)
    embed.set_footer(text=footer)

    return embed

class PJSK(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

        self.db = db
        self.collection = collection
        self.send_channels_collection = self.db['notif_channels']
        self.song_keep_collection = self.db['song_keep_messages']

    async def cog_load(self):
        print(f'已載入「{__name__}」')
        try:
            await self.collection.create_index(
                'musicId',
                unique=True,
                partialFilterExpression={'musicId': {'$type': 'number'}},
                name='musicId_unique',
            )
        except:
            logger.error('Failed to create unique index on pjsk songs `musicId`', exc_info=True)
        try:
            await self.song_keep_collection.create_index(
                [('channelID', 1), ('messageID', 1)],
                unique=True,
                name='channel_message_unique',
            )
        except Exception:
            logger.exception('Failed to create unique index on pjsk song keep messages')

        self.bot.add_view(self._create_song_keep_view())
        self.cleanup_song_keep_buttons.start()
        self.update_pjsk_songs.start()

    async def cog_unload(self):
        self.cleanup_song_keep_buttons.cancel()
        self.update_pjsk_songs.cancel()

    def _create_song_keep_view(self, label: str = '🔔') -> discord.ui.View:
        view = discord.ui.View(timeout=None)
        button = discord.ui.Button(
            label=label,
            style=discord.ButtonStyle.blurple,
            custom_id=SONG_KEEP_CUSTOM_ID,
        )
        button.callback = self._handle_song_keep_click  # type: ignore
        view.add_item(button)
        return view

    async def _remove_song_keep_button(self, record: dict[str, Any]) -> bool:
        channel_id = int(record.get('channelID', 0))
        message_id = int(record.get('messageID', 0))
        query = {'channelID': channel_id, 'messageID': message_id}

        try:
            channel = cast(Any, self.bot.get_channel(channel_id))
            if channel is None:
                channel = await self.bot.fetch_channel(channel_id)
            message = await channel.fetch_message(message_id)  # type: ignore
            await message.edit(view=None)
        except discord.NotFound:
            await self.song_keep_collection.delete_one(query)
            return True
        except discord.Forbidden:
            logger.warning(f'Cannot remove expired pjsk keep button from message `{message_id}`')
            return False
        except Exception:
            logger.exception(f'Cannot remove pjsk keep button from message `{message_id}`')
            return False

        try:
            await self.song_keep_collection.delete_one(query)
        except Exception:
            logger.exception(f'Cannot delete pjsk keep button record for message `{message_id}`')
            return False
        return True

    async def _handle_song_keep_click(self, inter: Interaction):
        await inter.response.defer(ephemeral=True)
        if inter.message is None or inter.channel is None:
            await inter.followup.send(await get_translate('send_pjsk_keep_song_unavailable', inter), ephemeral=True)
            return

        record = await self.song_keep_collection.find_one({
            'channelID': inter.channel.id,
            'messageID': inter.message.id,
        })
        if record is None:
            await inter.followup.send(await get_translate('send_pjsk_keep_song_unavailable', inter), ephemeral=True)
            return

        song = await self.collection.find_one({'musicId': record.get('musicID')})
        publish_at = publish_at_to_seconds(song.get('publishAt')) if song else None
        song_name = song.get('songName') if song else None
        if not isinstance(song_name, str) or not song_name:
            await inter.followup.send(await get_translate('send_pjsk_keep_song_unavailable', inter), ephemeral=True)
            await self._remove_song_keep_button(record)
            return

        if publish_at is None or publish_at <= time.time():
            await inter.followup.send(await get_translate('send_pjsk_keep_song_expired', inter), ephemeral=True)
            await self._remove_song_keep_button(record)
            return

        query = {
            'channelID': inter.channel.id,
            'messageID': inter.message.id,
        }
        user_key = str(inter.user.id)
        keeps = record.get('keeps')
        uuid = keeps.get(user_key) if isinstance(keeps, dict) else None
        if isinstance(uuid, str):
            if await cancel_keep(inter, uuid, inter.channel.id):
                await self.song_keep_collection.update_one(
                    query,
                    {'$unset': {f'keeps.{user_key}': ''}},
                )
                await inter.followup.send(await get_translate('send_pjsk_keep_song_cancelled', inter), ephemeral=True)
                return
            await self.song_keep_collection.update_one(
                query,
                {'$unset': {f'keeps.{user_key}': ''}},
            )

        new_uuid = await create_keep(inter, song_name, datetime.fromtimestamp(publish_at))
        if new_uuid:
            await self.song_keep_collection.update_one(
                query,
                {'$set': {f'keeps.{user_key}': new_uuid}},
            )

    async def _send_song_notification(self, channel, embed, song: dict[str, Any], lang: str | None):
        music_id = song.get('musicId')
        publish_at = publish_at_to_seconds(song.get('publishAt'))
        can_keep = isinstance(music_id, int) and publish_at is not None and publish_at > time.time()

        view = None
        if can_keep:
            label = self.bot.tree.translator.get_translate('button_pjsk_keep_song', lang)  # type: ignore
            if not isinstance(label, str) or not label:
                label = '🔔'
            view = self._create_song_keep_view(label)

        message = await channel.send(embed=embed, view=view)
        if view is None:
            return

        try:
            await self.song_keep_collection.insert_one({
                'channelID': channel.id,
                'messageID': message.id,
                'musicID': music_id,
                'createdAt': time.time(),
            })
        except Exception:
            logger.exception('Cannot save pjsk keep button record')
            try:
                await message.edit(view=None)
            except Exception:
                logger.exception('Cannot remove pjsk keep button after saving record failed')

    @tasks.loop(minutes=1)
    async def cleanup_song_keep_buttons(self):
        async for record in self.song_keep_collection.find():
            try:
                song = await self.collection.find_one({'musicId': record.get('musicID')})
                publish_at = publish_at_to_seconds(song.get('publishAt')) if song else None
                if publish_at is not None and publish_at > time.time():
                    continue
                await self._remove_song_keep_button(record)
            except Exception:
                logger.exception('Cannot clean up expired pjsk keep button')

    @cleanup_song_keep_buttons.before_loop
    async def cleanup_song_keep_buttons_before_loop(self):
        await self.bot.wait_until_ready()

    @commands.hybrid_command(name=locale_str('pjsk_new_song'), description=locale_str('pjsk_new_song'))
    async def new_song(self, ctx: commands.Context):
        await ctx.defer()

        embed = await create_info_embed(ctx, collection.find().sort('publishAt', -1).limit(3))
        await ctx.send(embed=embed)

    @commands.hybrid_command(name=locale_str('pjsk_search_song'), description=locale_str('pjsk_search_song'))
    @app_commands.describe(
        name=locale_str('pjsk_search_song_name'), 
        num=locale_str('pjsk_search_song_num'), 
        level=locale_str('pjsk_search_song_level'), 
        combo=locale_str('pjsk_search_song_combo')
    )
    async def search_song(self, ctx: commands.Context, name: Optional[str] = None, num: int = 5, level: Optional[int] = None, combo: Optional[int] = None):
        if not (name or level or combo): return await ctx.send(await get_translate('send_pjsk_search_song_no_param', ctx))
        await ctx.defer()
        
        '''Copilot(with GPT5) did this'''
        # 基本條件集合
        name = re.escape(name) if name else ""
        text_conds = []
        if name:
            text_conds = [
                {"songName": {"$regex": name, "$options": "i"}},
                {"lyricist": {"$regex": name, "$options": "i"}},
                {"composer": {"$regex": name, "$options": "i"}},
                {"arranger": {"$regex": name, "$options": "i"}}
            ]
        
        level_conds = [
            {f"musicDifficulty.{diff}.level": level}
            for diff in ALL_DIFFS if level is not None
        ]
        combo_conds = [
            {f"musicDifficulty.{diff}.noteCount": combo}
            for diff in ALL_DIFFS if combo is not None
        ]
        
        # 根據 match_all 決定用 AND 還是 OR
        if sum(bool(x) for x in (name, level, combo)) >= 2:
            # 必須同時符合 → 每個種類的條件要包成一組 AND
            conds = []
            if text_conds:
                conds.append({"$or": text_conds})  # 名稱類只要其中一欄命中即可
            if level_conds:
                conds.append({"$or": level_conds})
            if combo_conds:
                conds.append({"$or": combo_conds})
            match_stage = {"$and": conds}
        else:
            # 任一條件符合
            match_stage = {"$or": text_conds + level_conds + combo_conds}

        pipeline = [
            {"$match": match_stage},
            {
                "$addFields": {
                    "_score": {
                        "$cond": [
                            {"$regexMatch": {"input": "$songName", "regex": name, "options": "i"}},
                            1, 0
                        ]
                    }
                }
            },
            {"$sort": {"_score": -1}},
            {"$limit": num}
        ]

        cursor = self.collection.aggregate(pipeline)
        ''''''
        try:
            if num == 1:
                eb = await create_info_embed(ctx, cursor)
            else:
                items = [item async for item in cursor]

                if len(items) == 1:
                    eb = await create_info_embed(ctx, self.collection.aggregate(pipeline))
                else:
                    '''i18n'''
                    eb_text = load_translated(
                        (await get_translate('embed_pjsk_search_song_short_info', ctx)) 
                        if ctx.interaction else 
                        (await get_translate('embed_pjsk_search_song_short_info', ctx))
                    )[0]
                    footer = eb_text.get('footer')
                    descrip = eb_text.get('description')
                    ''''''

                    eb = create_basic_embed()
                    eb.description = '\n\n'.join([descrip.format(
                        song_name = item.get('songName'),
                        difficulty = '\n'.join([
                            f"- {diff} | Lv.{value.get('level')} | 🎵 {value.get('noteCount')}"
                            for diff, value in item.get('musicDifficulty').items()
                        ]),
                        publish_at = format_publish_at(item.get('publishAt', 0)),
                        lyricist = item.get('lyricist'),
                        composer = item.get('composer'),
                        arranger = item.get('arranger')
                    ) for item in items])

                    eb.set_footer(text=footer)
        except:
            logger.error('error:', exc_info=True)

        await ctx.send(embed=eb)

    @commands.hybrid_command(name=locale_str('pjsk_new_song_notify'), description=locale_str('pjsk_new_song_notify'))
    @app_commands.checks.has_permissions(manage_channels=True)
    async def pjsk_new_song_notify(self, ctx: commands.Context):
        async with ctx.typing():
            is_in_col = await self.send_channels_collection.find_one({'channelID': ctx.channel.id})

            if not is_in_col:
                await self.send_channels_collection.insert_one({'channelID': ctx.channel.id, 'createAt': datetime.now().timestamp()})
                await ctx.send(await get_translate('send_pjsk_new_song_notify_opened', ctx))
                return

            button_check = discord.ui.Button(label='Yes', style=discord.ButtonStyle.blurple, emoji='✅')
            button_refuse = discord.ui.Button(label='No', style=discord.ButtonStyle.blurple, emoji='❌')

            async def button_check_callback(inter: Interaction):
                await inter.response.defer()
                msg = inter.message
                
                await self.send_channels_collection.find_one_and_delete({'channelID': ctx.channel.id})

                await inter.followup.send(await get_translate('send_pjsk_new_song_notify_delete_success', inter), ephemeral=True)
                if msg:
                    await msg.edit(view=None)
            async def button_refuse_callback(inter: Interaction):
                await inter.response.defer()
                msg = inter.message
                await inter.followup.send(await get_translate('send_pjsk_new_song_notify_delete_cancel', inter), ephemeral=True)
                if msg:
                    await msg.edit(view=None)


            button_check.callback = button_check_callback # type: ignore
            button_refuse.callback = button_refuse_callback # type: ignore

            view = discord.ui.View()
            view.add_item(button_check)
            view.add_item(button_refuse)

            '''i18n'''
            eb = load_translated(await get_translate('embed_pjsk_new_song_notify_delete', ctx))[0]
            eb_title = eb.get('title')
            ''''''

            eb = create_basic_embed('❓' + eb_title)
            
            await ctx.send(embed=eb, view=view)

    @tasks.loop(hours=1)
    async def update_pjsk_songs(self):
        updated_to_db = []
        '''有更新的數據'''
        send_to_dc = []
        '''要傳送到 dc channel 的數據'''

        async with aiohttp.ClientSession() as session:
            async with session.get('https://sekai-world.github.io/sekai-master-db-diff/musics.json') as resp:
                musics: list[dict[str, Any]] = await resp.json()
                musics.sort(key=lambda x: x.get('publishedAt'))

            async with session.get('https://sekai-world.github.io/sekai-master-db-diff/musicDifficulties.json') as resp:
                music_difficulties = await resp.json()

            async with session.get('https://sekai-world.github.io/sekai-master-db-diff/musicOriginals.json') as resp:
                music_video_urls = {item["musicId"]: item for item in (await resp.json())}

            async with session.get('https://sekai-world.github.io/sekai-master-db-diff/musicTags.json') as resp:
                music_tags: dict[str, list[str]] = defaultdict(list)
                for item in (await resp.json()):
                    music_tags[item["musicId"]].append(item.get('musicTag'))

        for music in musics:
            # 歌曲id, 名稱
            music_id = music.get('id')

            song_name = music.get('title')
            publish_at: int = music.get('publishedAt') # type: ignore
            music_difficulty = { # {append: {lvl: 32, noteCount: 1131}]
                music_diff.get('musicDifficulty'): {
                    'level': music_diff.get('playLevel'), 
                    'noteCount': music_diff.get('totalNoteCount')
                }
                for music_diff in music_difficulties if music_diff.get('musicId') == music_id
            }
            music_video_url: str = music_video_urls.get(music_id, {}).get('videoLink')
            music_chart_url = { # 譜面連結
                diff: f"https://storage.sekai.best/sekai-music-charts/jp/{str(music_id).zfill(4)}/{diff}.png"
                for diff in music_difficulty
            }
            music_tag: list[str] = music_tags.get(music_id) # type: ignore

            # 歌曲作詞, 作曲, 編曲
            lyricist = music.get('lyricist')
            composer = music.get('composer')
            arranger = music.get('arranger')

            # 為了定位圖片url
            image_assetbundle_name = music.get('assetbundleName')
            image_url = f"https://storage.sekai.best/sekai-jp-assets/music/jacket/{image_assetbundle_name}/{image_assetbundle_name}.webp"

            item = {
                'musicId': music_id, # 歌曲ID
                'songName': song_name, # 歌曲名稱
                'musicDifficulty': music_difficulty, # 歌曲難度: dict[難度, dict[lvl | noteCount, int]]
                'imageUrl': image_url, # 封面連結
                'musicVideoUrl': music_video_url, # 歌曲影片連結 (原唱)
                'musicChartUrl': music_chart_url, # 歌曲譜面: dict[難度, url]
                'publishAt': publish_at, # 歌曲在遊戲中的發布時間: UTC epoch 毫秒, int
                
                'musicTag': music_tag, # 歌曲標籤: list[樂團]'
                'lyricist': lyricist, # 作詞
                'composer': composer, # 作曲
                'arranger': arranger, # 編曲
            }

            find_one_result = await self.collection.find_one({'musicId': music_id})

            # 有新歌就傳到 dc
            if not (find_one_result):
                send_to_dc.append(item)

            # 有改變就更新到 db
            if find_one_result and ( (find_one_result | {'_id': ''}) == (item | {'_id': ''}) ): continue
            updated_to_db.append(item)
        
        if send_to_dc and len(send_to_dc) < 10: # 避免一次發送太多
            async for item in self.send_channels_collection.find(): # 取得要發送倒的 channel id
                try:
                    channelID: int = item.get('channelID')
                    channel = self.bot.get_channel(channelID)

                    lang = channel.guild.preferred_locale.value if hasattr(channel, 'guild') and channel.guild else None # type: ignore

                    '''i18n'''
                    eb_text = load_translated(self.bot.tree.translator.get_translate('embed_pjsk_global_full_info', lang))[0] # type: ignore
                    footer = eb_text.get('footer')
                    descrip = eb_text.get('description')
                    ''''''

                    for r in send_to_dc:
                        send_descrip = []
                        get_descrip_of_info_embed(r, send_descrip, descrip) # 可能遇到語言不同的問題 descrip 就會不一樣

                        embed = create_basic_embed()

                        embed.description = '\n\n'.join(send_descrip)
                        embed.set_author(name='sekai.best', url=sekai_best_url, icon_url=sekai_best_icon_url)
                        embed.set_footer(text=footer)

                        await self._send_song_notification(channel, embed, r, lang)
                except discord.Forbidden:
                    logger.warning(f'Cannot send pjsk new song to channel `{channelID}`')
                except:
                    logger.error('Cannot send pjsk new song to channel', exc_info=True)

        # to db        
        await self.collection.bulk_write([
            UpdateOne({"musicId": r.get('musicId')}, {"$set": r}, upsert=True) 
            for r in updated_to_db if r.get('musicId')
        ]) if updated_to_db else None
        await self.collection.update_one({'type': 'TOP_STATS'}, {'$set': {'updateAt': datetime.now().timestamp()}}, upsert=True)
        logger.info(f'Updated pjsk data with {len(updated_to_db)} results')

    @update_pjsk_songs.before_loop
    async def update_pjsk_songs_before_loop(self):
        await self.bot.wait_until_ready()
        last_update_data = await self.collection.find_one({'type': 'TOP_STATS'})
        if last_update_data:
            ts = last_update_data.get('updateAt', 0)
            if datetime.now().timestamp() - ts < 60*60:
                await asyncio.sleep(60*60 - (datetime.now().timestamp() - ts))
    

async def setup(bot):
    await bot.add_cog(PJSK(bot))
