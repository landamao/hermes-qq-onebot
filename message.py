from __future__ import annotations
import uuid
from pathlib import Path
from dataclasses import dataclass, field
from abc import ABC, abstractmethod
from typing import Any

from .utils import 下载文件, FileType, logger
from .ws import WS
from .config import Config

__all__ = [
    "设置实例", "消息组件", "File", "Image", "Video", "Record", "At", "Plain", "Message", "Mlist",
    "构建消息列", "Face", "Forward", "Reply", "Other", "Text"
]

_ws: WS
_cfg: Config

无限大 = float("inf")

def 设置实例(ws: WS, cfg: Config):
    global _ws, _cfg
    _ws = ws
    _cfg = cfg


默认后缀表 = {
    "图片": ".jpg",
    "语音": ".mp3",
    "视频": ".mp4",
    "文件": ".bin"
}


class 消息组件(ABC):

    @abstractmethod
    def to_str(self) -> str:
        pass

    async def get(self):
        pass

    @classmethod
    @abstractmethod
    def from_data(cls, **kwargs):
        pass

    def __str__(self) -> str:
        return self.to_str()

class 附件组件(消息组件, ABC):
    pass

@dataclass
class File(消息组件):
    path: str
    url: str
    name: str
    size: float
    显示名称: FileType = "文件"
    _已尝试获取: bool = field(default=False, repr=False, compare=False)

    def __post_init__(self):
        if not self.path:
            self.path = "."

    def to_str(self) -> str:
        if Path(self.path).is_file():
            return f" [{self.显示名称}:file={self.path}] "
        return f" [{self.显示名称}:url={self.url}] "

    async def get(self):
        """下载文件"""
        if self._已尝试获取:
            return
        self._已尝试获取 = True
        xz = _cfg.下载限制[self.显示名称]
        if xz != 无限大 and self.size >= xz:
            return
        if Path(self.path).is_file():
            return
        path = await 下载文件(self.url, name=(self.name or (uuid.uuid4().hex + 默认后缀表[self.显示名称]))[-8:])
        # data.get("file")里的文件名是文件的MD5值，保留太长没有意义
        if path:
            self.path = path
        return

    @classmethod
    def from_data(cls, data: dict):
        return cls(
            path=data.get("path"), url=data.get("url"),
            size=float(data.get("file_size") or "inf"),
            name=data.get("file")
        )


# 子类也要 @dataclass：否则沿用 File 生成的 __init__，实例上的 显示名称 会被赋成默认的「文件」
@dataclass
class Image(File):
    显示名称: FileType = "图片"


@dataclass
class Video(File):
    显示名称: FileType = "视频"


@dataclass
class Record(File):
    显示名称: FileType = "语音"


class Text(消息组件, ABC):
    pass


@dataclass
class At(Text):
    qq: str
    gid: str
    self_id: str
    name: str = ""
    _已尝试获取: bool = field(default=False, repr=False, compare=False)

    def __post_init__(self):
        self.qq = str(self.qq or "")
        self.gid = str(self.gid or "")
        self.self_id = str(self.self_id or _ws.bot_id or "")
        self.name = str(self.name or "").strip()

    @property
    def 艾特自己(self):
        return self.qq == self.self_id

    @property
    def 艾特全体(self):
        return self.qq == "all"

    async def get(self):
        if self._已尝试获取:
            return
        self._已尝试获取 = True
        self.name = await _ws.获取昵称(uid=self.qq, gid=self.gid) or "QQ用户"

    def to_str(self):
        qq = self.qq
        if self.艾特全体:
            return " @全体成员 "
        elif self.gid and self.name:
            return f" @{self.name}(myself) " if self.艾特自己 else f" @{self.name}({qq}) "
        else:
            return f" @{qq} "  # 理论上私聊不存在艾特

    @classmethod
    def from_data(cls, data: dict, gid: str, self_id: str):
        return cls(
            qq=str(data['qq']),
            gid=gid,
            self_id=self_id
        )


@dataclass
class Plain(Text):
    text: str

    def to_str(self) -> str:
        return self.text

    @classmethod
    def from_data(cls, data: dict):
        return cls(text=data['text'])


@dataclass
class Face(Text):
    id: str

    def to_str(self):
        return f" [QQ表情:id={self.id}] "

    @classmethod
    def from_data(cls, data: dict):
        return cls(id=data["id"])


@dataclass
class Forward(消息组件):
    id: str    # 实际上这个ID并非消息ID，是获取合并转发信息所用的ID
    """获取合并转发信息所用的ID"""

    def to_str(self):
        return f" [合并转发消息:query_id={self.id}] "

    @classmethod
    def from_data(cls, data: dict):
        return cls(id=data["id"])


@dataclass
class Reply(消息组件):
    id: str
    """被引用回复的消息的ID"""
    gid: str = ""
    self_id: str = ""
    text: str = ""
    no_get: bool = False
    """调用get()是否不要获取"""
    _已尝试获取: bool = field(default=False, repr=False, compare=False)

    def __post_init__(self):
        self.id = str(self.id or "")
        self.gid = str(self.gid or "")
        self.self_id = str(self.self_id or _ws.bot_id or "")

    @property
    def _失败消息(self):
        return f" [Reply:msg_id={self.id}]: (获取回复信息失败) "

    def to_str(self) -> str:
        return self.text or self._失败消息

    @classmethod
    def from_data(cls, data: dict, gid: str = "", self_id: str = "", no_get: bool = False):
        return cls(id=data['id'], gid=gid, self_id=self_id, no_get=no_get)

    async def get(self):
        if self.no_get:
            self.text = f" [Reply:msg_id={self.id}]: (存在递归引用，已停止获取信息) "
            return
        if self._已尝试获取 or self.text:
            return
        self._已尝试获取 = True
        rp = await _ws.获取消息(msg_id=self.id)
        if rp.success:
            可读文本列 = 构建消息列(
                data=rp.data['message'], gid=self.gid,
                self_id=self.self_id, no_reply=True
            )
            await 可读文本列.get_all()
            self.text = f" [Reply:msg_id={self.id}]: {可读文本列.to_str()} "
        else:
            self.text = self._失败消息


@dataclass
class Other(消息组件):
    raw: Any

    def to_str(self):
        return f" [未识别的消息类型:raw={self.raw}] "

    @classmethod
    def from_data(cls, data: dict):
        return cls(raw=data)


class Mlist(list[消息组件]):

    def to_str(self) -> str:
        l = [""]
        for i in self:
            i = str(i)
            if i.startswith(" "):
                l[-1] = l[-1].rstrip()
            l.append(i)
        return ''.join(l).strip()

    def __str__(self) -> str:
        return self.to_str()

    async def get_all(self):
        for i in self:
            await i.get()

    def copy(self) -> "Mlist":
        return self.__class__(self)


def 构建消息列(data: dict | list, gid: str = "", self_id: str = "", no_reply:bool=False) -> Mlist:
    """如果data是消息段列表，需提供gid和self_id，否则可能不符合预期
    :param no_reply: 是否让Reply不要get，防止递归
    """
    if isinstance(data, dict):
        gid = gid or data.get("group_id", 0)
        self_id = self_id or data.get("self_id", 0)
        msg = data.get("message")
        if not msg:
            logger.warning(f"构建消息组件失败，无有效内容，此消息将被丢弃，raw={data}")
            return Mlist()
        elif isinstance(msg, str):
            logger.warning(f"构建消息组件失败，类型为 str，可能为CQ码，raw={data}")
            return Mlist([Other(raw=msg)])
    elif isinstance(data, list):
        msg = data
    elif isinstance(data, str):
        logger.warning(f"构建消息组件失败，类型为 str，可能为CQ码，raw={data}")
        return Mlist([Other(raw=data)])
    else:
        logger.warning(f"构建消息组件失败，无法解析的类型={type(data).__name__}，此消息将被丢弃，raw={data}")
        return Mlist()
    p = Mlist()

    for i in msg:
        # 艾特
        t = i.get("type")
        dt = i.get("data")
        if t == "at":
            p.append(At.from_data(dt, gid=gid, self_id=self_id))
        # 文本
        elif t == "text":
            t8 = dt['text']
            if t8.strip():  # 丢弃空段
                p.append(Plain(text=t8))
        # 图片
        elif t == "image":
            p.append(Image.from_data(dt))
        # 视频
        elif t == "video":
            p.append(Video.from_data(dt))
        # 语音
        elif t == "record":
            p.append(Record.from_data(dt))
        # 文件
        elif t == "file":
            p.append(File.from_data(dt))
        # QQ表情
        elif t == "face":
            p.append(Face.from_data(dt))
        # 引用回复
        elif t == "reply":
            p.append(Reply.from_data(dt, gid=gid, self_id=self_id, no_get=no_reply))
        # 合并转发
        elif t == "forward":
            p.append(Forward.from_data(dt))
        else:
            p.append(Other.from_data(i))

    return p


class Message:

    def __init__(self, data: dict):
        self.user_id: str = str(data.get("user_id") or "")
        self.group_id: str = str(data.get("group_id") or "")
        self.is_group: bool = bool(self.group_id)
        self.group_name: str = str(data.get("group_name") or "").strip()
        if self.is_group and (not self.group_name):
            self.group_name = f"QQ群{self.group_id}"
        self.message_id: str = str(data.get("message_id") or "")
        self.self_id: str = str(data.get("self_id") or "")
        self.sender: dict = data.get("sender") or {}
        self.user_name: str = self.sender.get("card") or self.sender.get("nickname") or "QQ用户"
        self.message: list = data.get("message") or []
        self.组件列表: Mlist = 构建消息列(data)

    @property
    def 英文类型(self) -> str:
        return "group" if self.is_group else "private"

    @property
    def target_id(self) -> str:
        return self.group_id or self.user_id
