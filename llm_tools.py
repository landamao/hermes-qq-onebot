from __future__ import annotations
from tools.registry import tool_error, tool_result

def 获取适配器():
    """获取运行中的 NapCat适配器实例。"""
    try:
        from .adapter import 适配器实例
        return 适配器实例
    except Exception:
        return None

def 检查可用() -> bool:
    """检查 NapCat 适配器是否已实例化。"""
    return 获取适配器() is not None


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


async def tool_send_message(args: dict, **_) -> str:
    """发送 QQ 消息，复用适配器的完整发送链路（CQ码检测、合并转发、拆分等）。"""
    目标类型 = str(args.get("target_type") or "").strip().lower()
    目标ID = str(args.get("target_id") or "").strip()
    禁用解析 = args.get("auto_escape")
    if not isinstance(禁用解析, bool):
        禁用解析 = str(禁用解析 or "").strip().lower() in ("yes", "true", "y", "1", "on")

    消息内容 = args.get("message") or ""

    if 目标类型 not in ("group", "private"):
        return tool_error("target_type 必须是 group 或 private")
    if not 目标ID:
        return tool_error("target_id 不能为空")
    if not 消息内容:
        return tool_error("message 不能为空")

    适配器 = 获取适配器()  # noqa
    if 适配器 is None:
        return tool_error("OneBot适配器未初始化，无法使用")

    # 构建适配器能识别的 chat_id 格式
    if 目标类型 == "group":
        chat_id = f"napcat_group_{目标ID}"
    else:
        chat_id = f"napcat_private_{目标ID}"

    try:
        会话信息 = await 适配器.解析会话ID(chat_id)  # noqa
        result = await 适配器.发送文本消息(会话=会话信息, text=消息内容, auto_escape=禁用解析)  # noqa
        if result.success:
            return tool_result(str({
                "success": True,
                "target_type": 目标类型,
                "target_id": 目标ID,
                "message_id": result.message_id,
            }))
        return tool_error(f"发送失败: {result.message}")
    except Exception as e:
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


async def tool_call_action(args: dict, **_) -> str:
    """调用任意 OneBot API 动作。"""
    动作 = str(args.get("action") or "").strip()
    if not 动作:
        return tool_error("action 不能为空")
    参数 = args.get("params") or {}
    try:
        适配器 = 获取适配器() # noqa
        if 适配器 is None:
            return tool_error("OneBot适配器未初始化，无法使用")
        结果 = await 适配器.ws.调用API(动作, 参数)  # noqa
        if 结果.success:
            return tool_result(str({
                "success": True,
                "action": 动作,
                "data": 结果.get("data"),
                "retcode": 结果.get("retcode"),
            }))
        return tool_error(str(结果.message or 结果.raw))
    except Exception as e:
        return tool_error(str(e))


# 工具注册表

# (工具名, schema, handler, emoji)
工具列表 = (
    ("send_onebot_message", SEND_ONEBOT_MESSAGE, tool_send_message, "💬"),
    ("call_onebot_action", CALL_ONEBOT_ACTION, tool_call_action, "🔧"),
)
