import os, random

from .utils import logger, 编译正则, LEVEL_MAP, FileType

class Config:

    def __init__(self, config: dict | None = None):
        cfg = config or {}

        def 环境变量(键:str, 默认值=None):
            环键 = f"napcat_{键}".upper()
            环值 = os.environ.get(环键)
            if 环值 is None:
                v3 = cfg.get(键)
                return 默认值 if v3 is None else v3
            return 环值

        # ws连接
        self.ws_host = str(环境变量("ws_host", "127.0.0.1")).strip()
        self.ws_port = int(环境变量("ws_port", 16700))
        if not (1 <= self.ws_port <= 65535):
            raise ValueError(f"反向ws端口设置错误，端口={self.ws_port}不合法，端口值应该在1~65535之间的一个整数")
        self.ws_token = str(环境变量("ws_token", "")).strip()

        # 下载限制
        vc = dict(cfg.get("download_limits") or {})
        d = {}
        def 解析大小(v:str | None) -> float:
            if v is None:
                return 10 * 1024 * 1024
            v = str(v).strip().upper()
            yv = v
            try:
                if v.endswith(("KB", "MB", "GB")):
                    v = v[:-1]
                if v.endswith("B"):
                    r = float(v[:-1])
                elif v.endswith("K"):
                    r = float(v[:-1]) * 1024
                elif v.endswith("M"):
                    r = float(v[:-1]) * 1024 * 1024
                elif v.endswith("G"):
                    r = float(v[:-1]) * 1024 * 1024 * 1024
                else:
                    r = float(v) * 1024 * 1024
            except (ValueError, TypeError):
                logger.error(f"配置值={yv}解析失败，使用默认值10MB")
                return 10 * 1024 * 1024
            if r <= 0:
                return float("inf")
            return r

        d["图片"] = 解析大小(vc.get("image"))
        d["语音"] = 解析大小(vc.get("record"))
        d["视频"] = 解析大小(vc.get("video"))
        d["文件"] = 解析大小(vc.get("file"))
        self.下载限制:dict[FileType, float] = d

        # 正则列表
        vz = 环境变量("mention_patterns", "")
        if isinstance(vz, str):
            vzs = vz.strip()
            if vzs:
                vz2 = [vz.strip()]
            else:
                vz2 = []
        elif isinstance(vz, list):
            vz2 = [ i.strip() for i in vz if isinstance(i, str) and i.strip()]
        else:
            raise ValueError(f"正则列表类型错误：{type(vz).__name__}")
        self.正则列表 = vz2

        def 解析布尔(v):
            if isinstance(v, bool):
                return v
            elif isinstance(v, str):
                return v.strip().lower() in ("yes", "true", "y", "1", "on")
            elif isinstance(v, int):
                return bool(v)
            else:
                return False

        self.匹配后删除 = 解析布尔(环境变量("remove_matched", True))
        self.正则编译列表 = 编译正则(self.正则列表)
        self.艾特触发 = 解析布尔(环境变量("at_self_wake", True))
        self.私聊总是触发 = 解析布尔(环境变量("private_always_wake", False))
        self.自动艾特 = 解析布尔(环境变量("auto_at", False))

        def 解析列表(v:str|list|None) -> list[str]:
            if not v:
                return []
            def 解析字符串(v2:str) -> list[str]:
                v2 = ''.join(v2.split()).replace("，", ",")
                return [ i2 for i2 in v2.split(",") if i2 ]
            if isinstance(v, str):
                return 解析字符串(v)
            elif isinstance(v, list):
                l6 = []
                for i in v:
                    l6.extend(解析字符串(str(i)))
                return l6
            else:
                raise ValueError(f"不支持的类型：{type(v).__name__}")

        # 授权
        允许的用户 = 解析列表(环境变量("allowed_qqs"))
        l = []
        for idx, i in enumerate(允许的用户, start=1):
            i = str(i).strip()
            if i == "*":
                l = ["*"]
                break
            if i.isdigit():
                l.append(i)
            else:
                logger.warning(f"第{idx}填写有误，qq号应为数字：{i}")
        self.允许的用户 = l
        v4 = os.environ.get("NAPCAT_ALLOW_ALL_QQS", "1").lower() in ("yes", "true", "y", "1", "on")
        self.允许所有用户 = "*" in self.允许的用户 and v4  # 如果用户显式把 NAPCAT_ALLOW_ALL_QQS 关了，那就保留
        允许的群 = 解析列表(环境变量("allowed_groups"))
        l = []
        for idx, i in enumerate(允许的群, start=1):
            i = str(i).strip()
            if i == "*":
                l = ["*"]
                break
            if i.isdigit():
                l.append(i)
            else:
                logger.warning(f"第{idx}项填写有误，群号应为数字：{i}")
        self.允许的群 = l
        self.允许所有群 = "*" in self.允许的群

        #贴表情
        self.贴表情列表 = 解析列表(环境变量("emoji_ids"))

        # 其他
        self.合并转发阈值 = int(float(环境变量("merge_forward_threshold", 800))) # 兼容 800.0
        self.指令前缀 = str(环境变量("command_prefix", "/")).strip() or "/"

        self.日志级别 = str(环境变量("log_level") or "info").strip().lower()
        logger.setLevel(LEVEL_MAP.get(self.日志级别, LEVEL_MAP['info']))

        self.自动发送本地文件 = 解析布尔(环境变量("auto_send_local_files", False))

    def 通过该用户(self, uid:str, gid:str|None) -> bool:
        if gid and (not (self.允许所有群 or gid in self.允许的群)):
            return False
        return bool(self.允许所有用户 or uid in self.允许的用户)

    def 随机表情(self):
        if not self.贴表情列表:
            return 66
        return random.choice(self.贴表情列表)