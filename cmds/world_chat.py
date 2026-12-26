import discord
from discord import app_commands
from discord.ext import commands
import time
from datetime import datetime, timedelta, timezone
from typing import Optional
import traceback

from motor.motor_asyncio import AsyncIOMotorCollection

from core.classes import Cog_Extension, get_bot
from core.functions import create_basic_embed, mongo_db_client
from core.translator import locale_str, load_translated, get_translate

db_key = 'world_chat'

bad_image_channel = 1338022304306954251

class WorldChatStorage:
    """世界頻道的資料存取層。

    之後若要更換資料庫，只要改寫這個類別，WorldChat 不必跟著改。
    頻道文件格式: {'_id': 頻道ID(int), 'guild_id': 伺服器ID, 'created_at': UTC datetime}
    歷史文件格式: {'channel_id': ..., 'message_id': ..., 'author_id': ...,
                   'author_name': ..., 'content': ..., 'attachments': [...],
                   'created_at': UTC datetime}
    """

    def __init__(
        self,
        channels: AsyncIOMotorCollection = mongo_db_client[db_key]['channels'],
        history: AsyncIOMotorCollection = mongo_db_client[db_key]['history']
    ):
        self.channels = channels
        self.history = history

    async def exists(self, channelID: int) -> bool:
        return await self.channels.find_one({'_id': int(channelID)}) is not None

    async def get_channels(self) -> list[int]:
        return [doc['_id'] async for doc in self.channels.find({})]

    async def add(self, channelID: int, guildID: Optional[int]):
        await self.channels.update_one(
            {'_id': int(channelID)},
            {
                '$set': {'guild_id': guildID},
                '$setOnInsert': {'created_at': datetime.now(timezone.utc)}
            },
            upsert=True
        )

    async def remove(self, channelID: int):
        await self.channels.delete_one({'_id': int(channelID)})

    async def add_history(self, channelID: int, messageID: int, authorID: int, authorName: str, content: str, attachments: list[str]):
        await self.history.insert_one({
            'channel_id': int(channelID),
            'message_id': int(messageID),
            'author_id': int(authorID),
            'author_name': authorName,
            'content': content,
            'attachments': attachments,
            'created_at': datetime.now(timezone.utc)
        })

class WorldChat(Cog_Extension):
    def __init__(self, bot: commands.Bot):
        super().__init__(bot)
        self.storage = WorldChatStorage()

    @commands.Cog.listener()
    async def on_ready(self):
        print(f'已載入「{__name__}」')

    @commands.Cog.listener()
    async def on_message(self, msg: discord.Message):
        '''
        如果使用者發送圖片，就不會再發送Embed
        '''
    
        if msg.author.bot: return
        channelID = msg.channel.id
        if not await self.storage.exists(channelID): return

        # 使用者圖片
        attachments = [
            attachment.url
            for attachment in msg.attachments
            if attachment.content_type and attachment.content_type.startswith('image/')
        ]

        eb = create_basic_embed(color=msg.author.color)

        for cnl in await self.storage.get_channels():
            try:
                if channelID == cnl: continue
                channel = self.bot.get_channel(cnl)

                '''i18n'''
                locale = channel.guild.preferred_locale.value if channel.guild else 'zh-TW'
                eb_template_str = self.bot.tree.translator.get_translate('send_world_chat', locale) # type: ignore
                eb_data = load_translated(eb_template_str)[0]
                field = eb_data['field'][0]
                field_name_template = field['name']
                field_value_template = field.get('value', '')
                ''''''
                field_name = field_name_template.format(author_name=msg.author.global_name)

                if attachments:
                    eb.add_field(name=field_name, value=field_value_template.format(count=len(attachments)), inline=True)
                    await channel.send(content="\n".join(attachments), embed=eb)
                else:
                    eb.add_field(name=field_name, value=msg.content, inline=True)
                    await channel.send(embed=eb)
            except TypeError:
                ...
            except Exception as e:
                print(f'An error occurred at world_chat: {e}')

        user_said = msg.content if not attachments else f"{f'{msg.content} | 'if msg.content else ''}{' '.join(attachments)}"

        await self.storage.add_history(channelID, msg.id, msg.author.id, msg.author.global_name, user_said, attachments) # ty: ignore[invalid-argument-type]

    @commands.hybrid_command(name=locale_str('world_chat'), description=locale_str('world_chat'))
    @app_commands.describe(是否取消=locale_str('world_chat_cancel'))
    @app_commands.choices(
        是否取消 = [
            discord.app_commands.Choice(name=locale_str('choice_world_chat_cancel_no'), value=1),
            discord.app_commands.Choice(name=locale_str('choice_world_chat_cancel_yes'), value=2)
        ]
    )
    @commands.has_permissions(administrator=True)
    async def setworldchannel(self, ctx: commands.Context, 是否取消: discord.app_commands.Choice[int] = None):
        if 是否取消 is not None:
            取消 = False if 是否取消.value==1 else True
        else: 取消 = False

        channelID = ctx.channel.id

        if 取消:
            if not await self.storage.exists(channelID): await ctx.send(await get_translate('send_world_chat_not_world_channel', ctx), ephemeral=True); return
            await self.storage.remove(channelID)
            await ctx.send(await get_translate('send_world_chat_cancelled', ctx))
        else:
            if await self.storage.exists(channelID): await ctx.send(await get_translate('send_world_chat_already_set', ctx)); return
            await self.storage.add(channelID, ctx.guild.id if ctx.guild else None)
            await ctx.send(await get_translate('send_world_chat_set_success', ctx))

    @commands.hybrid_command(name=locale_str('report_bad_image'), description=locale_str('report_bad_image'))
    @app_commands.describe(author=locale_str('report_bad_image_author'), 舉報原因=locale_str('report_bad_image_reason'))
    async def report(self, ctx: commands.Context, author: str, 舉報原因: str):
        channel = await self.bot.fetch_channel(bad_image_channel)
        now = time.strftime("%Y/%m/%d %H:%M:%S")
        '''i18n'''
        log_message_template = await get_translate('send_report_bad_image_log', channel.guild.preferred_locale.value if hasattr(channel.guild, 'preferred_locale') else 'zh-TW')
        ''''''
        log_message = log_message_template.format(
            guild_name=ctx.guild.name,
            reporter_name=ctx.author.global_name,
            now=now,
            author=author,
            reason=舉報原因,
            reporter_id=ctx.author.id
        )
        await channel.send(log_message)
        await ctx.send((await get_translate('send_report_bad_image_success', ctx)).format(author=author))


# async def setup(bot):
#     await bot.add_cog(WorldChat(bot))
