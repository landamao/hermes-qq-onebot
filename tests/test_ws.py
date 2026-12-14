"""ws: the reverse-WebSocket server NapCat dials, and OneBot API calls over it."""
import asyncio
import logging
from concurrent.futures import Future
from threading import Thread

import pytest

from hermes_qq_onebot.utils import logger
from hermes_qq_onebot.ws import Result
from onebot_fakes import (
    BOT_ID, BOT_NAME, GROUP, STRANGER, USER, async_wait_until, failed, heartbeat, private_message, text)


@pytest.fixture
def plugin_errors(caplog, monkeypatch):
    """Messages the plugin logs at ERROR or above. Its logger doesn't propagate, so caplog can't see it otherwise."""
    monkeypatch.setattr(logger, "propagate", True)
    return lambda: [r.getMessage() for r in caplog.records if r.name == logger.name and r.levelno >= logging.ERROR]


@pytest.fixture(params=[False, True], ids=["normal-loop", "debug-loop"])
async def tool_loop(request):
    """An event loop running on another thread, standing in for the one Hermes runs an async tool on.

    In debug mode asyncio raises when another thread schedules work on the loop without call_soon_threadsafe.
    """
    ready = Future()

    async def run():
        shutdown = asyncio.Event()
        ready.set_result((asyncio.get_running_loop(), shutdown))
        await shutdown.wait()

    thread = Thread(target=lambda: asyncio.run(run(), debug=request.param))
    thread.start()
    loop, shutdown = await asyncio.wrap_future(ready)
    try:
        yield loop
    finally:
        loop.call_soon_threadsafe(shutdown.set)
        await asyncio.to_thread(thread.join)


def tool_call(loop, ws, action="get_status", *, timeout=10, started=None):
    """Call 调用API on ``loop`` as a tool would; ``started`` is set once the call begins there."""
    caller = asyncio.get_running_loop()

    async def invoke():
        if started is not None:
            caller.call_soon_threadsafe(started.set)
        return await ws.调用API(action, {}, 超时秒数=timeout)

    return asyncio.wrap_future(asyncio.run_coroutine_threadsafe(invoke(), loop))


async def test_login_identifies_the_bot(onebot):
    link = await onebot()
    assert (link.ws.bot_id, link.ws.bot_name, link.ws.已连接) == (int(BOT_ID), BOT_NAME, True)


@pytest.mark.parametrize("token_in_query", [False, True], ids=["bearer-header", "access-token-query"])
async def test_matching_token_is_accepted(ws_server, napcat_client, token_in_query):
    server = await ws_server(token="s3cret")
    napcat = napcat_client(server.ws, token="s3cret")
    await napcat.start(token_in_query=token_in_query)
    await async_wait_until(lambda: server.ws.bot_id is not None)


@pytest.mark.parametrize("token", ["wrong", ""], ids=["wrong-token", "no-token"])
async def test_bad_or_missing_token_is_rejected(ws_server, napcat_client, token):
    server = await ws_server(token="s3cret")
    napcat = napcat_client(server.ws, token=token)
    await napcat.start()
    assert await napcat.wait_closed() == 1008
    assert (server.ws.已连接, napcat.requests) == (False, [])


async def test_non_ascii_token_is_checked_like_any_other(ws_server, napcat_client):
    server = await ws_server(token="令牌")
    wrong = napcat_client(server.ws, token="wrong")
    await wrong.start()
    assert await wrong.wait_closed() == 1008
    await napcat_client(server.ws, token="令牌").start()
    await async_wait_until(lambda: server.ws.bot_id is not None)


async def test_events_reach_the_handler(onebot):
    link = await onebot()
    event = private_message(text("hi"))
    await link.napcat.push(event)
    await async_wait_until(lambda: link.events)
    assert link.events == [event]


async def test_malformed_frames_are_skipped(onebot, plugin_errors):
    link = await onebot()
    for frame in ("not json", "null", "[]"):
        await link.napcat.push(frame)
    await link.napcat.push(private_message(text("after")))
    await async_wait_until(lambda: link.events)
    assert [event["message"] for event in link.events] == [[text("after")]]
    assert link.ws.已连接
    assert plugin_errors() == []


async def test_handler_errors_do_not_drop_the_connection(ws_server, napcat_client):
    handled = []

    async def explode(event):
        handled.append(event)
        raise RuntimeError("boom")

    server = await ws_server(handler=explode)
    napcat = napcat_client(server.ws)
    await napcat.start()
    await napcat.push(private_message(text("1")))
    await napcat.push(private_message(text("2")))
    await async_wait_until(lambda: len(handled) == 2)
    assert server.ws.已连接


async def test_heartbeats_are_not_events_but_refresh_the_login(onebot):
    link = await onebot()
    link.ws.下次刷新 = 3  # beats between refreshes; normally 150 to 600
    for _ in range(3):
        await link.napcat.push(heartbeat())
    await link.napcat.wait_for_calls("get_login_info", 2)
    assert link.events == []


async def test_responses_are_matched_by_echo(onebot):
    link = await onebot({"get_msg": None})
    first = asyncio.create_task(link.ws.调用API("get_msg", {"message_id": 1}))
    second = asyncio.create_task(link.ws.调用API("get_msg", {"message_id": 2}))
    held = await link.napcat.wait_for_requests("get_msg", 2)
    for request in reversed(held):
        await link.napcat.answer(request, {"message_id": request["params"]["message_id"]})
    assert ((await first).data, (await second).data) == ({"message_id": 1}, {"message_id": 2})
    assert link.ws.待响应的 == {}


async def test_responses_with_an_echo_that_is_not_ours_are_ignored(onebot, plugin_errors):
    link = await onebot({"get_status": None})
    call = asyncio.create_task(link.ws.调用API("get_status", {}))
    request, = await link.napcat.wait_for_requests("get_status", 1)
    await link.napcat.push({"status": "ok", "retcode": 0, "data": {}, "echo": ["not", "ours"]})
    await link.napcat.answer(request, {"online": True})
    assert (await call).data == {"online": True}
    assert plugin_errors() == []


async def test_call_from_another_event_loop_returns_once_answered(onebot):
    """Hermes runs async tool handlers on a worker thread's own event loop, not on the gateway's."""
    link = await onebot({"get_status": {"online": True}})

    def on_worker_loop():
        return asyncio.run(link.ws.调用API("get_status", {}, 超时秒数=4))

    result = await asyncio.wait_for(asyncio.to_thread(on_worker_loop), 2)
    assert (result.success, result.data) == (True, {"online": True})


async def test_waiting_from_another_event_loop_does_not_break_later_waits(ws_server, napcat_client):
    server = await ws_server()
    server.ws.等待连接秒数 = 0.05
    offline = await asyncio.to_thread(asyncio.run, server.ws.调用API("get_status", {}))
    assert "未连接" in offline.message
    server.ws.等待连接秒数 = 5
    call = asyncio.create_task(server.ws.调用API("get_status", {}))
    await napcat_client(server.ws, {"get_status": {"online": True}}).start()
    assert (await call).success


async def test_tool_call_waits_for_napcat_to_connect(ws_server, napcat_client, tool_loop):
    server = await ws_server()
    started = asyncio.Event()
    call = tool_call(tool_loop, server.ws, started=started)
    await asyncio.wait_for(started.wait(), 2)
    await napcat_client(server.ws, {"get_status": {"online": True}}).start()
    result = await asyncio.wait_for(call, 2)
    assert (result.success, result.data) == (True, {"online": True})


async def test_pending_tool_call_fails_when_napcat_drops(onebot, tool_loop):
    link = await onebot({"get_status": None})
    call = tool_call(tool_loop, link.ws)
    await link.napcat.wait_for_calls("get_status", 1)
    await link.napcat.close()
    result = await asyncio.wait_for(call, 2)
    assert not result.success and "断开" in result.message
    assert link.ws.待响应的 == {}


async def test_cancelling_a_tool_call_drops_its_pending_response(onebot, tool_loop):
    link = await onebot({"get_status": None})
    call = tool_call(tool_loop, link.ws)
    request, = await link.napcat.wait_for_requests("get_status", 1)
    call.cancel()
    with pytest.raises(asyncio.CancelledError):
        await call
    await async_wait_until(lambda: not link.ws.待响应的)
    # A late answer to the cancelled call must not break the next one.
    await link.napcat.answer(request, {})
    assert (await asyncio.wait_for(tool_call(tool_loop, link.ws, "get_version_info"), 2)).success


async def test_unanswered_tool_call_times_out(onebot, tool_loop):
    link = await onebot({"get_status": None})
    result = await asyncio.wait_for(tool_call(tool_loop, link.ws, timeout=0.05), 2)
    assert not result.success and "超时" in result.message
    assert link.ws.待响应的 == {}


async def test_large_responses_keep_the_connection(onebot):
    members = [{"user_id": i, "nickname": "群友" * 20} for i in range(6000)]  # well over 1 MiB of JSON
    link = await onebot({"get_group_member_list": members})
    result = await link.ws.调用API("get_group_member_list", {"group_id": GROUP})
    assert (result.success, len(result.data), link.ws.已连接) == (True, 6000, True)


async def test_unanswered_call_times_out(onebot):
    link = await onebot({"get_status": None})
    result = await link.ws.调用API("get_status", {}, 超时秒数=0.05)
    assert not result.success and "超时" in result.message
    assert link.ws.待响应的 == {}


async def test_timeout_also_covers_a_stalled_send(onebot, monkeypatch):
    """send waits for room in the write buffer, which stalls while NapCat isn't reading."""
    link = await onebot()
    sending = asyncio.Event()

    async def stalled_send(data):
        sending.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(link.ws.ws连接实例, "send", stalled_send)
    call = asyncio.create_task(link.ws.调用API("get_status", {}, 超时秒数=0.05))
    await asyncio.wait_for(sending.wait(), 2)
    result = await asyncio.wait_for(call, 2)
    assert not result.success and "超时" in result.message
    assert link.ws.待响应的 == {}


async def test_pending_call_fails_when_napcat_drops(onebot):
    link = await onebot({"get_status": None})
    call = asyncio.create_task(link.ws.调用API("get_status", {}))
    await link.napcat.wait_for_calls("get_status", 1)
    await link.napcat.close()
    result = await asyncio.wait_for(call, 5)
    assert not result.success and "断开" in result.message
    assert not link.ws.已连接


async def test_call_without_napcat_fails_after_the_grace_period(ws_server):
    server = await ws_server()
    server.ws.等待连接秒数 = 0.05
    result = await server.ws.调用API("get_status", {})
    assert not result.success and "未连接" in result.message


async def test_call_waits_for_napcat_to_connect(ws_server, napcat_client):
    server = await ws_server()
    call = asyncio.create_task(server.ws.调用API("get_status", {}, 超时秒数=5))
    await napcat_client(server.ws, {"get_status": {"online": True}}).start()
    result = await call
    assert (result.success, result.data) == (True, {"online": True})


async def test_second_client_is_turned_away_while_the_first_is_online(ws_server, napcat_client):
    server = await ws_server()
    first = napcat_client(server.ws, {"get_status": {"client": "first"}})
    await first.start()
    await first.wait_for_calls("get_login_info", 1)
    second = napcat_client(server.ws, {"get_status": {"client": "second"}})
    await second.start()
    assert await second.wait_closed() == 1008
    result = await server.ws.调用API("get_status", {})
    assert (result.data, second.requests) == ({"client": "first"}, [])


async def test_only_one_of_two_simultaneous_clients_is_admitted(ws_server, napcat_client):
    server = await ws_server()
    clients = [napcat_client(server.ws) for _ in range(2)]
    await asyncio.gather(*(client.start() for client in clients))
    await async_wait_until(lambda: any(client.conn.close_code == 1008 for client in clients))
    assert sum(client.conn.close_code is None for client in clients) == 1
    assert (await server.ws.调用API("get_status", {})).success


async def test_unresponsive_connection_keeps_its_slot_and_pending_calls(ws_server, napcat_client):
    server = await ws_server()
    seen = []
    server.ws.连接回调 = lambda: seen.append("connected")
    server.ws.断开回调 = lambda: seen.append("disconnected")
    stale = napcat_client(server.ws, {"get_status": None})
    await stale.start()
    await stale.wait_for_calls("get_login_info", 1)
    connection = server.ws.ws连接实例
    pending = asyncio.create_task(server.ws.调用API("get_status", {}))
    request, = await stale.wait_for_requests("get_status", 1)
    stale.conn.transport.pause_reading()  # even an unresponsive connection keeps its slot until it closes
    try:
        fresh = napcat_client(server.ws, {"get_status": {"client": "fresh"}})
        await fresh.start()
        assert await asyncio.wait_for(fresh.wait_closed(), 2) == 1008
        assert server.ws.ws连接实例 is connection
        assert server.ws.客户端已连接.is_set()
        assert not pending.done()
        assert (seen, fresh.requests) == (["connected"], [])
    finally:
        stale.conn.transport.resume_reading()
    await stale.answer(request, {"client": "stale"})
    assert (await asyncio.wait_for(pending, 5)).data == {"client": "stale"}


async def test_napcat_can_reconnect_after_disconnecting(ws_server, napcat_client):
    server = await ws_server()
    old = napcat_client(server.ws)
    await old.start()
    await old.wait_for_calls("get_login_info", 1)
    await old.close()
    new = napcat_client(server.ws, {"get_status": {"client": "new"}})
    await new.start()
    await new.wait_for_calls("get_login_info", 1)
    result = await server.ws.调用API("get_status", {})
    assert (server.ws.已连接, result.data) == (True, {"client": "new"})


async def test_connection_callbacks(ws_server, napcat_client):
    server = await ws_server()
    seen = []
    server.ws.连接回调 = lambda: seen.append("connected")
    server.ws.断开回调 = lambda: seen.append("disconnected")
    napcat = napcat_client(server.ws)
    await napcat.start()
    await async_wait_until(lambda: seen == ["connected"])
    await napcat.close()
    await async_wait_until(lambda: seen == ["connected", "disconnected"])


async def test_failing_callback_does_not_drop_the_connection(ws_server, napcat_client):
    server = await ws_server()
    server.ws.连接回调 = lambda: 1 / 0
    await napcat_client(server.ws).start()
    await async_wait_until(lambda: server.ws.bot_id is not None)
    assert server.ws.已连接


async def test_background_task_errors_are_logged(ws_server, plugin_errors):
    server = await ws_server()

    async def fail():
        raise RuntimeError("贴表情失败")

    server.ws.添加任务(fail())
    await async_wait_until(lambda: not server.ws.后台任务集合)
    assert plugin_errors() == ["反向WS后台任务错误: 贴表情失败"]


async def test_stop_closes_the_napcat_connection(onebot):
    link = await onebot()
    await link.ws.停止()
    assert await link.napcat.wait_closed() == 1000
    assert not link.ws.已连接


@pytest.mark.parametrize("connected", [False, True], ids=["waiting-for-napcat", "awaiting-response"])
async def test_stop_ends_calls_in_progress(ws_server, napcat_client, connected):
    server = await ws_server()
    if connected:
        napcat = napcat_client(server.ws, {"get_status": None})
        await napcat.start()
        await napcat.wait_for_calls("get_login_info", 1)
    call = asyncio.create_task(server.ws.调用API("get_status", {}))
    if connected:
        await napcat.wait_for_calls("get_status", 1)
    else:
        await asyncio.sleep(0)  # the call starts waiting for NapCat
    await server.ws.停止()
    assert not (await asyncio.wait_for(call, 2)).success
    assert (server.ws.待响应的, server.ws.后台任务集合) == ({}, set())


async def test_message_requests(onebot):
    link = await onebot()
    private = await link.ws.发送私聊消息(USER, "hi")
    group = await link.ws.发送群聊消息(GROUP, "hello", auto_escape=True)
    reaction = await link.ws.贴表情(message_id="42", face_id="66")
    assert (private.success, group.success, reaction.success) == (True, True, True)
    assert private.message_id and group.message_id
    assert link.napcat.calls_of("send_private_msg") == [{"user_id": USER, "message": "hi"}]
    assert link.napcat.calls_of("send_group_msg") == [{"group_id": GROUP, "message": "hello", "auto_escape": True}]
    assert link.napcat.calls_of("set_msg_emoji_like") == [{"message_id": "42", "emoji_id": "66", "set": True}]


async def test_group_name_is_cached(onebot):
    link = await onebot({"get_group_info": {"group_name": "测试群"}})
    assert [await link.ws.获取群名(GROUP), await link.ws.获取群名(GROUP)] == ["测试群", "测试群"]
    assert link.napcat.calls_of("get_group_info") == [{"group_id": GROUP}]


async def test_failed_group_name_lookup_is_retried_next_time(onebot):
    link = await onebot({"get_group_info": failed("群不存在")})
    assert [await link.ws.获取群名(GROUP), await link.ws.获取群名(GROUP)] == ["", ""]
    assert len(link.napcat.calls_of("get_group_info")) == 2


async def test_member_name_prefers_the_group_card(onebot):
    members = {"111": {"card": "名片", "nickname": "昵称1"}, "222": {"card": "", "nickname": "昵称2"}}
    link = await onebot({"get_group_member_info": lambda params: members[params["user_id"]]})
    assert [await link.ws.获取昵称("111", GROUP), await link.ws.获取昵称("222", GROUP)] == ["名片", "昵称2"]


async def test_member_name_falls_back_to_stranger_info(onebot):
    link = await onebot({"get_group_member_info": failed("不在群内"), "get_stranger_info": {"nickname": "路人"}})
    assert [await link.ws.获取昵称(STRANGER, GROUP), await link.ws.获取昵称(STRANGER, GROUP)] == ["路人", "路人"]
    assert link.napcat.calls_of("get_stranger_info") == [{"user_id": STRANGER}]


async def test_private_name_uses_stranger_info(onebot):
    link = await onebot({"get_stranger_info": {"nickname": "路人"}})
    assert await link.ws.获取昵称(STRANGER) == "路人"
    assert link.napcat.calls_of("get_group_member_info") == []


async def test_unknown_name_is_empty(onebot):
    link = await onebot({"get_group_member_info": failed("不在群内"), "get_stranger_info": failed("不存在")})
    assert await link.ws.获取昵称(STRANGER, GROUP) == ""


def test_result_from_an_ok_response():
    result = Result.from_dict({"status": "ok", "retcode": 0, "data": {"message_id": 123}, "echo": "e"})
    assert (result.success, result.message_id, result.data, result.get("retcode")) == (True, "123", {"message_id": 123}, 0)


def test_result_from_a_failed_response():
    result = Result.from_dict({"status": "failed", "retcode": 1200, "msg": "群不存在", "data": None})
    assert (result.success, result.message, result.data, result.message_id) == (False, "群不存在", {}, "")


def test_result_keeps_list_data():
    result = Result.from_dict({"status": "ok", "retcode": 0, "data": [{"group_id": 1}]})
    assert (result.success, result.data, result.message_id) == (True, [{"group_id": 1}], "")


def test_result_items_read_fields_then_the_raw_response():
    result = Result.from_dict({"status": "ok", "retcode": 0, "data": {"message_id": 7}})
    assert (result["success"], result["message_id"], result["retcode"]) == (True, "7", 0)
