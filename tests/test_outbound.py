"""Send path, chat lookups and the connection status the adapter reports to Hermes."""
from onebot_fakes import (
    GROUP, GROUP_CHAT, PRIVATE_CHAT, USER, async_wait_until, failed, group_message, text)


async def test_send_to_a_group(napcat_adapter):
    h = await napcat_adapter({"send_group_msg": {"message_id": 4242}})
    result = await h.adapter.send(GROUP_CHAT, "你好 [CQ:face,id=66]")
    assert (result.success, result.message_id) == (True, "4242")
    assert h.napcat.calls_of("send_group_msg") == [{"group_id": GROUP, "message": "你好 [CQ:face,id=66]"}]


async def test_send_to_a_private_chat(napcat_adapter):
    h = await napcat_adapter()
    result = await h.adapter.send(PRIVATE_CHAT, "你好")
    assert result.success
    assert h.napcat.calls_of("send_private_msg") == [{"user_id": USER, "message": "你好"}]


async def test_send_to_a_chat_seen_in_an_inbound_message(napcat_adapter):
    h = await napcat_adapter()
    await h.inbound(group_message(text("/status"), group_name="测试群"))
    await h.adapter.send(GROUP_CHAT, "收到")
    assert h.napcat.calls_of("send_group_msg") == [{"group_id": GROUP, "message": "收到"}]
    assert h.napcat.calls_of("get_group_info") == []


async def test_send_to_an_unknown_chat_fails(napcat_adapter):
    h = await napcat_adapter()
    result = await h.adapter.send("telegram_123", "hi")
    assert (result.success, result.retryable) == (False, False)
    assert h.napcat.calls_of("send_group_msg") == h.napcat.calls_of("send_private_msg") == []


async def test_rejected_send_is_not_retryable(napcat_adapter):
    h = await napcat_adapter({"send_group_msg": failed("群不存在")})
    result = await h.adapter.send(GROUP_CHAT, "hi")
    assert (result.success, result.error, result.retryable) == (False, "群不存在", False)


async def test_send_while_napcat_is_offline_is_retryable(make_adapter):
    adapter = make_adapter()
    await adapter.connect()
    adapter.ws.等待连接秒数 = 0.05
    try:
        result = await adapter.send(GROUP_CHAT, "hi")
    finally:
        await adapter.disconnect()
    assert (result.success, result.retryable) == (False, True)


async def test_chat_info_for_a_group(napcat_adapter):
    h = await napcat_adapter({"get_group_info": {"group_name": "测试群"}})
    assert await h.adapter.get_chat_info(GROUP_CHAT) == {"name": "测试群", "type": "group", "chat_id": GROUP_CHAT}


async def test_chat_info_names_a_private_chat_after_the_user(napcat_adapter):
    h = await napcat_adapter({"get_stranger_info": {"nickname": "小明"}})
    info = await h.adapter.get_chat_info(PRIVATE_CHAT)
    assert (info["name"], info["chat_id"]) == ("小明", PRIVATE_CHAT)


async def test_chat_info_falls_back_to_a_generic_name(napcat_adapter):
    h = await napcat_adapter({"get_group_info": failed("群不存在")})
    assert (await h.adapter.get_chat_info(GROUP_CHAT))["name"] == f"QQ群{GROUP}"


async def test_status_follows_the_napcat_connection(make_adapter, napcat_client, runtime_states):
    adapter = make_adapter()
    await adapter.connect()
    try:
        assert (adapter.is_connected, runtime_states) == (False, ["retrying"])
        napcat = napcat_client(adapter.ws)
        await napcat.start()
        await async_wait_until(lambda: adapter.is_connected)
        assert runtime_states[-1] == "connected"
        await napcat.close()
        await async_wait_until(lambda: not adapter.is_connected)
        assert runtime_states[-1] == "retrying"
    finally:
        await adapter.disconnect()
    assert runtime_states[-1] == "disconnected"


def test_local_paths_in_replies_stay_text_by_default(make_adapter, tmp_path):
    local = tmp_path / "report.pdf"
    local.write_bytes(b"%PDF-1.7")
    content = f"报告在 {local}"
    assert make_adapter().extract_local_files(content) == ([], content)


def test_local_paths_in_replies_are_extracted_when_enabled(make_adapter, tmp_path):
    local = tmp_path / "report.pdf"
    local.write_bytes(b"%PDF-1.7")
    assert make_adapter(auto_send_local_files=True).extract_local_files(f"报告在 {local}") == ([str(local)], "报告在")
