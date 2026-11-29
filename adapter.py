适配器实例 = None

def 检查依赖() -> bool:
    msg = (
        "\033[91mNapCat适配器无法启用，必要依赖导入失败：{}\n"
        "可在Hermes所在虚拟环境运行 pip install 'websockets>=13' httpx pyyaml "
        "以补全依赖\033[0m"
    )
    try:
        import websockets  # noqa
        from websockets.asyncio.server import ServerConnection  # noqa
        import httpx  # noqa
    except ImportError as e:
        print(msg.format(e))
        return False

    # YAML 后端：PyYAML 或 ruamel.yaml 任选其一
    try:
        import yaml  # noqa
        return True
    except ImportError:
        try:
            import ruamel.yaml  # noqa
            return True
        except ImportError:
            print(msg.format("yaml / ruamel.yaml 均未安装"))
            return False

def 已连接(_) -> bool:
    return True

def 创建适配器(cfg):
    """适配器工厂 — 创建实例时存一份引用供 LLM 工具复用。"""
    from .main import NapCat适配器  # 延迟导入，否则 检查依赖 函数形同虚设
    global 适配器实例
    适配器实例 = NapCat适配器(cfg)
    return 适配器实例

def register(ctx):
    """插件入口 — 由 Hermes 插件系统调用。

    同时注册：
    1. 平台适配器（QQ 收发消息的网关适配器）
    2. LLM 工具（让 Agent 主动发消息、调用 OneBot API）
    """
    from .llm_tools import 工具列表, 检查可用

    # ── 注册平台适配器 ──
    ctx.register_platform(
        name="napcat",
        label="NapCat (QQ)",
        adapter_factory=创建适配器,
        check_fn=检查依赖,
        is_connected=已连接,
        install_hint="pip install 'websockets>=13' httpx pyyaml   # 或 ruamel.yaml",
        # 用户授权环境变量
        allowed_users_env="NAPCAT_ALLOWED_QQS",
        allow_all_env="NAPCAT_ALLOW_ALL_QQS",
        # 显示
        emoji="🐾",
        # LLM 可见真实 QQ 号（@人、查群成员等需要真实 ID）
        pii_safe=False,
        allow_update_command=True,
        # LLM 提示
        platform_hint="""
你正在通过 NapCat (QQ) 对话。支持文字、图片、语音、文件收发。回复保持简洁自然。
发送图片/文件/语音/视频时必须用CQ码，
CQ 码格式示例：
```CQ
[CQ:image,file=https://example.com/img.jpg]
是这个图吧[CQ:face,id=66] [CQ:at,qq=123456]
```
⚠️ 语音、视频、文件必须单独发，混在一起会被吞，图片，表情等才可以和文本混在一起发
多条 CQ 码可拼接在消息文本中一起发送，直接写在消息文本中即可。
        """,
    )

    # ── 注册 LLM 工具 ──
    for 工具名, schema, handler, emoji in 工具列表:
        ctx.register_tool(
            name=工具名,
            toolset="napcat",
            schema=schema,
            handler=handler,
            check_fn=检查可用,
            is_async=True,
            emoji=emoji,
        )