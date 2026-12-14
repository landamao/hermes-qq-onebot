"""Approval prompts in groups: the bot adds shortcut reactions, a user's reaction answers the prompt."""
import pytest

from onebot_fakes import BOT_ID, GROUP_CHAT, PRIVATE_CHAT, STRANGER, USER, emoji_like

# Hermes' zh approval prompt, shortened.
FULL_PROMPT = "⚠️ 需要批准\n\n回复 `/approve` 运行一次，`/approve session` 在本会话剩余时间内允许此模式，`/approve always` 永久允许，或 `/deny` 取消。"
ONCE_PROMPT = "⚠️ 需要批准\n\n回复 `/approve` 运行一次，或 `/deny` 取消。"
ALL_SHORTCUTS = ["478", "479", "324", "320"]


async def post_prompt(h, prompt: str, shortcuts: int) -> str:
    """Send a marked approval prompt; return its message id after shortcut reactions."""
    result = await h.adapter.send(GROUP_CHAT, prompt, metadata={"is_approval_prompt": True})
    assert result.success
    await h.napcat.wait_for_calls("set_msg_emoji_like", shortcuts)
    return result.message_id


async def test_group_prompt_gets_a_legend_and_shortcut_reactions(napcat_adapter):
    h = await napcat_adapter()
    result = await h.adapter.send(GROUP_CHAT, FULL_PROMPT, metadata={"is_approval_prompt": True})
    [sent] = h.napcat.calls_of("send_group_msg")
    assert sent["message"].startswith(FULL_PROMPT)
    legend = sent["message"][len(FULL_PROMPT):]
    assert all(f"[CQ:face,id={emoji}]" in legend for emoji in ALL_SHORTCUTS)
    reactions = await h.napcat.wait_for_calls("set_msg_emoji_like", 4)
    assert reactions == [{"message_id": result.message_id, "emoji_id": emoji, "set": True} for emoji in ALL_SHORTCUTS]


async def test_prompt_without_a_session_option_has_no_session_shortcut(napcat_adapter):
    h = await napcat_adapter()
    await h.adapter.send(GROUP_CHAT, ONCE_PROMPT, metadata={"is_approval_prompt": True})
    [sent] = h.napcat.calls_of("send_group_msg")
    assert "[CQ:face,id=324]" not in sent["message"]
    reactions = await h.napcat.wait_for_calls("set_msg_emoji_like", 3)
    assert [reaction["emoji_id"] for reaction in reactions] == ["478", "479", "320"]


async def test_private_prompt_is_sent_unchanged(napcat_adapter):
    h = await napcat_adapter()
    await h.adapter.send(PRIVATE_CHAT, ONCE_PROMPT, metadata={"is_approval_prompt": True})
    assert h.napcat.calls_of("send_private_msg") == [{"user_id": USER, "message": ONCE_PROMPT}]


async def test_approval_words_in_regular_text_do_not_enable_shortcuts(napcat_adapter):
    h = await napcat_adapter()
    await h.adapter.send(GROUP_CHAT, "文档里提到了 /approve 和 /always。")
    assert h.napcat.calls_of("set_msg_emoji_like") == []
    [sent] = h.napcat.calls_of("send_group_msg")
    assert "[CQ:face" not in sent["message"]


@pytest.mark.parametrize("emoji, command", [
    ("478", "/approve"), ("479", "/deny"), ("324", "/approve session"), ("320", "/approve always"),
])
async def test_reaction_answers_the_prompt(napcat_adapter, emoji, command):
    h = await napcat_adapter()
    message_id = await post_prompt(h, FULL_PROMPT, 4)
    [event] = await h.inbound(emoji_like(message_id, emoji))
    assert event.text == command
    assert (event.source.chat_id, event.source.chat_type, event.source.user_id) == (GROUP_CHAT, "group", USER)


@pytest.mark.parametrize("prompt, emoji, command", [
    ("继续执行？回复 /approve 继续，或 /cancel 放弃。", "479", "/cancel"),
    ("回复 /approve 执行一次，或 /always 总是允许。", "320", "/always"),
], ids=["cancel", "always"])
async def test_reaction_follows_the_prompt_wording(napcat_adapter, prompt, emoji, command):
    h = await napcat_adapter()
    message_id = await post_prompt(h, prompt, 3)
    [event] = await h.inbound(emoji_like(message_id, emoji))
    assert event.text == command


async def test_prompt_is_answered_once(napcat_adapter):
    h = await napcat_adapter()
    message_id = await post_prompt(h, ONCE_PROMPT, 3)
    [event] = await h.inbound(emoji_like(message_id, "478"))
    assert event.text == "/approve"
    assert await h.inbound(emoji_like(message_id, "479")) == []


async def test_only_allowed_users_can_answer(napcat_adapter):
    h = await napcat_adapter()
    message_id = await post_prompt(h, ONCE_PROMPT, 3)
    assert await h.inbound(emoji_like(message_id, "478", user_id=STRANGER)) == []
    [event] = await h.inbound(emoji_like(message_id, "478"))
    assert event.source.user_id == USER


async def test_bot_own_shortcut_reactions_do_not_answer(napcat_adapter):
    h = await napcat_adapter(allowed_qqs="*")
    message_id = await post_prompt(h, ONCE_PROMPT, 3)
    assert await h.inbound(emoji_like(message_id, "478", user_id=BOT_ID)) == []


async def test_unrelated_reactions_are_ignored(napcat_adapter):
    h = await napcat_adapter()
    message_id = await post_prompt(h, ONCE_PROMPT, 3)
    assert await h.inbound(emoji_like(message_id, "66")) == []
    assert await h.inbound(emoji_like(424242, "478")) == []
    other_notice = {**emoji_like(message_id, "478"), "notice_type": "group_recall"}
    assert await h.inbound(other_notice) == []
    [event] = await h.inbound(emoji_like(message_id, "478"))
    assert event.text == "/approve"
