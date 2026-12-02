"""`cmds/world_chat.py`：跨頻道同步與世界頻道設定（用假的 storage 代替 MongoDB）。"""

from __future__ import annotations

import importlib
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Iterator
from unittest.mock import AsyncMock, MagicMock

import pytest
from discord import app_commands

from tests.helpers import FakeCollection, make_channel, make_guild, make_message, make_user
from tests.helpers import last_call

WORLD_CHANNEL_ID = 2000
OTHER_CHANNEL_IDS = (3001, 3002)


class FakeWorldChatStorage:
    """`WorldChatStorage` 的 in-memory 版本，語意相同：頻道以 `_id` 為 key。"""

    def __init__(self, channel_ids: list[int] | None = None) -> None:
        self.channels: dict[int, dict[str, Any]] = {}
        for channel_id in channel_ids or []:
            self.channels[channel_id] = {
                "guild_id": None,
                "created_at": datetime.now(timezone.utc),
            }
        self.history: list[dict[str, Any]] = []

    async def exists(self, channelID: int) -> bool:
        return channelID in self.channels

    async def get_channels(self) -> list[int]:
        return list(self.channels)

    async def add(self, channelID: int, guildID: int | None) -> None:
        self.channels.setdefault(
            channelID,
            {"created_at": datetime.now(timezone.utc)},
        )
        self.channels[channelID]["guild_id"] = guildID

    async def remove(self, channelID: int) -> None:
        self.channels.pop(channelID, None)

    async def add_history(
        self,
        channelID: int,
        messageID: int,
        authorID: int,
        authorName: str,
        content: str,
        attachments: list[str],
    ) -> None:
        self.history.append(
            {
                "channel_id": channelID,
                "message_id": messageID,
                "author_id": authorID,
                "author_name": authorName,
                "content": content,
                "attachments": attachments,
                "created_at": datetime.now(timezone.utc),
            }
        )


@pytest.fixture
def module() -> Any:
    return importlib.import_module("cmds.world_chat")


@pytest.fixture
def world(module: Any, bot: Any) -> Iterator[Any]:
    cog = module.WorldChat(bot)
    cog.storage = FakeWorldChatStorage([WORLD_CHANNEL_ID, *OTHER_CHANNEL_IDS])
    yield cog


def _sync_targets(bot: Any, guild: Any) -> dict[int, Any]:
    targets = {channel_id: make_channel(channel_id, guild=guild) for channel_id in OTHER_CHANNEL_IDS}
    bot.get_channel = MagicMock(side_effect=lambda channel_id: targets.get(channel_id))
    return targets


@pytest.mark.asyncio
async def test_bot_message_is_ignored(world: Any, bot: Any) -> None:
    guild = make_guild()
    targets = _sync_targets(bot, guild)
    message = make_message("hi", make_user(bot=True), channel=make_channel(WORLD_CHANNEL_ID, guild=guild), guild=guild)

    await world.on_message(message)

    for channel in targets.values():
        channel.send.assert_not_awaited()
    assert world.storage.history == []


@pytest.mark.asyncio
async def test_message_outside_world_chat_is_ignored(world: Any, bot: Any) -> None:
    guild = make_guild()
    targets = _sync_targets(bot, guild)
    message = make_message("hi", channel=make_channel(9999, guild=guild), guild=guild)

    await world.on_message(message)

    for channel in targets.values():
        channel.send.assert_not_awaited()
    assert world.storage.history == []


@pytest.mark.asyncio
async def test_message_is_forwarded_to_other_channels(
    world: Any, module: Any, bot: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    guild = make_guild()
    targets = _sync_targets(bot, guild)
    author = make_user(global_name="Alice")
    message = make_message(
        "hello world",
        author,
        channel=make_channel(WORLD_CHANNEL_ID, guild=guild),
        guild=guild,
    )

    await world.on_message(message)

    for channel in targets.values():
        channel.send.assert_awaited_once()
        embed = channel.send.await_args_list[0].kwargs["embed"]
        assert "Alice" in embed.fields[0].name
        assert embed.fields[0].value == "hello world"
    assert len(world.storage.history) == 1
    assert world.storage.history[0]["author_name"] == "Alice"
    assert world.storage.history[0]["content"] == "hello world"


@pytest.mark.asyncio
async def test_image_attachments_are_forwarded_in_one_message(
    world: Any, module: Any, bot: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    guild = make_guild()
    targets = _sync_targets(bot, guild)
    attachment = SimpleNamespace(url="https://cdn.example/a.png", content_type="image/png")
    author = make_user(global_name="Alice")
    message = make_message(
        "",
        author,
        channel=make_channel(WORLD_CHANNEL_ID, guild=guild),
        guild=guild,
        attachments=[attachment],
    )

    await world.on_message(message)

    for channel in targets.values():
        channel.send.assert_awaited_once()
        kwargs = last_call(channel.send).kwargs
        embed = kwargs["embed"]
        assert kwargs["content"] == attachment.url
        assert "Alice" in embed.fields[0].name
        assert "1" in embed.fields[0].value
    assert len(world.storage.history) == 1
    assert world.storage.history[0]["content"] == attachment.url
    assert world.storage.history[0]["attachments"] == [attachment.url]


@pytest.mark.asyncio
async def test_message_history_is_recorded(
    world: Any, module: Any, bot: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    guild = make_guild()
    _sync_targets(bot, guild)
    message = make_message(
        "hello world",
        make_user(global_name="Alice"),
        channel=make_channel(WORLD_CHANNEL_ID, guild=guild),
        guild=guild,
        message_id=1234567890123,
    )

    await world.on_message(message)

    assert len(world.storage.history) == 1
    record = world.storage.history[0]
    assert record["channel_id"] == WORLD_CHANNEL_ID
    assert record["message_id"] == 1234567890123
    assert record["author_name"] == "Alice"
    assert record["content"] == "hello world"


@pytest.mark.asyncio
async def test_setworldchannel_adds_channel(
    world: Any, module: Any, bot: Any, ctx_factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.storage.channels = {}
    ctx = ctx_factory(channel_id=WORLD_CHANNEL_ID)

    await world.setworldchannel.callback(world, ctx, 是否取消=None)

    assert WORLD_CHANNEL_ID in world.storage.channels
    ctx.send.assert_awaited_once()


@pytest.mark.asyncio
async def test_setworldchannel_already_set(
    world: Any, module: Any, bot: Any, ctx_factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = ctx_factory(channel_id=WORLD_CHANNEL_ID)

    await world.setworldchannel.callback(world, ctx, 是否取消=None)

    assert list(world.storage.channels).count(WORLD_CHANNEL_ID) == 1
    ctx.send.assert_awaited_once()


@pytest.mark.asyncio
async def test_setworldchannel_cancel(
    world: Any, module: Any, bot: Any, ctx_factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = ctx_factory(channel_id=WORLD_CHANNEL_ID)

    await world.setworldchannel.callback(world, ctx, 是否取消=SimpleNamespace(value=2))

    assert WORLD_CHANNEL_ID not in world.storage.channels
    ctx.send.assert_awaited_once()


@pytest.mark.asyncio
async def test_setworldchannel_cancel_not_a_world_channel(
    world: Any, module: Any, bot: Any, ctx_factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = ctx_factory(channel_id=9999)

    await world.setworldchannel.callback(world, ctx, 是否取消=SimpleNamespace(value=2))

    ctx.send.assert_awaited_once()


@pytest.mark.asyncio
async def test_report_bad_image_sends_log(world: Any, bot: Any, ctx_factory: Any) -> None:
    log_channel = make_channel(7777, guild=make_guild())
    bot.fetch_channel = AsyncMock(return_value=log_channel)
    ctx = ctx_factory()

    await world.report.callback(world, ctx, author="Bob", 舉報原因="inappropriate")

    log_channel.send.assert_awaited_once()
    log_message = last_call(log_channel.send).args[0]
    assert "Bob" in log_message
    assert "inappropriate" in log_message
    ctx.send.assert_awaited_once()


@pytest.mark.asyncio
async def test_storage_maps_channel_and_history_to_mongodb_documents() -> None:
    module = importlib.import_module("cmds.world_chat")

    channels = FakeCollection(docs=[{"_id": WORLD_CHANNEL_ID}, {"_id": 3001}])
    history = FakeCollection()
    storage = module.WorldChatStorage(channels, history)  # ty: ignore[invalid-argument-type]

    channels.find_one = AsyncMock(return_value={"_id": WORLD_CHANNEL_ID})
    assert await storage.exists(WORLD_CHANNEL_ID) is True
    channels.find_one.assert_awaited_once_with({"_id": WORLD_CHANNEL_ID})

    assert await storage.get_channels() == [WORLD_CHANNEL_ID, 3001]

    await storage.add(WORLD_CHANNEL_ID, 3000)
    channels.update_one.assert_awaited_once()
    update_call = last_call(channels.update_one)
    query, update = update_call.args
    assert query == {"_id": WORLD_CHANNEL_ID}
    assert update["$set"] == {"guild_id": 3000}
    assert isinstance(update["$setOnInsert"]["created_at"], datetime)
    assert update_call.kwargs == {"upsert": True}

    await storage.remove(WORLD_CHANNEL_ID)
    channels.delete_one.assert_awaited_once_with({"_id": WORLD_CHANNEL_ID})

    await storage.add_history(
        WORLD_CHANNEL_ID,
        1234567890123,
        111,
        "Alice",
        "hello world",
        ["https://cdn.example/a.png"],
    )
    history.insert_one.assert_awaited_once()
    doc = last_call(history.insert_one).args[0]
    assert doc["channel_id"] == WORLD_CHANNEL_ID
    assert doc["message_id"] == 1234567890123
    assert doc["author_id"] == 111
    assert doc["author_name"] == "Alice"
    assert doc["content"] == "hello world"
    assert doc["attachments"] == ["https://cdn.example/a.png"]
    assert isinstance(doc["created_at"], datetime)
