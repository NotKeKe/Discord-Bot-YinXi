"""`cmds/pjsk.py`：歌曲資訊 embed 的組裝。"""

from __future__ import annotations

import importlib
import re
from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from tests.helpers import (
    FakeCollection,
    last_call,
    make_channel,
    make_interaction,
    make_message,
)

ITEM = {
    "songName": "Test Song",
    "musicChartUrl": {"EASY": "https://sekai.best/easy", "NORMAL": "https://sekai.best/normal"},
    "musicDifficulty": {
        "EASY": {"level": 5, "noteCount": 100},
        "NORMAL": {"level": 10, "noteCount": 250},
    },
    "imageUrl": "https://sekai.best/cover.png",
    "musicVideoUrl": "https://youtu.be/video",
    "musicTag": ["tag-1", "tag-2"],
    "publishAt": 1700000000,
    "lyricist": "Lyricist",
    "composer": "Composer",
    "arranger": "Arranger",
}

TEMPLATE = (
    "{song_name}|{difficulty}|{image_url}|{video_url}|{music_tag}|{publish_at}|"
    "{lyricist}|{composer}|{arranger}"
)


def test_get_descrip_of_info_embed() -> None:
    module = importlib.import_module("cmds.pjsk")
    descrips: list[str] = []

    module.get_descrip_of_info_embed(ITEM, descrips, TEMPLATE)

    assert len(descrips) == 1
    rendered = descrips[0]
    assert rendered.startswith("Test Song|")
    assert "[EASY](https://sekai.best/easy) | Lv.5 | 🎵 100" in rendered
    assert "[NORMAL](https://sekai.best/normal) | Lv.10 | 🎵 250" in rendered
    assert "tag-1\ntag-2" in rendered
    assert rendered.endswith("|Lyricist|Composer|Arranger")
    assert re.search(r"\|2023-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\|", rendered)


def test_get_descrip_of_info_embed_appends() -> None:
    module = importlib.import_module("cmds.pjsk")
    descrips = ["existing"]

    module.get_descrip_of_info_embed(ITEM, descrips, TEMPLATE)

    assert len(descrips) == 2
    assert descrips[0] == "existing"


FUTURE_MS = 4102444800000
FUTURE_SECONDS = 4102444800
FUTURE_SONG = {
    "musicId": 123,
    "songName": "Future Song",
    "publishAt": FUTURE_MS,
}


@pytest.fixture
def module() -> Any:
    return importlib.import_module("cmds.pjsk")


@pytest.fixture
def cog(module: Any, bot: Any) -> Any:
    result = module.PJSK(bot)
    result.collection = FakeCollection()
    result.song_keep_collection = FakeCollection()
    return result


def test_publish_at_uses_epoch_and_taiwan_display(module: Any) -> None:
    assert module.publish_at_to_seconds(1798696800000) == 1798696800
    assert module.publish_at_to_seconds(1700000000) == 1700000000
    assert module.publish_at_to_seconds(0) == 0
    assert module.publish_at_to_seconds(None) is None
    assert module.format_publish_at(1798696800000) == "2026-12-31 14:00:00"
    assert module.format_publish_at(0) == "1970-01-01 08:00:00"


def test_song_keep_view_is_persistent(cog: Any, module: Any) -> None:
    view = cog._create_song_keep_view()

    assert view.timeout is None
    assert view.is_persistent()
    assert isinstance(view.children[0], discord.ui.Button)
    assert view.children[0].custom_id == module.SONG_KEEP_CUSTOM_ID


@pytest.mark.asyncio
async def test_send_song_notification_adds_button(cog: Any) -> None:
    channel = make_channel()
    message = make_message(channel=channel, message_id=5001)
    channel.send = AsyncMock(return_value=message)

    await cog._send_song_notification(channel, object(), FUTURE_SONG, "zh-TW")

    view = last_call(channel.send).kwargs["view"]
    assert view is not None
    assert view.is_persistent()
    assert view.children[0].label == "🔔 建立／取消提醒"
    record = last_call(cog.song_keep_collection.insert_one).args[0]
    assert record["channelID"] == channel.id
    assert record["messageID"] == message.id
    assert record["musicID"] == FUTURE_SONG["musicId"]


@pytest.mark.asyncio
async def test_send_song_notification_keeps_records_per_channel(cog: Any) -> None:
    for index in range(2):
        channel = make_channel(channel_id=2000 + index)
        message = make_message(channel=channel, message_id=6000 + index)
        channel.send = AsyncMock(return_value=message)

        await cog._send_song_notification(channel, object(), FUTURE_SONG, "zh-TW")

    records = [call.args[0] for call in cog.song_keep_collection.insert_one.await_args_list]
    assert {(record["channelID"], record["messageID"]) for record in records} == {
        (2000, 6000),
        (2001, 6001),
    }


@pytest.mark.asyncio
async def test_send_song_notification_omits_expired_button(cog: Any) -> None:
    channel = make_channel()
    message = make_message(channel=channel, message_id=5002)
    channel.send = AsyncMock(return_value=message)
    song = FUTURE_SONG | {"publishAt": 1700000000000}

    await cog._send_song_notification(channel, object(), song, "zh-TW")

    assert last_call(channel.send).kwargs["view"] is None
    cog.song_keep_collection.insert_one.assert_not_awaited()


@pytest.mark.asyncio
async def test_send_song_notification_removes_button_when_save_fails(cog: Any) -> None:
    channel = make_channel()
    message = make_message(channel=channel, message_id=5003)
    channel.send = AsyncMock(return_value=message)
    cog.song_keep_collection.insert_one = AsyncMock(side_effect=RuntimeError("database down"))

    await cog._send_song_notification(channel, object(), FUTURE_SONG, "zh-TW")

    message.edit.assert_awaited_once_with(view=None)


def setup_song_click(cog: Any, song: dict[str, Any], message_id: int = 7001) -> tuple[Any, Any, dict[str, Any]]:
    channel = make_channel()
    message = make_message(channel=channel, message_id=message_id)
    channel.fetch_message = AsyncMock(return_value=message)
    record = {"channelID": channel.id, "messageID": message.id, "musicID": song["musicId"]}
    cog.collection.find_one = AsyncMock(return_value=song)
    cog.song_keep_collection.find_one = AsyncMock(return_value=record)
    cog.bot.get_channel = MagicMock(return_value=channel)
    interaction = make_interaction(channel=channel, message=message)
    return interaction, message, record


@pytest.mark.asyncio
async def test_song_keep_click_creates_keep_with_exact_time(cog: Any, module: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    create = AsyncMock(return_value="new-uuid")
    cancel = AsyncMock(return_value=True)
    monkeypatch.setattr(module, "create_keep", create)
    monkeypatch.setattr(module, "cancel_keep", cancel)
    interaction, message, record = setup_song_click(cog, FUTURE_SONG)

    await cog._handle_song_keep_click(interaction)

    interaction.response.defer.assert_awaited_once_with(ephemeral=True)
    args = last_call(create).args
    assert args[0] is interaction
    assert args[1] == "Future Song"
    assert isinstance(args[2], datetime)
    assert args[2].timestamp() == FUTURE_SECONDS
    cancel.assert_not_awaited()
    cog.song_keep_collection.update_one.assert_awaited_once_with(
        {"channelID": record["channelID"], "messageID": record["messageID"]},
        {"$set": {f"keeps.{interaction.user.id}": "new-uuid"}},
    )
    message.edit.assert_not_awaited()


@pytest.mark.asyncio
async def test_song_keep_click_cancels_existing_keep(
    cog: Any, module: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    create = AsyncMock(return_value="new-uuid")
    cancel = AsyncMock(return_value=True)
    monkeypatch.setattr(module, "create_keep", create)
    monkeypatch.setattr(module, "cancel_keep", cancel)
    interaction, message, record = setup_song_click(cog, FUTURE_SONG)
    record["keeps"] = {str(interaction.user.id): "old-uuid"}

    await cog._handle_song_keep_click(interaction)

    cancel.assert_awaited_once_with(interaction, "old-uuid", interaction.channel.id)
    create.assert_not_awaited()
    cog.song_keep_collection.update_one.assert_awaited_once_with(
        {"channelID": record["channelID"], "messageID": record["messageID"]},
        {"$unset": {f"keeps.{interaction.user.id}": ""}},
    )
    assert last_call(interaction.followup.send).kwargs["ephemeral"] is True
    message.edit.assert_not_awaited()


@pytest.mark.asyncio
async def test_song_keep_click_recreates_after_stale_uuid(
    cog: Any, module: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    create = AsyncMock(return_value="new-uuid")
    cancel = AsyncMock(return_value=False)
    monkeypatch.setattr(module, "create_keep", create)
    monkeypatch.setattr(module, "cancel_keep", cancel)
    interaction, _, record = setup_song_click(cog, FUTURE_SONG)
    record["keeps"] = {str(interaction.user.id): "stale-uuid"}

    await cog._handle_song_keep_click(interaction)

    cancel.assert_awaited_once_with(interaction, "stale-uuid", interaction.channel.id)
    create.assert_awaited_once()
    assert cog.song_keep_collection.update_one.await_count == 2


@pytest.mark.asyncio
async def test_song_keep_click_expired_removes_button(
    cog: Any, module: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    create = AsyncMock(return_value="new-uuid")
    cancel = AsyncMock(return_value=True)
    monkeypatch.setattr(module, "create_keep", create)
    monkeypatch.setattr(module, "cancel_keep", cancel)
    interaction, message, record = setup_song_click(cog, FUTURE_SONG | {"publishAt": 1700000000000})

    await cog._handle_song_keep_click(interaction)

    create.assert_not_awaited()
    cancel.assert_not_awaited()
    message.edit.assert_awaited_once_with(view=None)
    cog.song_keep_collection.delete_one.assert_awaited_once_with({
        "channelID": record["channelID"],
        "messageID": record["messageID"],
    })
    assert last_call(interaction.followup.send).kwargs["ephemeral"] is True


@pytest.mark.asyncio
async def test_song_keep_click_without_record_is_rejected(
    cog: Any, module: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    create = AsyncMock(return_value="new-uuid")
    cancel = AsyncMock(return_value=True)
    monkeypatch.setattr(module, "create_keep", create)
    monkeypatch.setattr(module, "cancel_keep", cancel)
    channel = make_channel()
    message = make_message(channel=channel, message_id=7002)
    cog.song_keep_collection.find_one = AsyncMock(return_value=None)
    interaction = make_interaction(channel=channel, message=message)

    await cog._handle_song_keep_click(interaction)

    create.assert_not_awaited()
    cancel.assert_not_awaited()
    cog.collection.find_one.assert_not_awaited()
    interaction.response.defer.assert_awaited_once_with(ephemeral=True)
    assert last_call(interaction.followup.send).kwargs["ephemeral"] is True


@pytest.mark.asyncio
async def test_cleanup_removes_only_expired_song_keep(
    cog: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    expired_record = {"channelID": 2000, "messageID": 8001, "musicID": 1}
    active_record = {"channelID": 2000, "messageID": 8002, "musicID": 2}
    cog.song_keep_collection.docs = [expired_record, active_record]
    cog.collection.find_one = AsyncMock(side_effect=[
        FUTURE_SONG | {"musicId": 1, "publishAt": 1700000000000},
        FUTURE_SONG | {"musicId": 2},
    ])
    channel = make_channel()
    message = make_message(channel=channel, message_id=8001)
    channel.fetch_message = AsyncMock(return_value=message)
    monkeypatch.setattr(cog.bot, "get_channel", MagicMock(return_value=channel))

    await cog.cleanup_song_keep_buttons()

    message.edit.assert_awaited_once_with(view=None)
    cog.song_keep_collection.delete_one.assert_awaited_once_with({
        "channelID": 2000,
        "messageID": 8001,
    })


@pytest.mark.asyncio
async def test_missing_song_keep_message_deletes_record(cog: Any) -> None:
    record = {"channelID": 2000, "messageID": 8003, "musicID": 1}
    channel = make_channel()
    channel.fetch_message = AsyncMock(
        side_effect=discord.NotFound(MagicMock(status=404, reason="Not Found"), "message missing")
    )
    cog.bot.get_channel = MagicMock(return_value=channel)

    removed = await cog._remove_song_keep_button(record)

    assert removed is True
    cog.song_keep_collection.delete_one.assert_awaited_once()


@pytest.mark.asyncio
async def test_forbidden_song_keep_cleanup_keeps_record(cog: Any) -> None:
    record = {"channelID": 2000, "messageID": 8004, "musicID": 1}
    channel = make_channel()
    channel.fetch_message = AsyncMock(
        side_effect=discord.Forbidden(MagicMock(status=403, reason="Forbidden"), "no permission")
    )
    cog.bot.get_channel = MagicMock(return_value=channel)

    removed = await cog._remove_song_keep_button(record)

    assert removed is False
    cog.song_keep_collection.delete_one.assert_not_awaited()


def test_pjsk_keep_locales(translations: dict[str, dict[str, Any]]) -> None:
    for data in translations.values():
        components = data["components"]
        assert components["button_pjsk_keep_song"]
        assert components["send_pjsk_keep_song_expired"]
        assert components["send_pjsk_keep_song_unavailable"]
        assert components["send_pjsk_keep_song_cancelled"]
        assert "(TW)" in components["embed_pjsk_global_full_info"][0]["description"]
