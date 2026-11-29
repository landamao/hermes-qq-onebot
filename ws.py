from __future__ import annotations
import os, time, json, hmac, random, asyncio, websockets
from typing import Callable, Any, Coroutine
from dataclasses import dataclass, field, asdict
from urllib.parse import parse_qs, urlparse
from websockets.asyncio.server import ServerConnection

from .utils import 打印, logger, 简易LRU缓存

@dataclass
class Result:
    success:bool
    raw: dict[str, Any] | None = None
    message_id: str = ""
    message:str = ""
    """注意这通常是错误消息，如需组件需从data获取，如data.get("message")"""
    data:dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if self.raw is None:
            self.raw = asdict(self)

    def get(self, key, default=None):
        return self.__dict__.get(key, self.raw.get(key, default))

    def __getitem__(self, item):
        return self.__dict__.get(item, self.raw[item])

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Result:
        return cls(
            success=data.get("status") == "ok",
            message_id=str((data.get("data") or {}).get("message_id") or ""),
            message=str(data.get("message") or data.get("msg") or ""),
            data=data.get("data") or {},
            raw=data
        )

class WS:
    """反向 WebSocket 服务端（OneBot v11），配置在初始化时传入，启动时直接监听。"""

    def __init__(
        self,
        事件处理器,
        监听地址: str = "127.0.0.1",
        监听端口: int = 6700,
        访问令牌: str = "",
    ):
        """
        参数:
            事件处理器: 异步回调，处理收到的 OneBot 事件。
            监听地址: 绑定地址（如 "0.0.0.0" 或 "127.0.0.1"）。
            监听端口: 绑定端口（如 6700）。
            访问令牌: 可选 Bearer token，用于认证 NapCat 等客户端。
        """
        self.事件处理器 = 事件处理器
        self.地址 = 监听地址
        self.端口 = 监听端口
        self.令牌 = 访问令牌

        self.ws连接实例: ServerConnection | None = None
        self.待响应的: dict[str, asyncio.Future] = {}
        self.计数器: int = 0
        self.心跳数 = 0
        self.下次刷新 = random.randint(150, 300)
        self.服务端 = None

        # 客户端是否真的连上来（反向 WS 的 listener 在听 ≠ NapCat 在线）
        self.客户端已连接 = asyncio.Event()
        self.连接回调: Callable[[], None] | None = None
        self.断开回调: Callable[[], None] | None = None
        # 发送前最多等客户端连上多久（秒），给启动/重连留出空窗
        self.等待连接秒数: float = 40.0  # Napc的重连默认值是30秒，多等10秒

        self.bot_id = None
        self.bot_name = None

        self.后台任务集合: set[asyncio.Task] = set()

        self.名称缓存:简易LRU缓存[str, str] = 简易LRU缓存()

    async def 启动(self) -> None:
        """启动反向 WS 服务端"""
        async def 处理连接(ws连接: ServerConnection):
            await self.认证并处理连接(ws连接) # type: ignore[attr-defined]

        self.服务端 = await websockets.serve(
            处理连接,
            self.地址,
            self.端口,
            ping_interval=20,
            ping_timeout=20,
        )
        f = f"反向WS服务端启动：ws://{self.地址}:{self.端口}，等待连接"
        logger.info(f)
        打印(f)

    @property
    def 已连接(self) -> bool:
        """检查是否已连接（存在连接实例且处于打开状态）。"""
        ws = self.ws连接实例
        if ws is None:
            return False
        try:
            # websockets >= 13 使用 state 属性，State.OPEN 表示连接打开
            return ws.state.name == "OPEN"
        except AttributeError:
            # 兜底：老版本没有 state，用 close_code 判断（未关闭为 None）
            return getattr(ws, "close_code", 1) is None

    @property
    def 未连接(self) -> bool:
        return not self.已连接

    async def 停止(self) -> None:
        """停止服务端并清理资源。"""
        if self.ws连接实例:
            try:
                await self.ws连接实例.close()
            except Exception:
                pass
        if self.服务端:
            self.服务端.close()
            await self.服务端.wait_closed()

        for 任务 in list(self.后台任务集合):
            任务.cancel()
        if self.后台任务集合:
            await asyncio.gather(*self.后台任务集合, return_exceptions=True)
        self.后台任务集合.clear()

    async def 认证并处理连接(self, ws连接) -> None:
        """认证 NapCat 连接，然后进入消息接收循环。"""
        if self.令牌:
            认证头 = ws连接.request.headers.get("Authorization", "")
            提取的令牌 = 认证头.removeprefix("Bearer ").strip()

            if not 提取的令牌:
                try:
                    查询参数 = parse_qs(urlparse(ws连接.request.path).query)
                    提取的令牌 = 查询参数.get("access_token", [""])[0]
                except Exception:
                    提取的令牌 = ""

            对方地址 = getattr(ws连接, "remote_address", None)
            对方IP = f"{对方地址[0]}:{对方地址[1]}" if 对方地址 else "未知"

            if not hmac.compare_digest(提取的令牌, self.令牌):
                logger.warning(f"[Websocket认证失败] 对方IP={对方IP} 对方令牌={提取的令牌!r}")
                await ws连接.close(1008, "认证失败")
                return

            logger.info(f"[Websocket认证成功] IP={对方IP}")

        # 认证通过才算“客户端在线”，此时才允许调用API发送
        self.ws连接实例 = ws连接
        self.客户端已连接.set()
        f = f"反向WS客户端已连接：{ws连接.remote_address}"
        logger.info(f)
        打印(f)
        self.触发回调(self.连接回调)
        try:
            self.添加任务(self.获取登录信息())
            async for raw in ws连接:
                self.添加任务(self.处理消息(raw))
        except websockets.ConnectionClosed as e:
            f = f"反向WS连接关闭: rcvd={e.rcvd} sent={e.sent}"
            logger.warning(f)
            打印(f, 颜色='\033[33m')
        except Exception as e:
            f = f"反向WS处理错误: {e}"
            logger.error(f, exc_info=True)
            打印(f, 颜色='\033[33m')
        finally:
            f = "反向WS客户端已断开"
            logger.warning(f)
            打印(f, 颜色='\033[33m')
            # 只有当前连接才清理状态，避免旧连接把新连接清掉
            if self.ws连接实例 is ws连接:
                self.ws连接实例 = None
                self.客户端已连接.clear()
                self.触发回调(self.断开回调)
                for 正在等待 in self.待响应的.values():
                    if not 正在等待.done():
                        正在等待.set_exception(ConnectionError("WebSocket 已断开"))
                self.待响应的.clear()

    def 添加任务(self, fc:Coroutine):
        任务 = asyncio.create_task(fc)
        self.后台任务集合.add(任务)
        任务.add_done_callback(self.后台任务集合.discard)

    @staticmethod
    def 触发回调(回调: Callable[[], None] | None) -> None:
        """执行连接/断开回调，回调异常不影响接收循环。"""
        if 回调 is None:
            return
        try:
            回调()
        except Exception as e:
            logger.error(f"反向WS连接回调错误: {e}", exc_info=True)

    async def 获取登录信息(self):
        rs = await self.调用API("get_login_info", {})
        try:
            self.bot_id = rs.data['user_id']
            self.bot_name = rs.data['nickname']
            f = f"获取登录信息成功：{self.bot_name}({self.bot_id})"
            logger.info(f)
            打印(f)
        except Exception as e:
            f = f"获取登录信息失败：{e}"
            logger.warning(f, exc_info=True)
            打印(f, 颜色='\033[33m')

    async def 处理消息(self, raw: str) -> None:
        """解析并分发 WebSocket 消息。"""
        try:
            data = json.loads(raw)
            if "echo" in data:
                self.处理echo响应(data)
            elif data.get("post_type") == "meta_event":
                self.心跳数 += 1
                if self.心跳数 >= self.下次刷新:
                    await self.获取登录信息()
                    self.心跳数 = 0
                    self.下次刷新 = random.randint(150, 600)
                    self.名称缓存.clear()
            else:
                await self.事件处理器(data)

        except json.JSONDecodeError:
            logger.debug(f"反向WS: 非JSON消息: {raw[:200]}")
        except Exception as e:
            logger.error(f"反向WS事件处理错误: {e}", exc_info=True)

    async def 调用API(self, 动作: str, 参数: dict, 超时秒数: float = 120.0) -> Result:
        """调用 OneBot API 并等待响应。"""
        # 反向 WS 的 listener 在听不代表 NapCat 已连上。启动通知或首条消息可能
        # 比客户端早到，这里先等一小段时间，避免直接撞上“WebSocket 未连接”。
        if not self.已连接:
            等待秒数 = min(self.等待连接秒数, 超时秒数)
            try:
                await asyncio.wait_for(self.客户端已连接.wait(), timeout=等待秒数)
            except asyncio.TimeoutError:
                return Result(success=False, message="NapCat 客户端未连接")

        ws连接 = self.ws连接实例
        if ws连接 is None or not self.已连接:
            return Result(success=False, message="WebSocket 未连接")

        self.计数器 += 1
        回显标识 = f"napcat_{self.计数器}_{int(time.time() * 1000)}"

        数据包 = json.dumps({
            "action": 动作,
            "params": 参数,
            "echo": 回显标识,
        })

        future: asyncio.Future = asyncio.get_running_loop().create_future()
        self.待响应的[回显标识] = future

        try:
            await ws连接.send(数据包)
            return await asyncio.wait_for(future, timeout=超时秒数)
        except asyncio.TimeoutError:
            return Result(success=False, message=f"WebSocket 调用「{动作}」超时未响应")
        except websockets.exceptions.ConnectionClosed as e:
            return Result(success=False, message=f"连接已关闭: {e}")
        except ConnectionError as e:
            return Result(success=False, message=str(e))
        finally:
            self.待响应的.pop(回显标识, None)  # noqa

    def 处理echo响应(self, 数据: dict) -> None:
        """处理 WebSocket 返回的带 echo 的响应。"""
        回显标识 = 数据.get("echo")
        if not 回显标识:
            return
        future = self.待响应的.pop(回显标识, None)
        if future and not future.done():
            future.set_result(Result.from_dict(数据))

    # ── API 封装 ────

    async def 发送私聊消息(self, uid: str|int, message, **kwargs) -> Result:
        return await self.调用API("send_private_msg", {
            "user_id": uid,
            "message": message
        } | kwargs)

    async def 发送群聊消息(self, gid: str|int, message, **kwargs) -> Result:
        return await self.调用API("send_group_msg", {
            "group_id": gid,
            "message": message
        } | kwargs)

    async def 发送消息(self, message, uid:int|str|None=None, gid:int|str|None=None):
        return await self.调用API("send_msg", {
            "group_id": gid or None,
            "user_id": uid or None,
            "message": message
        })

    async def 获取群名(self, gid: int|str) -> str:
        if gid in self.名称缓存:
            return self.名称缓存[gid]
        rs = await self.调用API("get_group_info", {"group_id": gid})
        if rs.success:
            n = rs.data.get('group_name') or ""
            if n:
                self.名称缓存[gid] = n
            return n
        return ""

    async def 获取文件(self, file_id: str) -> Result:
        return await self.调用API("get_file", {"file_id": file_id})

    async def 获取消息(self, msg_id) -> Result:
        return await self.调用API("get_msg", {"message_id": msg_id})

    async def 上传群文件(self, gid: int, path: str, name: str = "") -> Result:
        return await self.调用API("upload_group_file", {
            "group_id": gid,
            "file": path,
            "name": name or os.path.basename(path)
        })

    async def 上传私聊文件(self, uid: int, path: str, name: str = "") -> Result:
        return await self.调用API("upload_private_file", {
            "user_id": uid,
            "file": path,
            "name": name or os.path.basename(path)
        })

    async def 发送合并转发(self, uid:int|str|None,gid: int|str|None, messages: list, **kwargs) -> Result:
        return await self.调用API("send_forward_msg", {
            "group_id": gid or None,
            "user_id": uid or None,
            "messages": messages
        } | kwargs)

    async def 贴表情(self, msg_id: int|str, face_id: int|str) -> Result:
        return await self.调用API("set_msg_emoji_like", {
            "message_id": msg_id,
            "emoji_id": face_id,
            "set": True
        })

    async def 戳一戳(self, uid: int|str, gid:str|int=None) -> Result:
        return await self.调用API("send_poke", {"user_id": uid, "group_id":gid or None})

    async def 获取昵称(self, uid:str|int, gid:str|int=None) -> str:
        key = f"{uid}|{gid}"
        if key in self.名称缓存:
            return self.名称缓存[key]
        await asyncio.sleep(random.randint(2, 10)/100)
        if gid:
            rs = await self.调用API("get_group_member_info", {"group_id": gid, "user_id": uid})
            if rs.success:
                n = rs.data.get('card') or rs.data.get('nickname') or ""
                if n:
                    self.名称缓存[key] = n
                    return n
        # 群的获取失败也回退陌生人信息
        rs = await self.调用API("get_stranger_info", {"user_id": uid})
        if rs.success:
            n = rs.data.get('nickname') or ""
            if n:
                self.名称缓存[key] = n
                return n
        return ""