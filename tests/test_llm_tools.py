"""LLM tools: argument checks and the OneBot requests they make through the running adapter."""
import asyncio
import json

import pytest

from hermes_qq_onebot import adapter as adapter_module
from hermes_qq_onebot.llm_tools import tool_call_action, tool_send_message
from onebot_fakes import GROUP, USER, failed

SEND_TO_GROUP = {"target_type": "group", "target_id": GROUP, "message": "你好"}


def error_of(result: str) -> str | None:
    payload = json.loads(result)
    return payload.get("error") if isinstance(payload, dict) else None


@pytest.fixture
async def tool_adapter(napcat_adapter, monkeypatch):
    """A connected adapter registered as the one the tools use."""

    async def start(handlers=None, **extra):
        h = await napcat_adapter(handlers, **extra)
        monkeypatch.setattr(adapter_module, "适配器实例", h.adapter)
        return h

    return start


@pytest.mark.parametrize("override, field", [
    ({"target_type": "channel"}, "target_type"),
    ({"target_id": " "}, "target_id"),
    ({"message": ""}, "message"),
])
async def test_send_tool_checks_its_arguments(override, field):
    assert field in error_of(await tool_send_message({**SEND_TO_GROUP, **override}))


async def test_send_tool_needs_a_running_adapter():
    assert "未初始化" in error_of(await tool_send_message(SEND_TO_GROUP))


async def test_send_tool_sends_to_a_group(tool_adapter):
    h = await tool_adapter({"send_group_msg": {"message_id": 4242}})
    result = await tool_send_message({**SEND_TO_GROUP, "message": "[CQ:face,id=66] 你好"})
    assert error_of(result) is None and "4242" in result
    assert h.napcat.calls_of("send_group_msg") == [
        {"group_id": GROUP, "message": "[CQ:face,id=66] 你好", "auto_escape": False}]


async def test_send_tool_sends_to_a_private_chat(tool_adapter):
    h = await tool_adapter()
    result = await tool_send_message({"target_type": "Private", "target_id": USER, "message": "你好"})
    assert error_of(result) is None
    assert h.napcat.calls_of("send_private_msg") == [{"user_id": USER, "message": "你好", "auto_escape": False}]


@pytest.mark.parametrize("flag, auto_escape", [(True, True), ("true", True), ("1", True), (False, False), ("no", False)])
async def test_send_tool_auto_escape_flag(tool_adapter, flag, auto_escape):
    h = await tool_adapter()
    await tool_send_message({**SEND_TO_GROUP, "auto_escape": flag})
    [sent] = h.napcat.calls_of("send_group_msg")
    assert sent["auto_escape"] is auto_escape


async def test_send_tool_works_from_a_worker_threads_event_loop(tool_adapter, napcat_platform):
    """Hermes runs async tool handlers on a worker thread's own loop, which is gone once the call returns;
    the quick-approval reactions the send schedules must still happen."""
    h = await tool_adapter()
    [handler] = [tool["handler"] for tool in napcat_platform.tools if tool["name"] == "send_onebot_message"]
    args = {**SEND_TO_GROUP, "message": "需要授权：/approve 或 /deny"}
    result = await asyncio.wait_for(asyncio.to_thread(asyncio.run, handler(args)), 5)
    assert error_of(result) is None
    reactions = await h.napcat.wait_for_calls("set_msg_emoji_like", 3)
    assert [reaction["emoji_id"] for reaction in reactions] == ["478", "479", "320"]


async def test_send_tool_reports_a_rejected_send(tool_adapter):
    await tool_adapter({"send_group_msg": failed("群不存在")})
    assert "群不存在" in error_of(await tool_send_message(SEND_TO_GROUP))


async def test_action_tool_needs_an_action():
    assert "action" in error_of(await tool_call_action({"action": " "}))


async def test_action_tool_needs_a_running_adapter():
    assert "未初始化" in error_of(await tool_call_action({"action": "get_status"}))


async def test_action_tool_calls_onebot(tool_adapter):
    h = await tool_adapter({"get_status": {"online": True, "good": True}})
    result = await tool_call_action({"action": "get_status", "params": {"no_cache": True}})
    assert error_of(result) is None and "online" in result
    assert h.napcat.calls_of("get_status") == [{"no_cache": True}]


async def test_action_tool_reports_onebot_errors(tool_adapter):
    await tool_adapter({"delete_msg": failed("消息不存在")})
    assert "消息不存在" in error_of(await tool_call_action({"action": "delete_msg", "params": {"message_id": 1}}))
