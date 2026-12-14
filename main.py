import os, sys, time, random, asyncio, re
import shutil
from pathlib import Path
from typing import Any
from dataclasses import dataclass

from gateway.config import Platform, PlatformConfig
from gateway.platforms.base import BasePlatformAdapter, MessageEvent, MessageType, SendResult
from .config import Config
from .utils import *
from .ws import WS,Result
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

中文指令表 = {
    "批准": "approve",
    "批准一次": "approve",
    "会话批准": "approve session",
    "批准会话": "approve session",
    "一直批准": "approve always",
    "拒绝": "deny",
    "取消": "cancel",
    "状态": "status",
    "上下文": "context"
}
# 只支持这些，其他用英文或贴表情，比如/always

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

def 附件占位符(序号: int) -> str:
    """正则文本里代替附件的占位符：一个 Unicode 私用区字符，聊天里基本打不出来，普通关键词也匹配不到。"""
    return chr(0xE000 + 序号)

def 填回附件(文本: str, 附件列: list[File]) -> str:
    """把 附件占位符 换回附件现在的标签（下载过的就是本地路径）；占位符被正则删掉的附件补到末尾，不丢。"""
    for 序号, 附件 in enumerate(附件列):
        占位, 标签 = 附件占位符(序号), 附件.to_str().strip()
        文本 = 文本.replace(占位, 标签) if 占位 in 文本 else f"{文本} {标签}"
    return 文本.strip()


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

        except (TypeError, ValueError, OSError) as e:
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
        self.hermes消息: 简易LRU缓存[str, None] = 简易LRU缓存()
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
        logger.debug(f"收到消息：{省略(str(data.get('raw_message') or '(其他事件)'))}")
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
        name = await self.ws.获取昵称(user_id=uid, group_id=gid) or f"QQ用户{uid}"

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

        logger.info(f"快速授权，发给网关：'{文本}'")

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
        指令文本列 = Mlist()
        for idx, i in enumerate(组件列表):
            if isinstance(i, Text):
                指令文本列.append(i)
            if isinstance(i, At):
                if i.艾特自己:
                    艾特了自己 = True
                else:
                    艾特了他人 = True
            elif isinstance(i, Reply):
                reply = i  # 一个消息只会有一个回复组件
                组件列表 = 组件列表.copy()
                del 组件列表[idx]  # 删掉Reply，网关的Reply需要单独传入

        是指令 = False
        z0 = 指令文本列 and 指令文本列[0]
        if isinstance(z0, At) and z0.艾特自己:
            del 指令文本列[0]  # 去掉第一个艾特自己，通常我们会 @机器人 /help
        if 艾特了自己 and (not 艾特了他人) and len(组件列表) > 1:
            for idx, i in enumerate(组件列表):
                if isinstance(i, Text):
                    if isinstance(i, At) and i.艾特自己:
                        del 组件列表[idx]  # 如果第一个文本组件是艾特自己且没有其他人，那就去掉，夹在文本中间的艾特不去掉
                    break
        await 指令文本列.get_all()  # 先把艾特的get了，否则已经to_str了仍然不显示名字，由于昵称有缓存，所以问题不大
        正则通过 = False
        patt = None
        临时最终文本列: Mlist
        是私聊触发 = False
        正文本 = ""
        中间附件: list[File] = []
        指令文本 = 指令文本列.to_str()
        引用回复 = False
        if 指令文本.startswith(cfg.指令前缀):
            是指令 = True
            临时最终文本列 = 指令文本列
        elif (not event.is_group) and cfg.私聊总是触发:
            是私聊触发 = True
            临时最终文本列 = 组件列表
        elif 艾特了自己 and reply and reply.id in self.hermes消息:
            引用回复 = True
            临时最终文本列 = 组件列表
        else:
            临时最终文本列 = 组件列表
            正则列 = 临时最终文本列.copy()
            z = Mlist()
            y = Mlist()
            while 正则列 and isinstance(正则列[0], File):  # 移除前后的附件，让正则更好判断
                z.append(正则列.pop(0))
            while 正则列 and isinstance(正则列[-1], File):
                y.insert(0, 正则列.pop(-1))  # 从后往前取，插到前面才能保持原顺序
            # 中间的附件换成占位符：附件标签下载后会变（url= => file=），匹配和删除都在这份不变的文本上做，删完再填回
            for idx, i in enumerate(正则列):
                if isinstance(i, File):
                    正则列[idx] = Plain(f" {附件占位符(len(中间附件))} ")
                    中间附件.append(i)
            正文本 = 正则列.to_str()
            for pat in cfg.正则编译列表:
                if pat.search(正文本):
                    正则通过 = True
                    patt = pat
                    break

        通过 = bool(
            是私聊触发 or 是指令 or 引用回复
            or (艾特了自己 and cfg.艾特触发) or 正则通过
        )

        if not 通过:
            logger.debug(f"消息文本={填回附件(正文本, 中间附件) or '(无文本内容)'}：未通过正则匹配，或没被艾特唤醒，或不是指令，丢弃")
            return

        face_id = None  # 先把表情贴了，避免慢慢等下载
        if event.is_group and cfg.贴表情列表 and event.message_id:
            face_id = cfg.随机表情()
            await self.ws.贴表情(message_id=event.message_id, face_id=face_id)

        # 通过了才下载
        await 临时最终文本列.get_all()

        reply_text = None
        reply_id = None
        if reply:
            await reply.get()
            reply_text = reply.to_str()
            reply_id = reply.id

        # get_all() 之后再填回附件，标签才是下载后的本地路径
        if 引用回复:
            最终文本 = 临时最终文本列.to_str()
            logger.info(f"消息文本='{最终文本}'：引用并艾特了Hermes的消息，触发唤醒")
            reply_text = 省略(reply_text)
        elif patt and cfg.匹配后删除:
            原文本 = 填回附件(正文本, 中间附件)
            最正文本 = 填回附件(patt.sub("", 正文本).strip(), 中间附件)
            logger.debug(f"正则匹配后删除：{原文本} => {最正文本}")
            最终文本 = f"{z.to_str()} {最正文本} {y.to_str()}".strip()  # noqa
            if not (最终文本 or reply_text):
                if face_id:
                    await self.ws.贴表情(message_id=event.message_id, face_id=face_id, set=False)
                logger.warning(f"文本={原文本}，正则匹配删除后无任何内容，此消息将被丢弃")
                return
        elif 是指令:
            pf = cfg.指令前缀
            t9 = 指令文本.removeprefix(pf).strip()
            p0 = t9 and t9.split()[0]
            if p0 in 中文指令表:
                pp0 = '/' + 中文指令表[p0]
                最终文本 = pp0 + t9.removeprefix(p0)
            elif pf == '/':
                最终文本 = 指令文本
            else:
                最终文本 = 指令文本.replace(pf, '/', 1)
                logger.info(f"{省略(指令文本)}  指令转换=> {省略(最终文本)}")
            其他列 = Mlist( i for i in 组件列表 if not isinstance(i, Text))
            await 其他列.get_all()
            最终文本 = 最终文本 + ' ' + 其他列.to_str()  # 把附件加回到末尾
        else:
            最终文本 = 临时最终文本列.to_str()

        最终文本 = 最终文本.strip()  # 最后再执行一次，前面就不用担心了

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
            reply_to_text=reply_text,
        )

        logger.info(
            f"发送给网关：'(Reply:{reply_text}) {最终文本}'"
            if reply_text else
            f"发给网关：'{最终文本}'"
        )

        await self.handle_message(事件)

    async def get_chat_info(self, chat_id: str) -> dict:
        """获取会话信息。"""
        会话 = await self.解析会话ID(chat_id)
        if 会话.group_id:
            会话.chat_name = await self.ws.获取群名(会话.group_id) or 会话.chat_name
        elif 会话.user_id:
            会话.chat_name = await self.ws.获取昵称(user_id=会话.user_id) or 会话.chat_name

        return {"name": 会话.chat_name, "type": 会话.英文类型, "chat_id": 会话.chat_id}

    def 获取艾特目标(self) -> str | None:
        cfg = self.cfg
        if cfg.自动艾特 and cfg.允许的用户:
            if cfg.允许所有用户:
                return None
            return cfg.允许的用户[0]
        return None


    # 发送方法（发送链路）

    async def send(
            self, chat_id: str, content: str, reply_to: str|None = None,
            metadata: dict[str, Any]|None = None, **kwargs
    ) -> SendResult:
        """发送文本；审批和提醒行为由网关 metadata 明确决定。"""
        会话 = await self.解析会话ID(chat_id)
        if not (会话.group_id or 会话.user_id):
            e = f"无法解析目标会话，chat_id={chat_id}，原文={content}"
            logger.error(e)
            return SendResult(success=False, error=e)

        审批提示 = bool(metadata and metadata.get("is_approval_prompt") and 会话.is_group)
        最终消息 = bool(metadata and metadata.get("notify"))
        中途心跳 = bool(
            metadata and metadata.get("_interim_send") is True
            and content.startswith(("⏳", "⚠️"))
            and re.search(r"\d+\s*(?:分钟|分|min(?:ute)?s?)", content, re.IGNORECASE)
        )
        艾特目标 = ((会话.is_group and (审批提示 or 最终消息 or 中途心跳)) and self.获取艾特目标()) or None

        文本段 = []
        if content:
            文本段.append(content)
        if 艾特目标:
            文本段.insert(0, f"[CQ:at,qq={艾特目标}] ")
        if reply_to:
            文本段.insert(0, f"[CQ:reply,id={reply_to}] ")
        if 审批提示:
            文本段.append("\n\n" + (CQ说明 if "/approve session" in content else CQ说明2))

        文本 = ''.join(文本段) or "(无消息内容)"
        logger.info(f"发消息到QQ：{省略(文本, 120)}")
        结果 = await self.发送消息(会话=会话, message=文本)
        if not 结果.success:
            logger.error(f"发送消息失败：{省略(文本, 120)} => {结果.raw}")
            return SendResult(
                success=False, error=结果.message, raw_response=结果.raw,
                retryable="未连接" in 结果.message or "已断开" in 结果.message,
            )

        msg_id = 结果.message_id
        if msg_id:
            self.hermes消息[msg_id] = None
        logger.debug(f"发送完成：{省略(文本)} => {结果.data or '(无data)'}")

        async def 贴表情():
            try:
                if 审批提示:
                    if msg_id:
                        self.授权消息记录[msg_id] = content
                    for 表情ID in 表情ID授权:
                        if 表情ID == "324" and "/approve session" not in content:
                            continue
                        await asyncio.sleep(random.randint(10, 20) / 100)
                        await self.ws.贴表情(message_id=msg_id, face_id=表情ID)
                elif self.cfg.贴表情列表:
                    await self.ws.贴表情(message_id=msg_id, face_id=self.cfg.随机表情())
            except Exception as e2:
                logger.warning(f"贴表情发生错误：{e2}", exc_info=True)
        if msg_id and (审批提示 or self.cfg.贴表情列表):
            self.ws.添加任务(贴表情())

        return SendResult(success=True, message_id=msg_id or None, raw_response=结果.raw)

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
                会话.chat_name = await self.ws.获取昵称(user_id=会话.user_id) or f"QQ用户{会话.user_id}"
                self.会话信息缓存[chat_id] = 会话
        return 会话

    async def 发送消息(self, 会话: ChatInfo|str, message, **kwargs) -> Result:
        if isinstance(会话, str):
            会话 = await self.解析会话ID(会话)
        if 会话.group_id:
            return await self.ws.发送群聊消息(group_id=会话.group_id, message=message, **kwargs)
        elif 会话.user_id:
            return await self.ws.发送私聊消息(user_id=会话.user_id, message=message, **kwargs)
        else:
            e = f"发送消息失败，无法解析目标会话，chat_id={会话.chat_id}，原文={省略(message, 120)}"
            logger.error(e)
            return Result(success=False, message=e)

    async def send_image(
            self, chat_id: str, image_url: str, caption: str | None = None,
            reply_to: str | None = None, metadata: dict[str, Any] | None = None,
            **kwargs
    ) -> SendResult:
        会话 = await self.解析会话ID(chat_id)
        if not (会话.group_id or 会话.user_id):
            return SendResult(success=False, error=f"无法解析目标会话，chat_id={chat_id}")
        文本段 = []
        if reply_to:
            文本段.append(f"[CQ:reply,id={reply_to}] ")
        if u0 := (
                (会话.group_id and metadata and metadata.get("notify") and self.获取艾特目标()) or None
        ):
            文本段.append(f"[CQ:at,qq={u0}] ")  # noqa
        if caption:
            文本段.append(f"{caption} ")
        文本段.append(f"[CQ:image,file={image_url}]")
        结果 = await self.发送消息(会话=会话, message=''.join(文本段))
        return SendResult(
            success=结果.success, message_id=结果.message_id or None,
            error=None if 结果.success else 结果.message, raw_response=结果.raw,
            retryable="未连接" in 结果.message or "已断开" in 结果.message,
        )

    async def send_image_file(
            self, chat_id: str, image_path: str, caption: str | None = None,
            reply_to: str | None = None, metadata: dict[str, Any] | None = None, **kwargs
    ) -> SendResult:
        return await self.send_image(
            chat_id=chat_id, image_url=image_path, caption=caption,
            reply_to=reply_to, metadata=metadata, **kwargs
        )

    async def send_video(
            self, chat_id: str, video_path: str, caption: str | None = None,
            reply_to: str | None = None, metadata: dict[str, Any] | None = None,
            **kwargs
    ) -> SendResult:
        return await self.发送独立类消息(
            chat_id=chat_id, file_path=video_path, caption=caption,
            reply_to=reply_to, metadata=metadata,
            f__type='video',  **kwargs
        )

    async def send_voice(
            self, chat_id: str, audio_path: str, caption: str | None = None,
            reply_to: str | None = None, metadata: dict[str, Any] | None = None, **kwargs
    ) -> SendResult:
        return await self.发送独立类消息(
            chat_id=chat_id, file_path=audio_path, caption=caption,
            reply_to=reply_to, metadata=metadata,
            f__type='record',  **kwargs
        )

    async def send_document(
            self, chat_id: str, file_path: str, caption: str | None = None,
            file_name: str | None = None, reply_to: str | None = None,
            metadata: dict[str, Any] | None = None, **kwargs
    ) -> SendResult:
        return await self.发送独立类消息(
            chat_id=chat_id, file_path=file_path, caption=caption,
            file_name=file_name, reply_to=reply_to, metadata=metadata,
            f__type='file',  **kwargs
        )

    async def 发送独立类消息(
            self, chat_id: str, file_path: str, caption: str | None = None,
            file_name: str | None = None, reply_to: str | None = None,
            metadata: dict[str, Any] | None = None, f__type:str = 'file',
            **_
    ):
        """不支持与文本的消息"""
        会话 = await self.解析会话ID(chat_id)
        if not (会话.group_id or 会话.user_id):
            return SendResult(success=False, error=f"无法解析目标会话，chat_id={chat_id}")
        文本段 = []
        if caption:
            文本段.append(caption)
        if u0 := (
                (会话.group_id and metadata and metadata.get("notify") and self.获取艾特目标()) or None
        ):
            文本段.insert(0, f"[CQ:at,qq={u0}] ")  # noqa
        if reply_to:
            文本段.insert(0, f"[CQ:reply,id={reply_to}] ")
        if 文本段:
            await self.发送消息(会话=会话, message=''.join(文本段))
        if f__type == 'file':
            if 会话.is_group:
                结果 = await self.ws.上传群文件(
                    group_id=会话.group_id, path=file_path, name=file_name
                )
            else:
                结果 = await self.ws.上传私聊文件(
                    user_id=会话.user_id, path=file_path, name=file_name
                )
        else:
            消息 = [{"type": f__type, "data": {"file": file_path}}]
            结果 = await self.发送消息(会话=会话, message=消息)
        return SendResult(
            success=结果.success, message_id=结果.message_id or None,
            error=None if 结果.success else 结果.message, raw_response=结果.raw,
            retryable="未连接" in 结果.message or "已断开" in 结果.message,
        )

    def extract_local_files(self, content) -> tuple[list[str], str]:
        if not self.cfg.自动发送本地文件:
            return [], content
        return super().extract_local_files(content)