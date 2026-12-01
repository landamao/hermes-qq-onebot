"""Receive path: which OneBot messages reach the Hermes gateway, and as what."""
import pytest

from onebot_fakes import (
    BOT_ID, BOT_NAME, GROUP, GROUP_CHAT, PRIVATE_CHAT, STRANGER, USER, async_wait_until, at, failed,
    group_message, media, private_message, reply, text)

BOT_CARD = {"get_group_member_info": {"card": BOT_NAME}}


async def test_group_mention_is_dispatched(napcat_adapter):
    h = await napcat_adapter(BOT_CARD)
    [event] = await h.inbound(group_message(at(BOT_ID), text(" 你好"), message_id=77))
    assert (event.text, event.message_id) == ("你好", "77")
    source = event.source
    assert (source.chat_id, source.chat_type, source.chat_name) == (GROUP_CHAT, "group", "测试群")
    assert (source.user_id, source.user_name) == (USER, "群友")


async def test_mention_after_a_leading_attachment_is_still_stripped(napcat_adapter, tmp_path):
    local = tmp_path / "1.png"
    local.write_bytes(b"x")
    image = media("image", "https://example.invalid/1.png", path=str(local), size=1)
    h = await napcat_adapter(BOT_CARD)
    [event] = await h.inbound(group_message(image, at(BOT_ID), text(" 你好")))
    assert event.text == f"[图片:file={local}] 你好"


async def test_events_pushed_by_napcat_reach_the_gateway(napcat_adapter):
    h = await napcat_adapter()
    await h.napcat.push(group_message(text("/status")))
    await async_wait_until(lambda: h.dispatched)
    assert [event.text for event in h.dispatched] == ["/status"]


async def test_group_chatter_without_a_trigger_is_ignored(napcat_adapter):
    h = await napcat_adapter()
    assert await h.inbound(group_message(text("大家好"))) == []
    assert await h.inbound(group_message(at("333"), text(" 你好"))) == []


async def test_mention_trigger_can_be_turned_off(napcat_adapter):
    h = await napcat_adapter(at_self_wake=False)
    assert await h.inbound(group_message(at(BOT_ID), text(" 你好"))) == []


async def test_private_message_needs_a_trigger_by_default(napcat_adapter):
    h = await napcat_adapter()
    assert await h.inbound(private_message(text("你好"))) == []


async def test_private_always_wake(napcat_adapter):
    h = await napcat_adapter(private_always_wake=True)
    [event] = await h.inbound(private_message(text("你好"), nickname="小明"))
    source = event.source
    assert (event.text, source.chat_id, source.chat_type, source.chat_name, source.user_name) == (
        "你好", PRIVATE_CHAT, "dm", "小明", "小明")


async def test_group_command_needs_no_mention(napcat_adapter):
    h = await napcat_adapter()
    [event] = await h.inbound(group_message(text("/model gpt-5")))
    assert event.text == "/model gpt-5"


async def test_private_command_needs_no_trigger(napcat_adapter):
    h = await napcat_adapter()
    [event] = await h.inbound(private_message(text("/status")))
    assert event.text == "/status"


@pytest.mark.parametrize("typed, sent", [
    ("/批准", "/approve"), ("/会话批准", "/approve session"), ("/一直批准", "/approve always"),
    ("/拒绝", "/deny"), ("/取消", "/cancel"), ("/状态", "/status"),
])
async def test_chinese_command_aliases(napcat_adapter, typed, sent):
    h = await napcat_adapter()
    [event] = await h.inbound(group_message(text(typed)))
    assert event.text == sent


async def test_custom_command_prefix_is_translated(napcat_adapter):
    h = await napcat_adapter(command_prefix="#")
    [model] = await h.inbound(group_message(text("#model gpt-5")))
    [approve] = await h.inbound(group_message(text("#批准")))
    assert (model.text, approve.text) == ("/model gpt-5", "/approve")
    assert await h.inbound(group_message(text("/model gpt-5"))) == []


async def test_keyword_trigger_strips_the_keyword(napcat_adapter):
    h = await napcat_adapter(mention_patterns=["^纳西妲[，,]?"])
    [event] = await h.inbound(group_message(text("纳西妲，今天天气如何")))
    assert event.text == "今天天气如何"


async def test_keyword_trigger_can_keep_the_keyword(napcat_adapter):
    h = await napcat_adapter(mention_patterns=["^纳西妲"], remove_matched=False)
    [event] = await h.inbound(group_message(text("纳西妲今天天气如何")))
    assert event.text == "纳西妲今天天气如何"


async def test_keyword_trigger_ignores_a_trailing_attachment(napcat_adapter, tmp_path):
    local = tmp_path / "notes.txt"
    local.write_text("x", encoding="utf-8")
    h = await napcat_adapter(mention_patterns=["看看$"])
    attachment = media("file", "https://example.invalid/notes.txt", path=str(local), size=1)
    [event] = await h.inbound(group_message(text("帮我看看"), attachment))
    assert event.text == f"帮我 [文件:file={local}]"


async def test_keyword_trigger_keeps_trailing_attachments_in_order(napcat_adapter, tmp_path):
    first, second = tmp_path / "1.txt", tmp_path / "2.txt"
    for local in (first, second):
        local.write_text("x", encoding="utf-8")
    h = await napcat_adapter(mention_patterns=["看看$"])
    attachments = [media("file", f"https://example.invalid/{f.name}", path=str(f), size=1) for f in (first, second)]
    [event] = await h.inbound(group_message(text("帮我看看"), *attachments))
    assert event.text == f"帮我 [文件:file={first}] [文件:file={second}]"


async def test_keyword_trigger_leaves_attachments_in_the_middle_intact(napcat_adapter, tmp_path, download_dir):
    # The keyword is also in the image's file name: only the typed text loses it, and the tag shows the download.
    source = tmp_path / "纳西妲.png"
    source.write_bytes(b"x")
    h = await napcat_adapter(mention_patterns=["纳西妲"])
    image = media("image", source.as_uri(), name="纳西妲.png", size=1)
    [event] = await h.inbound(group_message(text("纳西妲 看看"), image, text(" 这是谁")))
    assert event.text == f"看看 [图片:file={download_dir / '纳西妲.png'}] 这是谁"


async def test_keyword_trigger_ignores_leading_attachments_on_their_own_lines(napcat_adapter, tmp_path):
    # The blank line between the images must not stop them from being set aside before ^ is matched.
    first, second = tmp_path / "1.png", tmp_path / "2.png"
    for local in (first, second):
        local.write_bytes(b"x")
    h = await napcat_adapter(mention_patterns=["^纳西妲[，,]?"])
    images = [media("image", f"https://example.invalid/{f.name}", path=str(f), size=1) for f in (first, second)]
    [event] = await h.inbound(group_message(images[0], text("\n"), images[1], text("\n纳西妲，这是谁")))
    assert event.text == f"[图片:file={first}] [图片:file={second}] 这是谁"


async def test_message_that_is_only_the_keyword_is_dropped(napcat_adapter):
    h = await napcat_adapter(mention_patterns=["^纳西妲$"])
    assert await h.inbound(group_message(text("纳西妲"))) == []


async def test_attachment_on_disk_is_rendered_into_the_text(napcat_adapter, tmp_path):
    local = tmp_path / "notes.txt"
    local.write_text("x", encoding="utf-8")
    h = await napcat_adapter(private_always_wake=True)
    attachment = media("file", "https://example.invalid/notes.txt", path=str(local), size=1)
    [event] = await h.inbound(private_message(text("看看"), attachment))
    assert event.text == f"看看 [文件:file={local}]"


async def test_attachment_is_downloaded_before_dispatch(napcat_adapter, tmp_path, download_dir):
    source = tmp_path / "notes.txt"
    source.write_bytes(b"x")
    h = await napcat_adapter(private_always_wake=True)
    [event] = await h.inbound(private_message(media("file", source.as_uri(), name="notes.txt", size=1)))
    [downloaded] = download_dir.iterdir()
    assert event.text == f"[文件:file={downloaded}]"


async def test_reply_is_passed_as_reply_context(napcat_adapter):
    h = await napcat_adapter({**BOT_CARD, "get_msg": {"message": [text("原来的话")]}})
    [event] = await h.inbound(group_message(reply(42), at(BOT_ID), text(" 什么意思")))
    assert event.text == "什么意思"
    assert event.reply_to_message_id == "42"
    assert "原来的话" in event.reply_to_text


async def test_unfetchable_reply_still_dispatches(napcat_adapter):
    h = await napcat_adapter({**BOT_CARD, "get_msg": failed("消息不存在")})
    [event] = await h.inbound(group_message(reply(42), at(BOT_ID), text(" 什么意思")))
    assert event.reply_to_message_id == "42"
    assert "获取回复信息失败" in event.reply_to_text


async def test_unlisted_users_and_groups_are_dropped(napcat_adapter):
    h = await napcat_adapter(private_always_wake=True)
    assert await h.inbound(private_message(text("hi"), user_id=STRANGER)) == []
    assert await h.inbound(group_message(text("/status"), user_id=STRANGER)) == []
    assert await h.inbound(group_message(text("/status"), group_id="600")) == []


async def test_star_allows_any_user_in_an_allowed_group(napcat_adapter):
    h = await napcat_adapter(allowed_qqs="*")
    [event] = await h.inbound(group_message(text("/status"), user_id=STRANGER))
    assert event.source.user_id == STRANGER
    assert await h.inbound(group_message(text("/status"), user_id=STRANGER, group_id="600")) == []


async def test_bot_own_messages_are_ignored(napcat_adapter):
    h = await napcat_adapter(allowed_qqs="*")
    assert await h.inbound(group_message(text("/status"), user_id=BOT_ID)) == []


async def test_dispatched_group_message_gets_a_reaction(napcat_adapter):
    h = await napcat_adapter(emoji_ids="66", private_always_wake=True)
    await h.inbound(group_message(text("/status"), message_id=88))
    await h.inbound(private_message(text("你好"), message_id=89))
    assert h.napcat.calls_of("set_msg_emoji_like") == [{"message_id": "88", "emoji_id": "66", "set": True}]


async def test_malformed_event_is_contained(napcat_adapter):
    h = await napcat_adapter()
    broken = group_message(text("/status"))
    broken["message"] = [{"type": "text"}]
    assert await h.inbound(broken) == []
    [event] = await h.inbound(group_message(text("/status")))
    assert event.text == "/status"
