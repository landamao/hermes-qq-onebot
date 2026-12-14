"""message: OneBot segments to components, how they render for the agent and what they fetch."""
from pathlib import Path

import pytest

from hermes_qq_onebot.config import Config
from hermes_qq_onebot.message import (
    At, Face, File, Forward, Image, Message, Mlist, Other, Plain, Record, Reply, Video, 构建消息列, 设置实例)
from onebot_fakes import (
    BOT_ID, GROUP, USER, at, face, failed, group_message, media, private_message, reply, text)


def test_segments_map_to_components():
    segments = [
        text("hi"), at("333"), media("image", "https://example.invalid/a.jpg"),
        media("video", "https://example.invalid/a.mp4"), media("record", "https://example.invalid/a.amr"),
        media("file", "https://example.invalid/a.zip"), face(66), reply(42),
        {"type": "forward", "data": {"id": "fw1"}}, {"type": "dice", "data": {"result": "3"}},
    ]
    parts = 构建消息列(segments, gid=GROUP, self_id=BOT_ID)
    assert [type(p) for p in parts] == [Plain, At, Image, Video, Record, File, Face, Reply, Forward, Other]


def test_event_supplies_group_and_bot_id():
    [mention, _] = 构建消息列(group_message(at(BOT_ID), text(" hi")))
    assert (mention.gid, mention.艾特自己) == (GROUP, True)


def test_string_message_is_kept_unparsed():
    [part] = 构建消息列({"message": "[CQ:face,id=1]"})
    assert isinstance(part, Other)


@pytest.mark.parametrize("message", [[], None])
def test_event_without_segments_has_no_components(message):
    assert 构建消息列({"message": message}) == []


def test_rendering_does_not_double_spaces():
    parts = Mlist([Plain("看 "), Face("66"), Plain("好"), Face("76"), Plain(" 吧")])
    assert parts.to_str() == "看 [QQ表情:id=66] 好 [QQ表情:id=76] 吧"


@pytest.mark.parametrize("qq, gid, name, rendered", [
    ("all", GROUP, "", " @全体成员 "),
    ("333", GROUP, "张三", " @张三(333) "),
    (BOT_ID, GROUP, "纳西妲", " @纳西妲(myself) "),
    ("333", GROUP, "", " @333 "),
    ("333", "", "张三", " @333 "),
])
def test_mention_rendering(qq, gid, name, rendered):
    assert At(qq=qq, gid=gid, self_id=BOT_ID, name=name).to_str() == rendered


def test_other_components_render_their_ids():
    assert Face.from_data({"id": "66"}).to_str() == " [QQ表情:id=66] "
    assert Forward.from_data({"id": "fw1"}).to_str() == " [合并转发消息:query_id=fw1] "
    assert "dice" in Other.from_data({"type": "dice", "data": {}}).to_str()


@pytest.mark.parametrize("kind, label", [("image", "图片"), ("video", "视频"), ("record", "语音"), ("file", "文件")])
def test_media_renders_as_its_own_kind(kind, label):
    [part] = 构建消息列([media(kind, "https://example.invalid/a")])
    assert part.to_str() == f" [{label}:url=https://example.invalid/a] "


def test_file_renders_its_local_path_once_on_disk(tmp_path):
    local = tmp_path / "notes.txt"
    local.write_text("x", encoding="utf-8")
    remote = File.from_data({"file": "notes.txt", "url": "https://example.invalid/notes.txt"})
    on_disk = File.from_data({"file": "notes.txt", "url": "https://example.invalid/notes.txt", "path": str(local)})
    assert remote.to_str() == " [文件:url=https://example.invalid/notes.txt] "
    assert on_disk.to_str() == f" [文件:file={local}] "


def test_file_size_comes_from_file_size():
    assert File.from_data({"file_size": "2048"}).size == 2048
    assert File.from_data({}).size == float("inf")


async def test_file_under_the_limit_is_downloaded(tmp_path, download_dir):
    设置实例(None, Config({"download_limits": {"file": "1MB"}}))
    source = tmp_path / "report.txt"
    source.write_bytes(b"data")
    part = File.from_data({"file": "report.txt", "url": source.as_uri(), "file_size": "4"})
    await part.get()
    path = Path(part.path)
    assert (path.parent, path.read_bytes()) == (download_dir, b"data")
    assert part.to_str() == f" [文件:file={path}] "


async def test_file_over_the_limit_keeps_its_url(tmp_path, download_dir):
    设置实例(None, Config({"download_limits": {"file": "1KB"}}))
    source = tmp_path / "big.bin"
    source.write_bytes(b"x" * 2048)
    part = File.from_data({"file": "big.bin", "url": source.as_uri(), "file_size": "2048"})
    await part.get()
    assert part.to_str() == f" [文件:url={source.as_uri()}] "
    assert not download_dir.exists()


async def test_media_uses_the_download_limit_of_its_kind(tmp_path, download_dir):
    设置实例(None, Config({"download_limits": {"image": "1KB", "file": 0}}))
    source = tmp_path / "big.jpg"
    source.write_bytes(b"x" * 2048)
    part = Image.from_data({"file": "big.jpg", "url": source.as_uri(), "file_size": "2048"})
    await part.get()
    assert part.to_str() == f" [图片:url={source.as_uri()}] "
    assert not download_dir.exists()


async def test_file_of_unknown_size_is_downloaded_only_without_a_limit(tmp_path, download_dir):
    source = tmp_path / "a.txt"
    source.write_bytes(b"x")
    设置实例(None, Config({}))
    limited = File.from_data({"file": "a.txt", "url": source.as_uri()})
    await limited.get()
    assert not download_dir.exists()
    设置实例(None, Config({"download_limits": {"file": 0}}))
    unlimited = File.from_data({"file": "a.txt", "url": source.as_uri()})
    await unlimited.get()
    assert Path(unlimited.path).parent == download_dir


async def test_file_already_on_disk_is_used_in_place(tmp_path, download_dir):
    设置实例(None, Config({}))
    local = tmp_path / "a.txt"
    local.write_bytes(b"x")
    part = File.from_data({"file": "a.txt", "url": "https://example.invalid/a.txt", "path": str(local), "file_size": "1"})
    await part.get()
    assert part.path == str(local)
    assert not download_dir.exists()


async def test_failed_download_is_not_retried(tmp_path):
    设置实例(None, Config({}))
    source = tmp_path / "late.txt"
    part = File.from_data({"file": "late.txt", "url": source.as_uri(), "file_size": "1"})
    await part.get()
    source.write_bytes(b"x")
    await part.get()
    assert part.to_str() == f" [文件:url={source.as_uri()}] "


async def test_mention_looks_up_the_group_card(onebot):
    link = await onebot({"get_group_member_info": {"card": "张三", "nickname": "zhangsan"}})
    设置实例(link.ws, Config({}))
    mention = At(qq="333", gid=GROUP, self_id=BOT_ID)
    await mention.get()
    assert mention.to_str() == " @张三(333) "
    assert link.napcat.calls_of("get_group_member_info") == [{"group_id": GROUP, "user_id": "333"}]


async def test_mention_of_an_unknown_member_gets_a_generic_name(onebot):
    link = await onebot({"get_group_member_info": failed("不在群内"), "get_stranger_info": failed("不存在")})
    设置实例(link.ws, Config({}))
    mention = At(qq="333", gid=GROUP, self_id=BOT_ID)
    await mention.get()
    assert mention.to_str() == " @QQ用户(333) "


async def test_mention_takes_the_bot_id_from_the_connection(onebot):
    link = await onebot()
    设置实例(link.ws, Config({}))
    assert At(qq=BOT_ID, gid=GROUP, self_id="").艾特自己


async def test_reply_quotes_the_original_message(onebot):
    link = await onebot({"get_msg": {"message": [text("原消息 "), face(66)]}})
    设置实例(link.ws, Config({}))
    quoted = Reply.from_data({"id": "42"}, gid=GROUP, self_id=BOT_ID)
    await quoted.get()
    assert quoted.to_str() == " [Reply:msg_id=42]: 原消息 [QQ表情:id=66] "
    assert link.napcat.calls_of("get_msg") == [{"message_id": "42"}]


async def test_reply_inside_a_reply_is_not_followed(onebot):
    link = await onebot({"get_msg": {"message": [reply(41), text("再引用")]}})
    设置实例(link.ws, Config({}))
    quoted = Reply.from_data({"id": "42"}, gid=GROUP, self_id=BOT_ID)
    await quoted.get()
    assert "msg_id=41" in quoted.to_str() and "再引用" in quoted.to_str()
    assert len(link.napcat.calls_of("get_msg")) == 1


async def test_reply_to_a_message_that_cannot_be_fetched(onebot):
    link = await onebot({"get_msg": failed("消息不存在")})
    设置实例(link.ws, Config({}))
    quoted = Reply.from_data({"id": "42"}, gid=GROUP, self_id=BOT_ID)
    await quoted.get()
    assert quoted.to_str() == " [Reply:msg_id=42]: (获取回复信息失败) "


def test_group_message_fields():
    message = Message(group_message(text("hi"), message_id=7, card="", nickname="昵称", group_name=""))
    assert (message.user_id, message.group_id, message.message_id, message.self_id) == (USER, GROUP, "7", BOT_ID)
    assert (message.is_group, message.英文类型, message.target_id) == (True, "group", GROUP)
    assert (message.group_name, message.user_name) == (f"QQ群{GROUP}", "昵称")


def test_private_message_fields():
    message = Message(private_message(text("hi"), nickname=""))
    assert (message.is_group, message.英文类型, message.target_id) == (False, "private", USER)
    assert message.user_name == f"QQ用户{USER}"
