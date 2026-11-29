import os, sys, time, random, asyncio
import shutil
from pathlib import Path
from typing import Any
from dataclasses import dataclass

from gateway.config import Platform, PlatformConfig
from gateway.platforms.base import BasePlatformAdapter, MessageEvent, MessageType, SendResult
from .config import Config
from .utils import *
from .ws import WS, Result
from .message import *

@dataclass
class ChatInfo:
    chat_id:str
    chat_name:str = ""
    target_id: str = ""
    user_id: str = ""
    group_id: str = ""

    def __post_init__(self):
        if not self.chat_name:
            self.chat_name = f"QQ会话{self.chat_id}"

    @property
    def is_group(self) -> bool | None:
        if self.group_id or self.user_id:
            return bool(self.group_id)
        return None

    @property
    def 英文类型(self) -> str:
        if self.group_id or self.user_id:
            return "group" if self.is_group else "private"
        return "unknown"

# @dataclass
# class 授权消息:
#     消息内容:str

表情ID授权 = {
    "478": "批准一次",
    "479": "拒绝或取消",
    "324": "批准本会话",
    "320": "始终批准"
}

中文授权表 = {
    "批准": "approve",
    "批准一次": "approve",
    "会话批准": "approve session",
    "批准会话": "approve session",
    "一直批准": "approve always",
    "拒绝": "deny",
    "取消": "cancel"
}
# 只支持这些，其他用英文或贴表情，比如/always

授权指令 = ("/approve", "/approve always", "/always", "/approve session")

CQ说明 = "点击下方表情快速授权：\n" + '\n'.join(f"[CQ:face,id={k}]代表{v}" for k, v in 表情ID授权.items())
CQ说明2 = "点击下方表情快速授权：\n" + '\n'.join(
    f"[CQ:face,id={k}]代表{v}"
    for k, v in 表情ID授权.items()
    if k != "324"
)

# 结构体说明 = [{"type": "text", "data": {"text": "点击下方表情快速授权："}}] + [
#     item
#     for k, v in 表情ID授权.items()
#     for item in (
#         {"type": "face", "data": {"id": k}},
#         {"type": "text", "data": {"text": f"代表{v}"}},
#     )
# ]


class NapCat适配器(BasePlatformAdapter):
    """NapCat QQ 适配器 — 反向 WS 模式。"""

    def __init__(self, config: PlatformConfig):
        try:
            super().__init__(config, Platform("NapCat"))
            extra_config = config.extra or {}
            self.cfg = Config(extra_config)
            cfg = self.cfg

            print()
            if cfg.允许所有用户:
                打印("配置：⚠️ 已开启允许所有QQ，白名单将不生效", 颜色="\033[33m")
            elif cfg.允许的用户:
                打印(f"配置：未开启允许所有用户，{len(cfg.允许的用户)}个白名单用户：{'，'.join(cfg.允许的用户)}")
            else:
                print()
                打印(
                    "配置：未开启允许所有QQ，且allowed_qqs为空或未配置！"
                    "请配置 NAPCAT_ALLOWED_QQS 环境变量或在插件配置中设置 allowed_qqs，否则不会处理任何消息",
                    颜色="\033[91m"
                )
                if sys.stdin is not None and sys.stdin.isatty():
                    while True:
                        print()
                        cols = shutil.get_terminal_size().columns  # 拿不到时默认 80
                        n = max(1, cols * 2 // 3)
                        print('-' * n)
                        ipu = input(
                            "\033[33m你还未配置允许的QQ，请输入你的QQ号或允许使用Hermes机器人的QQ以能正常使用"
                            "（多个QQ使用逗号分隔，*代表所有，回车确认，输入q退出填写）\n\033[32m：\033[0m"
                        ).strip()
                        if not ipu:
                            print("请输入允许使用Hermes机器人的QQ，输入q回车退出填写")
                            continue
                        if ipu.lower() == "q":
                            print("\033[91m⚠️ 你已取消配置，将会导致你在QQ任何地方给机器人发消息都不会响应\033[0m")
                            print("\033[91m⚠️ 你已取消配置，将会导致你在QQ任何地方给机器人发消息都不会响应\033[0m")
                            break
                        if ipu != "*":
                            h5 = [x.strip() for x in ''.join(ipu.split()).replace("，", ",").split(",")]
                            if not h5 or not all(x.isdigit() for x in h5):
                                print("\033[31m错误，QQ号应该是数字，多个用逗号分隔\033[0m")
                                continue
                        os.environ['NAPCAT_ALLOWED_QQS'] = ipu
                        self.cfg = Config(self.config.extra)
                        cfg = self.cfg
                        if cfg.允许所有用户:
                            print(f"解析结果：\033[33m⚠️ 允许所有QQ！请谨慎使用\033[0m")
                            print(f"解析结果：\033[33m⚠️ 允许所有QQ！请谨慎使用\033[0m")
                        else:
                            print(f"解析结果：允许{len(cfg.允许的用户)}个QQ：{'，'.join(cfg.允许的用户)}")
                        ipu2 = input("\033[34m是否正确，输入y回车确认：\033[0m").strip()
                        if ipu2.lower() == "y":
                            from hermes_constants import get_env_path
                            env_path = get_env_path()
                            d9 = ""
                            if Path(env_path).is_file():
                                with open(env_path, "r", encoding="utf-8-sig") as f:
                                    d9 = f.read()
                            if "NAPCAT_ALLOWED_QQS" in d9:
                                lines = d9.split("\n")
                                ls4 = [
                                    i for i in lines
                                    if not ("NAPCAT_ALLOWED_QQS" in i and not i.strip().startswith("#"))
                                ]
                                d9 = "\n".join(ls4)
                            t4 = f"\n\n# NapCat适配器允许的QQ，多个QQ使用逗号分隔\nNAPCAT_ALLOWED_QQS={ipu}\n"
                            new_content = d9.rstrip() + t4
                            # 同目录下写临时文件
                            tmp_path = str(env_path) + ".tmp"
                            with open(tmp_path, "w", encoding="utf-8") as f:
                                f.write(new_content)
                            os.replace(tmp_path, env_path)
                            print(
                                f"\033[94m\n\n已将允许的QQ写入到Hermes的环境变量文件`{env_path}`末尾，，如需调整可前往修改\n"
                                f"等机器人连上之后，你可私聊机器人发送 {cfg.指令前缀}status 查看Hermes状态\n\n\033[0m"
                            )
                            time.sleep(2)  # 同步阻塞一下防止日志飞过
                            break

                        print("\n重新填写")
                    if not (cfg.允许所有群 or cfg.允许的群):
                        print()
                        ipu2 = input("\033[34m你还未配置允许的群聊，是否现在配置？(y/n)：\033[0m").strip().lower()
                        if ipu2 == "y":
                            while True:
                                print()
                                cols = shutil.get_terminal_size().columns  # 拿不到时默认 80
                                n = max(1, cols * 2 // 3)
                                print('-' * n)
                                ip3 = input(
                                    "\033[34m请输入需要允许使用Hermes的群的群号，"
                                    "（多个群号使用逗号分隔，回车确认，输入q退出填写）\n\033[32m：\033[0m"
                                )
                                if not ip3:
                                    print("请输入允许使用Hermes机器人的群号，输入q回车退出填写")
                                    continue
                                if ip3.lower() == "q":
                                    print(f"\033[33m未配置允许的群，将只能在私聊使用\033[0m")
                                    break
                                if ip3 != "*":
                                    h5 = [x.strip() for x in ''.join(ip3.split()).replace("，", ",").split(",")]
                                    if not h5 or not all(x.isdigit() for x in h5):
                                        print("错误，群号号应该是数字，多个用逗号分隔")
                                        continue
                                os.environ['NAPCAT_ALLOWED_GROUPS'] = ip3
                                self.cfg = Config(self.config.extra)
                                cfg = self.cfg
                                if cfg.允许所有群:
                                    print(f"解析结果：\033[33m⚠️ 允许所有群！但群内仍需允许的QQ才能使用\033[0m")
                                else:
                                    print(f"解析结果：允许{len(cfg.允许的群)}个群：{'，'.join(cfg.允许的群)}")
                                ip4 = input("\033[34m是否正确，输入y回车确认：\033[0m").strip()
                                if ip4.lower() == "y":
                                    from hermes_constants import get_env_path
                                    env_path = get_env_path()
                                    d9 = ""
                                    if Path(env_path).is_file():
                                        with open(env_path, "r", encoding="utf-8-sig") as f:
                                            d9 = f.read()
                                    if "NAPCAT_ALLOWED_GROUPS" in d9:
                                        lines = d9.split("\n")
                                        ls4 = [
                                            i for i in lines
                                            if not ("NAPCAT_ALLOWED_GROUPS" in i and not i.strip().startswith("#"))
                                        ]
                                        d9 = "\n".join(ls4)
                                    t4 = f"\n\n# NapCat适配器允许的群号，多个群号使用逗号分隔\nNAPCAT_ALLOWED_GROUPS={ip3}\n"
                                    new_content = d9.rstrip() + t4
                                    # 同目录下写临时文件
                                    tmp_path = str(env_path) + ".tmp"
                                    with open(tmp_path, "w", encoding="utf-8") as f:
                                        f.write(new_content)
                                    os.replace(tmp_path, env_path)
                                    print(
                                        f"\033[94m\n\n已将允许的群号写入到Hermes的环境变量文件`{env_path}`末尾，如需调整可前往修改\n"
                                    )
                                    time.sleep(1)
                                    break
                                print("\n重新填写")

            打印(f"配置：指令前缀={cfg.指令前缀}，合并转发阈值={cfg.合并转发阈值}")
            if cfg.允许所有群:
                打印("配置：已开启允许所有群，白名单将不生效", 颜色="\033[33m")
            elif cfg.允许的群:
                打印(f"配置：未开启允许所有群，{len(cfg.允许的群)}个白名单群：{'，'.join(cfg.允许的群)}")
            else:
                打印("配置：未启用任何群聊，将只能在私聊唤醒")
            下载限制 = '  '.join(
                f"{k}={'不限制' if v == float('inf') else str(v // 1024 // 1024) + 'MB'}"
                for k, v in cfg.下载限制.items()
            )
            打印(f"配置：下载限制：{下载限制}")
            if cfg.正则列表:
                l4 = '\n\t'.join(正则 for 正则 in cfg.正则列表)
                打印(f"配置：{len(cfg.正则列表)}个正则触发：\n{l4}")
            else:
                打印("配置：关键词触发：（无）")
            打印(f"配置：插件日志级别={cfg.日志级别}，{'开启' if cfg.自动发送本地文件 else '已关闭'}自动发送本地文件")
            打印()
            打印(f"配置：监听地址={cfg.ws_host}，端口={cfg.ws_port}，令牌={'已设置' if cfg.ws_token else '未设置'}")

            self.ws = WS(
                self.处理WS事件,
                self.cfg.ws_host,
                self.cfg.ws_port,
                self.cfg.ws_token,
            )

        except (TypeError, ValueError) as e:
            raise RuntimeError(
                f"😭NapCat适配器初始化失败！请检查配置或复制日志求助AI，若无法解决请向我们提交反馈"
                f" https://github.com/landamao/hermes-qq-onebot/issues \n{e}"
            ) from e

        except Exception as e:
            raise RuntimeError(
                f"😭NapCat适配器初始化失败！可复制日志求助AI，或向我们提交反馈"
                f" https://github.com/landamao/hermes-qq-onebot/issues \n{e}"
            ) from e

        self.会话信息缓存: 简易LRU缓存[str, ChatInfo] = 简易LRU缓存(最大容量=2000)
        self.授权消息记录: 简易LRU缓存[str, str] = 简易LRU缓存(最大容量=200)
        self.通过该消息 = self.cfg.通过该用户
        设置实例(self.ws, self.cfg)

    # 连接生命周期

    @property
    def send_path_degraded(self) -> bool:
        """反向 WS 服务端在跑，但 NapCat 客户端还没连上/已掉线。"""
        return not self.ws.已连接

    @property
    def is_connected(self) -> bool:
        """对 Hermes 而言，只有 NapCat 客户端实际在线才算已连接。"""
        return self._running and self.ws.已连接

    async def connect(self, *_, **__) -> bool:
        """启动反向 WS 服务端，等待 NapCat 连接。"""
        # 客户端连上/断开时同步适配器状态
        self.ws.连接回调 = self._mark_connected
        # 新版基类若已内置 _mark_degraded 就用官方的，否则用本插件兜底，避免覆盖
        self.ws.断开回调 = getattr(self, "_mark_degraded", self._napcat_mark_degraded)
        await self.ws.启动()
        # listener 已在听但客户端未连：send_path_degraded 会让状态显示为 degraded
        self._mark_connected()
        return True

    async def disconnect(self, *_, **__):
        """停止服务端并清理资源。"""
        # 关停期间不要再让连接回调改状态，最终统一标记为 disconnected
        self.ws.连接回调 = None
        self.ws.断开回调 = None
        await self.ws.停止()

        self._mark_disconnected()

    def _napcat_mark_degraded(self) -> None:
        """
        老版本 Hermes（如 v0.15.x）的 BasePlatformAdapter 只有
        _mark_connected / _mark_disconnected，没有 _mark_degraded
        """
        self._running = True
        self._write_runtime_status_safe(
            "degraded",
            platform_state="degraded",
            error_code=None,
            error_message="NapCat 客户端未连接",
        )

    # 事件处理（接收链路）

    async def 处理WS事件(self, data: dict):
        """WS 事件分发入口。"""
        logger.debug(f"收到消息：{(data.get('raw_message') or '(其他事件)')[:50]}")
        try:
            await self.处理所有消息(data)
        except Exception as e:
            logger.error(f"处理消息事件发送异常：{e}", exc_info=True)

    async def 处理所有消息(self, data: dict):
        """处理所有事件"""
        # 优先过滤未允许的
        uid = str(data.get("user_id") or "")
        # 过滤自身消息
        if uid == str(data.get("self_id")):
            return
        gid = str(data.get("group_id") or "")
        if not self.通过该消息(uid, gid):
            logger.debug(f"{'群='+gid+'  ' if gid else ''}QQ={uid}未通过授权使用，丢弃")
            return
        post_type = data.get("post_type")
        if post_type == "message":
            await self.处理普通消息(data)
        elif post_type == "notice":
            await self.处理通知消息(data)

    async def 处理通知消息(self, data: dict):
        """处理通知类消息，贴表情"""
        if data.get("notice_type") != "group_msg_emoji_like":
            return
        likes = data.get("likes")
        if not likes:
            return
        for i in likes:
            表情ID = str(i['emoji_id'])
            if 表情ID in 表情ID授权:
                break
        else:
            return
        被贴表情的消息ID = str(data["message_id"])
        if 被贴表情的消息ID not in self.授权消息记录:
            return
        授权消息的文本 = self.授权消息记录[被贴表情的消息ID]
        uid = str(data.get("user_id") or "")
        gid = str(data.get("group_id") or "")
        name = await self.ws.获取昵称(uid=uid, gid=gid) or f"QQ用户{uid}"

        if gid:
            chat_id = f"napcat_group_{gid}"
            chat_name = await self.ws.获取群名(gid) or f"QQ群{gid}"
        else:
            chat_id = f"napcat_private_{uid}"
            chat_name = name
        来源 = self.build_source(
            chat_id=chat_id,
            chat_name=chat_name,
            user_id=str(uid),
            user_name=name,
            chat_type="group" if gid else "dm"
        )

        # 表情ID授权 = {
        #     "478": "批准一次",
        #     "479": "拒绝或取消",
        #     "324": "批准本会话",
        #     "320": "始终批准"
        # }

        if 表情ID == "478":
            文本 = "/approve"
        elif 表情ID == "479":
            if "/deny" in 授权消息的文本:
                文本 = "/deny"
            elif "/cancel" in 授权消息的文本:
                文本 = "/cancel"
            else:
                文本 = "/deny"
        elif 表情ID == "320":
            if "/approve always" in 授权消息的文本:
                文本 = "/approve always"
            elif "/always" in 授权消息的文本:
                文本 = "/always"
            else:
                文本 = "/approve always"
        elif 表情ID == "324":
            文本 = "/approve session"
        else:
            logger.warning(f"意外的未识别表情ID：{表情ID}")
            return

        事件 = MessageEvent(
            message_type=MessageType.TEXT,
            text=文本,
            source=来源,
            raw_message=data,
        )

        logger.info(f"快速授权，发给网关：{文本}")

        self.授权消息记录.pop(被贴表情的消息ID, None)

        await self.handle_message(事件)

        # 通知事件没有实体消息不可贴表情

    async def 处理普通消息(self, data: dict):
        """处理消息事件"""
        event = Message(data)
        gid = event.group_id
        uid = event.user_id
        cfg = self.cfg
        组件列表: Mlist = event.组件列表
        if not 组件列表:
            logger.warning(f"未解析到任何信息，此消息将被丢弃，raw={data}")
            return
        艾特了自己 = False
        艾特了他人 = False
        reply:Reply|None = None
        指令文本列: Mlist = 组件列表.copy()
        del_idxs = set()
        for idx, i in enumerate(组件列表):
            if isinstance(i, At):
                if i.艾特自己:
                    艾特了自己 = True
                    not 艾特了他人 and del_idxs.add(idx)
                else:
                    艾特了他人 = True
            elif isinstance(i, Reply):
                reply = i  # 一个消息只会有一个回复组件
                组件列表 = 组件列表.copy()
                del_idxs.add(idx)
                del 组件列表[idx]

        if del_idxs:
            指令文本列 = Mlist(x for i, x in enumerate(指令文本列) if i not in del_idxs)

        是指令 = False
        正则通过 = False
        patt = None
        临时最终文本列: Mlist
        是私聊触发 = False
        if 指令文本列.to_str().startswith(cfg.指令前缀):
            是指令 = True
            临时最终文本列 = 指令文本列
        elif (not event.is_group) and cfg.私聊总是触发:
            是私聊触发 = True
            临时最终文本列 = 组件列表
        else:
            临时最终文本列 = 组件列表
            t8 = 组件列表.to_str()
            for pat in cfg.正则编译列表:
                if pat.search(t8):
                    正则通过 = True
                    patt = pat
                    break

        通过 = bool(
            是私聊触发 or (是指令 and (not 艾特了他人))
            or (艾特了自己 and cfg.艾特触发) or 正则通过
        )

        if not 通过:
            if 是指令:
                logger.debug(f"{'群=' + gid + '  ' if gid else ''}QQ={uid}：指令消息包含艾特其他人，丢弃")
            else:
                logger.debug(f"{'群=' + gid + '  ' if gid else ''}QQ={uid}：消息未通过正则匹配，丢弃")
            return

        # 通过了才下载
        await 临时最终文本列.get_all()
        临时最终文本 = 临时最终文本列.to_str()
        if 是指令:
            pf = cfg.指令前缀
            t9 = 临时最终文本.removeprefix(pf).strip()
            if t9 in 中文授权表:  # 精准命中
                最终文本 = '/' + 中文授权表[t9]
            elif pf == '/':
                最终文本 = 临时最终文本
            else:
                最终文本 = 临时最终文本.replace(pf, '/', 1)
                logger.info(
                    (f"{临时最终文本[:50]}..." if len(临时最终文本) > 50 else 临时最终文本) +
                    " 指令转换=> " + (f"{最终文本[:50]}..." if len(最终文本) > 50 else 最终文本)
                )
        else:
            最终文本 = 临时最终文本

        relpy_text = None
        reply_id = None
        if reply:
            await reply.get()
            relpy_text = reply.to_str()
            reply_id = reply.id

        # get_all() 之后再替换
        if patt and cfg.匹配后删除:
            try:
                y8 = 最终文本
                最终文本 = patt.sub("", 最终文本).strip()
                logger.debug(f"正则匹配后删除：{y8} => {最终文本}")
                if not (最终文本 or relpy_text):
                    logger.warning(f"正则匹配删除后无内容，此消息将被丢弃")
                    return
            except Exception:
                pass

        if event.is_group:
            chat_id = f"napcat_group_{gid}"
            chat_name = event.group_name
        else:
            chat_id = f"napcat_private_{uid}"
            chat_name = event.user_name

        来源 = self.build_source(
            chat_id=chat_id,
            chat_name=chat_name,
            user_id=uid,
            user_name=event.user_name,
            chat_type="group" if event.is_group else "dm"
        )

        self.会话信息缓存[chat_id] = ChatInfo(
            chat_id=chat_id, chat_name=chat_name,
            target_id=event.target_id, group_id=gid, user_id=uid
        )

        事件 = MessageEvent(
            message_type=MessageType.TEXT,
            text=最终文本,
            source=来源,
            raw_message=data,
            message_id=event.message_id or None,
            reply_to_message_id=reply_id,
            reply_to_text=relpy_text,
        )

        logger.info(
            f"发送给网关：(Reply:{relpy_text}) {最终文本}"
            if relpy_text else
            f"发给网关：{最终文本}"
        )

        await self.handle_message(事件)

        if cfg.贴表情列表 and event.message_id:
            await self.ws.贴表情(msg_id=event.message_id, face_id=cfg.随机表情())

    async def get_chat_info(self, chat_id: str) -> dict:
        """获取会话信息。"""
        会话 = await self.解析会话ID(chat_id)
        if 会话.group_id:
            会话.chat_name = await self.ws.获取群名(会话.group_id) or 会话.chat_name
        elif 会话.user_id:
            会话.chat_name = await self.ws.获取昵称(uid=会话.user_id) or 会话.chat_name

        return {"name": 会话.chat_name, "type": 会话.英文类型, "chat_id": 会话.chat_id}

    # 发送方法（发送链路）

    async def send(
            self, chat_id: str, content: str, reply_to: str|None = None,
            metadata: dict[str, Any]|None = None
    ) -> SendResult:
        """发送消息"""
        会话 = await self.解析会话ID(chat_id)
        if not (会话.group_id or 会话.user_id):
            e = f"无法解析目标会话，chat_id={chat_id}，原文={content}"
            logger.error(e)
            return SendResult(success=False, error=e)
        data = await self.发送文本消息(content, 会话)
        if data.success:
            return SendResult(success=True, message_id=data.message_id or None)
        # 没连上属于暂时性失败，交给上层重试而不是当成永久失败
        return SendResult(success=False, error=data.message, retryable="未连接" in data.message)

    async def 解析会话ID(self, chat_id) -> ChatInfo:
        """解析会话ID"""
        if chat_id in self.会话信息缓存:
            会话 = self.会话信息缓存[chat_id]
        else:
            会话 = ChatInfo(chat_id=chat_id)
            if chat_id.startswith("napcat_group_"):
                会话.group_id = chat_id.removeprefix("napcat_group_")
                会话.chat_name = await self.ws.获取群名(会话.group_id) or f"QQ群{会话.group_id}"
                self.会话信息缓存[chat_id] = 会话
            elif chat_id.startswith("napcat_private_"):
                会话.user_id = chat_id.removeprefix("napcat_private_")
                会话.chat_name = await self.ws.获取昵称(uid=会话.user_id) or f"QQ用户{会话.user_id}"
                self.会话信息缓存[chat_id] = 会话
        return 会话

    async def 发送文本消息(self, text:str, 会话:ChatInfo, **kwargs) -> Result:
        """发送文本消息，长消息自动转成合并转发，合并转发时，CQ码单独发送"""
        需要授权 = False
        if any(i in text for i in 授权指令) and 会话.is_group:
            需要授权 = True
            text += "\n\n" + (CQ说明 if "/approve session" in text else CQ说明2)
        logger.info(f"发消息到QQ：{text}")
        if 会话.group_id:
            结果 = await self.ws.发送群聊消息(gid=会话.group_id, message=text, **kwargs)
        elif 会话.user_id:
            结果 = await self.ws.发送私聊消息(uid=会话.user_id, message=text, **kwargs)
        else:
            msg = f"无可用群ID或用户ID，会话信息={str(会话)}"
            logger.error(msg)
            结果 = Result(success=False, message=str(msg))
        t2 = text[:10] + '...' if len(text)> 10 else text
        if 结果.success:
            logger.debug(f"发送完成：{t2} => {结果.data or '(无data)'}")
            if 需要授权:
                async def 贴授权表情():
                    try:
                        msg_id = 结果.message_id
                        if msg_id:
                            self.授权消息记录[msg_id] = text
                            for eid in 表情ID授权:
                                if eid == "324" and "/approve session" not in text:
                                    continue  # 有些没有 /approve session 的
                                await asyncio.sleep(random.randint(10, 40) / 100)
                                await self.ws.贴表情(msg_id=msg_id, face_id=eid)
                    except Exception as e:
                        logger.warning(f"贴表情发生错误：{e}", exc_info=True)
                self.ws.添加任务(贴授权表情())
        else:
            logger.error(f"发送消息失败：{t2} => {结果.raw}")

        return 结果

    def extract_local_files(self, content) -> tuple[list[str], str]:
        if not self.cfg.自动发送本地文件:
            return [], content
        return super().extract_local_files(content)