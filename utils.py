from __future__ import annotations
import os, re, logging, httpx, asyncio, shutil, tempfile, uuid, hashlib
from pathlib import Path
from typing import Literal
from typing import Generic, TypeVar
from collections import OrderedDict
from urllib.request import url2pathname
from urllib.parse import unquote, urlparse

__all__ = [
    "FileType", "默认后缀表", "打印", "编译正则", "logger",
    "简易LRU缓存", "下载文件", "LEVEL_MAP", "省略", "文件MD5"
]

FileType  = Literal["图片", "语音", "视频", "文件"]
默认后缀表:dict[FileType, str] = {
    "图片": ".jpg",
    "语音": ".mp3",
    "视频": ".mp4",
    "文件": ".bin"
}


RESET = "\033[0m"
LEVEL_COLORS = {
    logging.DEBUG:    "\033[34m",
    logging.INFO:     "\033[32m",
    logging.WARNING:  "\033[33m",
    logging.ERROR:    "\033[31m",
    logging.CRITICAL: "\033[91m",
}

LEVEL_MAP = {
    "debug":    logging.DEBUG,
    "info":     logging.INFO,
    "warn":     logging.WARNING,
    "warning":  logging.WARNING,
    "error":    logging.ERROR,
    "crit":     logging.CRITICAL,
    "critical": logging.CRITICAL,
}

LEVEL_ABBREV = {
    "DEBUG":    "DBUG",
    "INFO":     "INFO",
    "WARNING":  "WARN",
    "ERROR":    "ERRO",
    "CRITICAL": "CRIT",
}


class ColorFormatter(logging.Formatter):
    default_time_format = "%m-%d %H:%M:%S"
    default_msec_format = "%s.%03d"

    FULL_COLOR_LEVEL = logging.WARNING
    _MSG_MARK = "\x00MSG\x00"

    def format(self, record: logging.LogRecord) -> str:
        color = LEVEL_COLORS.get(record.levelno)
        original = record.levelname
        record.levelname = LEVEL_ABBREV.get(original, original[:4].upper())
        try:
            text = super().format(record)
        finally:
            record.levelname = original

        if not color:
            return text
        if record.levelno >= self.FULL_COLOR_LEVEL:
            return f"{color}{text}{RESET}"
        return text  # 低级别的着色在 formatMessage 里处理

    def formatMessage(self, record: logging.LogRecord) -> str:
        color = LEVEL_COLORS.get(record.levelno)
        if not color or record.levelno >= self.FULL_COLOR_LEVEL:
            return super().formatMessage(record)

        msg = record.message
        record.message = self._MSG_MARK
        try:
            s = super().formatMessage(record)
        finally:
            record.message = msg

        head, _, tail = s.partition(self._MSG_MARK)
        head = f"{color}{head}{RESET}" if head else ""
        tail = f"{color}{tail}{RESET}" if tail else ""
        return f"{head}{msg}{tail}"



logger = logging.getLogger("NapCat")
logger.propagate = False                      # 无条件

if not logger.handlers:
    handler = logging.StreamHandler()
    fmt = "[%(asctime)s] [%(name)s] [%(levelname)s]: %(message)s"
    handler.setFormatter(ColorFormatter(fmt))
    logger.addHandler(handler)

def 打印(消息: str = "", 颜色:str="\033[32m") -> None:
    """绿色 print，不频繁的重要信息用（连接/断开/启动/异常）。"""
    b6 = not os.environ.get("NAPCAT_NO_PRINT", "").strip().lower() in ("yes", "true", "y", "1", "on")
    b6 and print(f"{颜色}[NapCat插件] {消息}\033[0m")


K = TypeVar("K")
V = TypeVar("V")

class 简易LRU缓存(Generic[K, V]):
    """轻量级 LRU 缓存，超过容量自动淘汰最久未用的条目。"""

    def __init__(self, 最大容量: int = 1000) -> None:
        self.缓存字典: OrderedDict[K, V] = OrderedDict()
        self.最大容量 = 最大容量
        self.pop = self.缓存字典.pop
        self.clear = self.缓存字典.clear

    def get(self, key: K, default: V = None) -> V:
        if key not in self.缓存字典:
            return default
        self.缓存字典.move_to_end(key)
        return self.缓存字典[key]

    def __setitem__(self, key: K, value: V) -> None:
        if key in self.缓存字典:
            self.缓存字典.move_to_end(key)
        self.缓存字典[key] = value
        if len(self.缓存字典) > self.最大容量:
            self.缓存字典.popitem(last=False)

    def __getitem__(self, key: K) -> V:
        self.缓存字典.move_to_end(key)
        return self.缓存字典[key]

    def __contains__(self, key: K) -> bool:
        return key in self.缓存字典

    def __len__(self) -> int:
        return len(self.缓存字典)


async def 下载文件(url: str, name: str | None = None) -> str | None:
    """下载文件到本地临时目录。
    name 可选：不传或传空时从 URL 路径推断；仍无效则使用随机名。
    支持 http://、https://、file:// 三种协议。
    成功返回本地文件路径；任何失败（协议不支持、网络错误、文件不存在等）返回 None。
    """
    if not url:
        return None

    try:
        parsed = urlparse(url)
    except ValueError:
        return None

    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https", "file"):
        return None
    raw_name = name

    # ---- 文件名推断 + 清洗（内联）----
    # name 可选：未传 / 空白时从 URL 路径推断
    if name is None or not str(name).strip():
        name = unquote(parsed.path).replace("\\", "/").rsplit("/", 1)[-1]

    # 只取最后一段，防止路径穿越
    raw = str(name or "").replace("\\", "/").rsplit("/", 1)[-1]

    # Windows/Linux 通用非法字符 + 控制字符
    raw = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", raw)

    # 其它特殊符号统一替换为 _；保留中文、字母、数字、_ . - 和空格
    raw = re.sub(r"[^\w.\- \u4e00-\u9fff]+", "_", raw, flags=re.UNICODE)

    # 去掉首尾空白，以及 Windows 不允许的结尾空格/点
    raw = raw.strip().rstrip(" .")

    if not raw or raw in (".", ".."):
        raw = uuid.uuid4().hex[:6]

    suffix = Path(raw).suffix
    if len(suffix) > 20:
        suffix = ""

    stem = raw[:-len(suffix)] if suffix else raw
    # 截断后结尾可能又是空格/点（"hello world" => "hello "），再去一次
    name = (stem.strip()[:6] + suffix).rstrip(" .") or uuid.uuid4().hex[:6]

    # 避免 Windows 保留名：CON、NUL、COM1、LPT1 等；放在截断之后，截断可能截出保留名（"NUL   x" => "NUL"）
    _保留名 = {
        "CON", "PRN", "AUX", "NUL",
        *[f"COM{i}" for i in range(1, 10)],
        *[f"LPT{i}" for i in range(1, 10)],
    }
    if name.split(".", 1)[0].upper() in _保留名:
        name = f"_{name}"

    # 临时目录：所有下载集中放一处，不存在则创建
    target_dir = Path(tempfile.gettempdir()) / "ntmp"
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None
    target = target_dir / name
    try:
        if target.exists():  # 避免并发/重名覆盖
            同内容 = False
            if raw_name:
                try:
                    同内容 = await asyncio.to_thread(文件MD5, target) == str(Path(raw_name).stem).upper()
                except Exception:
                    pass
            if 同内容:
                return str(target)  # MD5 一样直接复用
            target = target_dir / f"{target.stem}_{uuid.uuid4().hex[:4]}{target.suffix}"

        块大小 = 64 * 1024
        请求头 = {"User-Agent": "Mozilla/5.0 (compatible; FileDownloader/1.0)"}
        超时 = httpx.Timeout(connect=10.0, read=60.0, write=60.0, pool=10.0)
        if scheme == "file":
            path_str = url2pathname(unquote(parsed.path))
            if parsed.netloc and parsed.netloc.lower() != "localhost":
                path_str = f"//{parsed.netloc}{path_str}"

            src = Path(path_str)
            if not src.is_file():
                logger.warning(f"下载文件失败：{url} => 源不存在或不是文件")
                return None

            def _copy() -> str:
                shutil.copyfile(src, target)
                logger.debug(f"下载文件成功：{url} => {target}")
                return str(target)

            return await asyncio.to_thread(_copy)

        # http / https：流式下载
        async with httpx.AsyncClient(
            timeout=超时, follow_redirects=True, headers=请求头
        ) as client:
            async with client.stream("GET", url) as resp:
                resp.raise_for_status()
                expected = int(resp.headers.get("content-length") or 0)

                with target.open("wb") as f:
                    async for chunk in resp.aiter_bytes(块大小):
                        f.write(chunk)

                # Content-Length 是线上传输的字节数（gzip 等压缩后的），aiter_bytes 给的是解压后的，要用实际收到的字节数比
                received = resp.num_bytes_downloaded
                if expected and received != expected:
                    logger.warning(f"下载文件失败：下载不完整，{url} => {received}/{expected} 字节")
                    raise IOError(f"下载不完整：{received}/{expected} 字节")

        logger.debug(f"下载文件成功：{url} => {target}")
        return str(target)

    except Exception:
        # 失败时清掉半成品
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        return None


def 编译正则(正则列表:list[str]) -> list[re.Pattern]:
    compiled: list[re.Pattern] = []
    for p in 正则列表:
        if isinstance(p, re.Pattern):
            compiled.append(p)
            continue
        if not isinstance(p, str) or not p:
            continue
        try:
            compiled.append(re.compile(p))
        except re.error as e:
            logger.warning(f"非法正则已跳过: {p!r} -> {e}")
    return compiled

def 省略(s, length:int=50):
    s = str(s)
    return s[:length] + '...' if len(s) > length else s

def 文件MD5(file_path, chunk_size=8192, upper=True):
    md5 = hashlib.md5()
    with open(file_path, "rb") as f:
        while chunk := f.read(chunk_size):
            md5.update(chunk)
    digest = md5.hexdigest()
    return digest.upper() if upper else digest