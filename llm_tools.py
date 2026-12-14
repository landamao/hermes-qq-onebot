from __future__ import annotations
import time, functools
from tools.registry import tool_error, tool_result
from .utils import logger, 省略
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .main import NapCat适配器  # 确保这里的类名和你的注解完全一致

def 获取适配器() -> NapCat适配器 | None:
    """获取运行中的 NapCat适配器实例。"""
    try:
        from .adapter import 适配器实例
        return 适配器实例
    except Exception:
        return None

def 检查可用() -> bool:
    """检查 NapCat 适配器是否已实例化。"""
    return 获取适配器() is not None


def 在网关循环运行(工具):
    """Hermes 在工具线程自己的事件循环里跑异步工具，适配器的 WS 连接、缓存和后台任务却都属于网关循环，
    所以整个工具挪到网关循环上执行；不然授权消息的贴表情这类后台任务会建在工具循环上，调用一结束就没机会跑了。"""
    @functools.wraps(工具)
    async def 包装(args: dict, **kwargs) -> str:
        适配器 = 获取适配器()
        if 适配器 is None:
            return await 工具(args, **kwargs)
        return await 适配器.ws.在服务端循环执行(工具(args, **kwargs))
    return 包装


# 工具 1: send_onebot_message

SEND_ONEBOT_MESSAGE = {
    "name": "send_onebot_message",
    "description": """
通过 NapCat 向 QQ 群聊或私聊发送消息。支持纯文本和CQ码（图片、表情、@等）。
CQ 码格式示例：
```CQ
[CQ:image,file=https://example.com/img.jpg]
是这个图吧[CQ:face,id=178] [CQ:at,qq=123456]
```
多条 CQ 码可拼接在消息文本中一起发送。
""".strip(),
    "parameters": {
        "type": "object",
        "properties": {
            "target_type": {
                "type": "string",
                "enum": ["group", "private"],
                "description": "消息类型：group=群聊, private=私聊",
            },
            "target_id": {
                "type": "string",
                "description": "目标 ID：群聊为群号，私聊为 QQ 号",
            },
            "message": {
                "type": "string",
                "description": "消息内容，支持纯文本和 CQ 码。CQ 码直接嵌入文本中即可。",
            },
            "auto_escape": {
                "type": "boolean",
                "description": "是否禁用 CQ 码解析（将消息作为纯文本发送）。默认 false。",
            },
        },
        "required": ["target_type", "target_id", "message"],
    },
}


@在网关循环运行
async def tool_send_message(args: dict, **_) -> str:
    """发送 QQ 消息，复用适配器的完整发送链路（CQ码检测、合并转发、拆分等）。"""

    目标类型 = str(args.get("target_type") or "").strip().lower()
    目标ID = str(args.get("target_id") or "").strip()
    禁用解析 = args.get("auto_escape")
    if not isinstance(禁用解析, bool):
        禁用解析 = str(禁用解析 or "").strip().lower() in ("yes", "true", "y", "1", "on")

    消息内容 = args.get("message") or ""
    e_msg = None
    if 目标类型 not in ("group", "private"):
        e_msg = "target_type 必须是 group 或 private"
    elif not 目标ID:
        e_msg = "target_id 不能为空"
    elif not 消息内容:
        e_msg = "message 不能为空"

    if e_msg:
        logger.warning(f"llm使用发送 OneBot 消息工具参数错误,参数={args!r}，错误={e_msg}，")
        return tool_error(e_msg)

    op = time.time()
    适配器 = 获取适配器()  # noqa
    if 适配器 is None:
        e_msg = "OneBot适配器未初始化，无法使用"
        logger.warning(f"llm使用发送 OneBot 消息工具发送错误：参数={省略(args)!r}，错误={e_msg}，")
        return tool_error(e_msg)

    # 构建适配器能识别的 chat_id 格式
    if 目标类型 == "group":
        chat_id = f"napcat_group_{目标ID}"
    else:
        chat_id = f"napcat_private_{目标ID}"

    try:
        result = await 适配器.发送消息(会话=chat_id, message=消息内容, auto_escape=禁用解析)
        ed = time.time()
        if result.success:
            logger.info(
                f"llm使用发送 OneBot 消息工具，耗时{ed-op:.2f}秒：{'群号' if 目标类型 == 'group' else 'QQ'}={目标ID}，"
                f"内容={消息内容!r}，结果消息ID={result.message_id}"
            )
            return tool_result(str({
                "success": True,
                "target_type": 目标类型,
                "target_id": 目标ID,
                "message_id": result.message_id,
            }))
        logger.warning(f"llm使用发送 OneBot 消息工具发送失败，耗时{ed-op:.2f}秒：参数={省略(args)!r}，错误={result.message}")
        return tool_error(f"发送失败: {result.message}")
    except Exception as e:
        ed = time.time()
        logger.warning(f"llm使用发送 OneBot 消息工具发送错误，耗时{ed-op:.2f}秒：参数={args!r}，错误={e}")
        return tool_error(f"发送异常: {e}")



# 工具 2: call_onebot_action

CALL_ONEBOT_ACTION = {
    "name": "call_onebot_action",
    "description": """
调用 OneBot 协议（NapCat）的任意 Action API
例如：
    get_group_msg_history — 群历史消息（params: group_id）
    get_friend_msg_history — 私聊历史消息（params: user_id）
    delete_msg — 撤回消息（params: message_id）
    upload_group_file — 群发文件（params: group_id, file, name）
    upload_private_file — 私聊发文件（params: user_id, file, name）
    get_group_member_list — 群成员列表（params: group_id）
    get_msg — 获取单条消息（params: message_id）
""".strip(),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "description": "OneBot API 动作名（如 get_group_list, get_login_info）",
            },
            "params": {
                "type": "object",
                "description": "动作参数对象。",
                "additionalProperties": True,
            },
        },
        "required": ["action"],
    },
}


@在网关循环运行
async def tool_call_action(args: dict, **_) -> str:
    """调用任意 OneBot API 动作。"""
    动作 = str(args.get("action") or "").strip()
    if not 动作:
        msg = "action 不能为空"
        logger.warning(f"llm使用请求 OneBot API 工具参数错误：action={动作!r}，错误={msg}")
        return tool_error(msg)
    op = time.time()
    参数 = args.get("params") or {}
    try:
        适配器 = 获取适配器() # noqa
        if 适配器 is None:
            msg = "OneBot适配器未初始化，无法使用"
            logger.warning(f"llm使用请求 OneBot API 工具发生错误：参数={省略(args)!r}，错误={msg}")
            return tool_error(msg)
        结果 = await 适配器.ws.调用API(动作, 参数)  # noqa
        ed = time.time()
        if 结果.success:
            msg = str({
                "success": True,
                "action": 动作,
                "data": 结果.get("data"),
                "retcode": 结果.get("retcode"),
            })
            logger.info(f"llm使用请求 OneBot API 工具，耗时{ed-op:.2f}秒：action={动作!r}，params={省略(参数)}，结果={省略(msg)}")
            return tool_result(msg)
        e = str(结果.message or 结果.raw)
        logger.warning(f"llm使用请求 OneBot API 工具发生错误，耗时{ed-op:.2f}秒：参数={省略(args)!r}，错误={e}")
        return tool_error(e)
    except Exception as e:
        ed = time.time()
        logger.warning(f"llm使用请求 OneBot API 工具发生错误，耗时{ed-op:.2f}秒：参数={args!r}，错误={e}")
        return tool_error(str(e))


# 工具注册表

# (工具名, schema, handler, emoji)
工具列表 = (
    ("send_onebot_message", SEND_ONEBOT_MESSAGE, tool_send_message, "💬"),
    ("call_onebot_action", CALL_ONEBOT_ACTION, tool_call_action, "🔧"),
)
