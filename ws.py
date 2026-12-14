from __future__ import annotations
import os, time, json, hmac, random, asyncio, websockets
from typing import Callable, Any, Coroutine, TypeVar
from dataclasses import dataclass, field, asdict
from urllib.parse import parse_qs, urlparse
from websockets.asyncio.server import ServerConnection
from websockets.protocol import State

from .utils import 打印, logger, 简易LRU缓存, 省略

T = TypeVar("T")


@dataclass
class Result:
    success:bool
    raw: dict[str, Any] | None = None
    message_id: str = ""
    message:str = ""
    """注意这通常是错误消息，如需组件需从data获取，如data.get("message")"""
    data:dict[str, Any] | list = field(default_factory=dict)

    def __post_init__(self):
        if self.raw is None:
            self.raw = asdict(self)

    def get(self, key, default=None):
        return self.__dict__.get(key, self.raw.get(key, default))

    def __getitem__(self, item):
        return self.__dict__[item] if item in self.__dict__ else self.raw[item]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Result:
        dt = data.get("data")
        if isinstance(dt, dict):
            message_id = str(dt.get("message_id") or "")
        else:
            message_id = ""
        return cls(
            success=data.get("status") == "ok",
            message_id=message_id,
            message=str(data.get("message") or data.get("msg") or ""),
            data=dt or {},
            raw=data
        )


def 令牌相同(收到的: str, 配置的: str) -> bool:
    """按字节比较令牌：compare_digest 不收含非 ASCII 字符的 str，中文令牌或请求头里的非 ASCII 字节都会让它抛 TypeError。
    websockets 用 surrogateescape 解码请求头，同样方式编码回去就是原始字节。"""
    return hmac.compare_digest(收到的.encode("utf-8", "surrogateescape"), 配置的.encode("utf-8", "surrogateescape"))


class WS:
    """反向 WebSocket 服务端（OneBot v11），配置在初始化时传入，启动时直接监听。

    同一时间只服务一个客户端。连接、Future、Event 都属于服务端所在的事件循环：调用API 可以在任意循环里调用，
    其余方法只在服务端循环上用，别的循环先经 在服务端循环执行 转过来。
    """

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
        self.循环: asyncio.AbstractEventLoop | None = None  # 服务端所在的事件循环，启动时记下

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

        self.循环 = asyncio.get_running_loop()
        self.服务端 = await websockets.serve(
            处理连接,
            self.地址,
            self.端口,
            ping_interval=20,
            ping_timeout=20,
            # websockets 默认单条消息最大 1 MiB，超了整条连接以 1009 断开，大群的成员列表这类响应就会超
            max_size=100 * 1024 * 1024,
        )
        f = f"反向WS服务端启动：ws://{self.地址}:{self.端口}，等待连接"
        logger.info(f)
        打印(f)

    @property
    def 已连接(self) -> bool:
        """检查是否已连接（存在连接实例且处于打开状态）。"""
        ws = self.ws连接实例
        return ws is not None and ws.state is State.OPEN

    @property
    def 未连接(self) -> bool:
        return not self.已连接

    async def 停止(self) -> None:
        """停止服务端并清理资源。"""
        服务端 = self.服务端
        self.服务端 = None  # 先清掉：停止期间和之后的调用直接返回失败
        self.客户端已连接.set()  # 唤醒还在等 NapCat 连上的调用，它们醒来看到服务端已停止就返回
        if self.ws连接实例:
            try:
                await self.ws连接实例.close()
            except Exception:
                pass
        if 服务端:
            服务端.close()
            await 服务端.wait_closed()

        for 任务 in list(self.后台任务集合):
            任务.cancel()
        if self.后台任务集合:
            await asyncio.gather(*self.后台任务集合, return_exceptions=True)
        self.后台任务集合.clear()

    async def 认证并处理连接(self, ws连接: ServerConnection) -> None:
        """认证 NapCat 连接，占到连接位后进入消息接收循环。"""
        对方地址 = getattr(ws连接, "remote_address", None)
        对方IP = f"{对方地址[0]}:{对方地址[1]}" if 对方地址 else "未知"
        if self.令牌:
            认证头 = ws连接.request.headers.get("Authorization", "")
            提取的令牌 = 认证头.removeprefix("Bearer ").strip()

            if not 提取的令牌:
                try:
                    查询参数 = parse_qs(urlparse(ws连接.request.path).query)
                    提取的令牌 = 查询参数.get("access_token", [""])[0]
                except Exception:
                    提取的令牌 = ""

            if not 令牌相同(提取的令牌, self.令牌):
                logger.warning(f"[Websocket认证失败] 对方IP={对方IP} 对方令牌={提取的令牌!r}")
                await ws连接.close(1008, "认证失败")
                return

            logger.info(f"[Websocket认证成功] IP={对方IP}")

        # 旧连接只在自己的接收循环退出后释放，新连接不能触发探活或接管。
        if self.ws连接实例 is not None:
            logger.warning(f"[反向WS] 已有客户端连接，拒绝新连接：{对方IP}")
            await ws连接.close(1008, "已有客户端连接")
            return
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
            self.释放连接(ws连接)

    def 释放连接(self, ws连接: ServerConnection) -> None:
        """当前连接断开时清理状态；不是当前连接就不动。"""
        if self.ws连接实例 is not ws连接:
            return
        self.ws连接实例 = None
        self.客户端已连接.clear()
        self.触发回调(self.断开回调)
        # 给失败结果而不是异常：调用API 只返回 Result，send 时就撞上断开的调用也不会留下没人取的异常
        for 正在等待 in self.待响应的.values():
            if not 正在等待.done():
                正在等待.set_result(Result(success=False, message="WebSocket 已断开"))
        self.待响应的.clear()

    def 添加任务(self, fc:Coroutine):
        任务 = asyncio.create_task(fc)
        self.后台任务集合.add(任务)
        任务.add_done_callback(self.后台任务结束)

    def 后台任务结束(self, 任务: asyncio.Task) -> None:
        """移出任务集合，任务里没处理的异常记到插件日志。

        没人取的异常 asyncio 只会在任务被回收时，用它自己的日志报一句 "Task exception was never retrieved"。
        """
        self.后台任务集合.discard(任务)
        if 任务.cancelled():
            return
        异常 = 任务.exception()
        if 异常 is not None:
            logger.error(f"反向WS后台任务错误: {异常}", exc_info=异常)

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
        if not rs.success:
            f = f"获取登录信息失败：{rs.message}"
            logger.warning(f)
            打印(f, 颜色='\033[33m')
            return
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
            if not isinstance(data, dict):
                logger.debug(f"反向WS: 非JSON对象消息: {raw[:200]}")
                return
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
            logger.error(f"反向WS事件处理错误,raw={raw}\n{e}", exc_info=True)

    async def 在服务端循环执行(self, 协程: Coroutine[Any, Any, T]) -> T:
        """在服务端所在的事件循环里执行协程并取回结果，可以从任意事件循环调用。

        连接、Future、Event 都绑定在服务端循环上。Hermes 在工具线程自己的循环里跑异步工具，在那边直接用的话，
        服务端这边 set_result 唤不醒那边的循环：回执早到了，也要等 wait_for 超时（默认 120 秒）才返回；
        Event 还会绑在第一个等它的循环上，之后别的循环再等就抛 RuntimeError。
        """
        循环 = self.循环
        if 循环 is None or 循环 is asyncio.get_running_loop():
            return await 协程
        if not 循环.is_running():
            协程.close()
            raise ConnectionError("反向WS服务端所在的事件循环已停止")
        return await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(协程, 循环))

    async def 调用API(self, 动作: str, 参数: dict, 超时秒数: float = 120.0) -> Result:
        """调用 OneBot API 并等待响应，可以在任意事件循环里调用。"""
        logger.debug(f"[WS] 收到API请求：{动作} => {省略(参数)}")
        if self.服务端 is None:
            return Result(success=False, message="反向WS服务端未启动")
        try:
            return await self.在服务端循环执行(self._调用API(动作, 参数, 超时秒数))
        except ConnectionError as e:
            return Result(success=False, message=str(e))

    async def _调用API(self, 动作: str, 参数: dict, 超时秒数: float) -> Result:
        """调用API 的实际执行部分，只在服务端循环上跑；等连接、发送、等响应合计不超过 超时秒数。"""
        截止时间 = asyncio.get_running_loop().time() + 超时秒数
        # 反向 WS 的 listener 在听不代表 NapCat 已连上。启动通知或首条消息可能
        # 比客户端早到，这里先等一小段时间，避免直接撞上“WebSocket 未连接”。
        # 停止() 会唤醒这个等待；从别的循环转过来的调用可能停止后才开始跑，就不用等了。
        if not self.已连接 and self.服务端 is not None:
            等待秒数 = min(self.等待连接秒数, 超时秒数)
            try:
                await asyncio.wait_for(self.客户端已连接.wait(), timeout=等待秒数)
            except asyncio.TimeoutError:
                return Result(success=False, message="NapCat 客户端未连接")
        if self.服务端 is None:
            return Result(success=False, message="反向WS服务端已停止")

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
            # NapCat 不读数据时，send 会一直等写缓冲腾出空间，所以发送也要算在超时里
            async with asyncio.timeout_at(截止时间):
                await ws连接.send(数据包)
                return await future
        except asyncio.TimeoutError:
            return Result(success=False, message=f"WebSocket 调用「{动作}」超时未响应")
        except websockets.exceptions.ConnectionClosed as e:
            return Result(success=False, message=f"连接已关闭: {e}")
        finally:
            self.待响应的.pop(回显标识, None)  # noqa

    def 处理echo响应(self, 数据: dict) -> None:
        """处理 WebSocket 返回的带 echo 的响应。"""
        回显标识 = 数据.get("echo")
        if not isinstance(回显标识, str) or not 回显标识:  # 发出去的 echo 都是字符串，别的不是回给我们的
            return
        future = self.待响应的.pop(回显标识, None)
        if future and not future.done():
            future.set_result(Result.from_dict(数据))

    # ── API 封装 ────

    async def 发送私聊消息(self, user_id: str | int, message, **kwargs) -> Result:
        return await self.调用API("send_private_msg", {
            "user_id": user_id,
            "message": message
        } | kwargs)

    async def 发送群聊消息(self, group_id: str | int, message, **kwargs) -> Result:
        return await self.调用API("send_group_msg", {
            "group_id": group_id,
            "message": message
        } | kwargs)

    async def 发送消息(self, message, user_id:int|str|None=None, group_id:int|str|None=None, **kwargs):
        return await self.调用API("send_msg", {
            "group_id": group_id or None,
            "user_id": user_id or None,
            "message": message
        } | kwargs)

    async def 获取群名(self, group_id: int|str) -> str:
        if group_id in self.名称缓存:
            return self.名称缓存[group_id]
        rs = await self.调用API("get_group_info", {"group_id": group_id})
        if rs.success:
            n = rs.data.get('group_name') or ""
            if n:
                self.名称缓存[group_id] = n
            return n
        return ""

    async def 获取文件(self, file_id: str|int) -> Result:
        return await self.调用API("get_file", {"file_id": file_id})

    async def 获取消息(self, message_id: str | int) -> Result:
        return await self.调用API("get_msg", {"message_id": message_id})

    async def 上传群文件(self, group_id: int|str, path: str, name: str = "") -> Result:
        return await self.调用API("upload_group_file", {
            "group_id": group_id,
            "file": path,
            "name": name or os.path.basename(path)
        })

    async def 上传私聊文件(self, user_id: int|str, path: str, name: str = "") -> Result:
        return await self.调用API("upload_private_file", {
            "user_id": user_id,
            "file": path,
            "name": name or os.path.basename(path)
        })

    async def 发送合并转发(self, user_id:int|str|None,group_id: int|str|None, messages: list, **kwargs) -> Result:
        return await self.调用API("send_forward_msg", {
            "group_id": group_id or None,
            "user_id": user_id or None,
            "messages": messages
        } | kwargs)

    async def 贴表情(self, message_id: int | str, face_id: int | str, set=True) -> Result: # noqa
        return await self.调用API("set_msg_emoji_like", {
            "message_id": message_id,
            "emoji_id": face_id,
            "set": set
        })

    async def 戳一戳(self, user_id: int|str, group_id:str|int=None) -> Result:
        return await self.调用API("send_poke", {"user_id": user_id, "group_id":group_id or None})

    async def 获取昵称(self, user_id:str|int, group_id:str|int=None) -> str:
        key = f"{user_id}|{group_id}"
        if key in self.名称缓存:
            return self.名称缓存[key]
        await asyncio.sleep(random.randint(2, 10)/100)
        if group_id:
            rs = await self.调用API("get_group_member_info", {"group_id": group_id, "user_id": user_id})
            if rs.success:
                n = rs.data.get('card') or rs.data.get('nickname') or ""
                if n:
                    self.名称缓存[key] = n
                    return n
        # 群的获取失败也回退陌生人信息
        rs = await self.调用API("get_stranger_info", {"user_id": user_id})
        if rs.success:
            n = rs.data.get('nickname') or ""
            if n:
                self.名称缓存[key] = n
                return n
        return ""