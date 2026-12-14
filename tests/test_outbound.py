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


async def test_final_reply_mentions_first_allowlisted_user(napcat_adapter):
    h = await napcat_adapter(auto_at=True, allowed_qqs="111,222")
    result = await h.adapter.send(GROUP_CHAT, "完成", metadata={"notify": True})
    assert result.success
    [sent] = h.napcat.calls_of("send_group_msg")
    assert sent["message"] == "[CQ:at,qq=111] 完成"


async def test_auto_mention_skips_wildcard_allowlist(napcat_adapter):
    h = await napcat_adapter(auto_at=True, allowed_qqs="*")
    await h.adapter.send(GROUP_CHAT, "完成", metadata={"notify": True})
    [sent] = h.napcat.calls_of("send_group_msg")
    assert sent["message"] == "完成"


async def test_auto_mention_only_marks_long_running_heartbeat(napcat_adapter):
    h = await napcat_adapter(auto_at=True)
    await h.adapter.send(GROUP_CHAT, "⏳ 正在处理——10 分钟", metadata={"_interim_send": True})
    await h.adapter.send(GROUP_CHAT, "普通中途状态", metadata={"_interim_send": True})
    assert [call["message"] for call in h.napcat.calls_of("send_group_msg")] == [
        "[CQ:at,qq=111] ⏳ 正在处理——10 分钟", "普通中途状态"]


async def test_marked_approval_prompt_uses_metadata_and_mentions(napcat_adapter):
    h = await napcat_adapter(auto_at=True)
    await h.adapter.send(GROUP_CHAT, "审批请求", metadata={"is_approval_prompt": True})
    [sent] = h.napcat.calls_of("send_group_msg")
    assert sent["message"].startswith("[CQ:at,qq=111] 审批请求")
    assert all(f"[CQ:face,id={face_id}]" in sent["message"] for face_id in ("478", "479", "320"))


async def test_image_and_caption_use_one_message(napcat_adapter):
    h = await napcat_adapter()
    result = await h.adapter.send_image(GROUP_CHAT, "https://example.invalid/a.png", caption="图")
    assert result.success
    [sent] = h.napcat.calls_of("send_group_msg")
    assert sent["message"] == "图 [CQ:image,file=https://example.invalid/a.png]"


async def test_video_is_sent_without_caption_or_mention(napcat_adapter, tmp_path):
    h = await napcat_adapter(auto_at=True)
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"video")
    result = await h.adapter.send_video(
        GROUP_CHAT, str(video), caption="结果", metadata={"notify": True})
    assert result.success
    sent = h.napcat.calls_of("send_group_msg")
    assert sent[0]["message"] == "[CQ:at,qq=111] 结果"
    assert sent[1]["message"] == [{"type": "video", "data": {"file": str(video)}}]
    assert "[CQ:at" not in str(sent[1]["message"])


async def test_document_is_uploaded_as_a_group_file(napcat_adapter, tmp_path):
    h = await napcat_adapter(auto_at=True)
    path = tmp_path / "report.pdf"
    path.write_bytes(b"pdf")
    result = await h.adapter.send_document(
        GROUP_CHAT, str(path), caption="报告", metadata={"notify": True})
    assert result.success
    # The caption (with the mention) is its own message; the document goes through the upload API.
    assert h.napcat.calls_of("send_group_msg") == [
        {"group_id": GROUP, "message": "[CQ:at,qq=111] 报告"},
    ]
    assert h.napcat.calls_of("upload_group_file") == [
        {"group_id": GROUP, "file": str(path), "name": "report.pdf"},
    ]


async def test_document_upload_uses_the_given_file_name(napcat_adapter, tmp_path):
    h = await napcat_adapter()
    path = tmp_path / "abc123"
    path.write_bytes(b"pdf")
    result = await h.adapter.send_document(GROUP_CHAT, str(path), file_name="季度报告.pdf")
    assert result.success
    [call] = h.napcat.calls_of("upload_group_file")
    assert call["name"] == "季度报告.pdf"


async def test_voice_is_sent_as_its_own_segment(napcat_adapter, tmp_path):
    h = await napcat_adapter()
    path = tmp_path / "voice.ogg"
    path.write_bytes(b"opus")
    result = await h.adapter.send_voice(GROUP_CHAT, str(path), caption="语音说明")
    assert result.success
    sent = h.napcat.calls_of("send_group_msg")
    assert sent[0]["message"] == "语音说明"
    assert sent[1]["message"] == [{"type": "record", "data": {"file": str(path)}}]
