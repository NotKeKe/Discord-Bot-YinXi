import discord
from discord.ext import commands
from typing import Optional

from motor.motor_asyncio import AsyncIOMotorCollection

from core.functions import mongo_db_client, create_basic_embed, math_round
from core.translator import locale_str, load_translated, get_translate
from core.classes import Cog_Extension, get_bot

db_key = 'counting'

example_data = {
    '123456789': {
        'user': 1516546515,
        'count': 0
    }
}

class CountingStorage:
    """數數接龍的資料存取層。

    之後若要更換資料庫，只要改寫這個類別，Counting 不必跟著改。
    文件格式: {'_id': 頻道ID(int), 'user': 上一次發話者ID, 'count': 目前數字}
    """

    def __init__(self, collection: AsyncIOMotorCollection = mongo_db_client[db_key]['channels']):
        self.collection = collection

    async def get(self, channelID: str) -> Optional[dict[str, int]]:
        doc = await self.collection.find_one({'_id': int(channelID)})
        if doc is None: return None
        return {
            'user': doc.get('user', 0),
            'count': doc.get('count', 0)
        }

    async def set(self, channelID: str, userID: int, count: int):
        await self.collection.update_one(
            {'_id': int(channelID)},
            {'$set': {'user': userID, 'count': count}},
            upsert=True
        )

    async def delete(self, channelID: str):
        await self.collection.delete_one({'_id': int(channelID)})

class Counting(Cog_Extension):
    def __init__(self, bot: commands.Bot):
        super().__init__(bot)
        self.storage = CountingStorage()

    async def cog_load(self):
        print(f'已載入「{__name__}」')

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot: return
        if not message.content: return
        try: 
            content = float(message.content.strip())
            content = int(math_round(content))
        except: return
        channelID = str(message.channel.id)
        channel_data = await self.storage.get(channelID)
        if channel_data is None: return

        preUserID = channel_data['user']
        count = channel_data['count']
        eb = None
        userID = message.author.id

        bot = get_bot()
        '''i18n'''
        locale = message.guild.preferred_locale.value if message.guild else 'zh-TW'
        eb_template_str = bot.tree.translator.get_translate('embed_counting_error', locale) # type: ignore
        eb_data = load_translated(eb_template_str)[0]
        ''''''

        if preUserID == userID:
            if str(content) == '6': return
            await message.add_reaction('⚠️')
            eb = create_basic_embed(eb_data.get('double_input'), color=message.author.color, time=False)
            userID = 0
            count = 0
        elif count == 0 and content != 1:
            if str(content) == '6': return
            await message.add_reaction('⚠️')
            eb = create_basic_embed(eb_data.get('wrong_start').format(content=content), color=message.author.color, time=False)
            userID = 0
            count = 0
        elif content > count + 100: # 使用者輸入過大的數字
            await message.add_reaction('⚠️')
            eb = create_basic_embed(eb_data.get('too_large').format(content=content), color=message.author.color, time=False)
        elif content < count - 100:
            await message.add_reaction('⚠️')
            eb = create_basic_embed(eb_data.get('too_small').format(content=content), color=message.author.color, time=False)
        elif content != count + 1: # 使用者數錯
            if str(content) == '6': return
            await message.add_reaction('❌')
            eb = create_basic_embed(eb_data.get('wrong_number').format(content=content, next_count=count+1), color=message.author.color, time=False)
            userID = 0
            count = 0
        else: # 正常情況
            count += 1
            await message.add_reaction('✅')
        
        await self.storage.set(channelID, userID, count)
        if eb:
            await message.channel.send(message.author.mention, embed=eb)

    @commands.hybrid_command(name=locale_str('counting'), description=locale_str('counting'), aliases=['count'])
    async def counting(self, ctx: commands.Context):
        async with ctx.typing():
            '''i18n'''
            remove_success_str = await get_translate('send_counting_remove_success', ctx)
            set_success_str = await get_translate('send_counting_set_success', ctx)
            ''''''

            channelID = str(ctx.channel.id)
            if await self.storage.get(channelID) is not None:
                await self.storage.delete(channelID)
                return await ctx.send(remove_success_str)

            await self.storage.set(channelID, 0, 0)
            await ctx.send(set_success_str)

async def setup(bot):
    await bot.add_cog(Counting(bot))
