# 更新日志

记录 hermes-qq-onebot 每个版本的变化，格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)。

---

<div align="center">

## 4.0.0-beta — 2026-11-30

![version](https://img.shields.io/badge/version-4.0.0--beta-orange) ![status](https://img.shields.io/badge/status-Beta-yellow)

</div>

> 🚧 **Beta 预览版**：核心已重构完成，但**部分功能尚未实现**（见下方「🚧 尚未实现」）。追求稳定的请继续使用 3.x，欢迎尝鲜并反馈问题。

**相对 3.x（上一版 3.1.0）的整体变化**：核心重构，全程人工编写；模块边界更清晰，消息模型换成面向对象的组件列表，配置系统独立成文件。最大亮点是 🌟 **贴表情快速授权**——媲美 Telegram 的体验。

### 🌟 亮点：贴表情快速授权

Agent 在群里请求授权时，你不用打字、不用复制指令，**给那条消息贴个表情就行**。

| 贴这个表情（ID） | 含义 | 等价指令 |
|:---:|:---|:---|
| 478 | 批准一次 | `/approve` |
| 479 | 拒绝 / 取消 | `/deny` 或 `/cancel` |
| 324 | 批准本会话 | `/approve session` |
| 320 | 始终批准 | `/approve always` |

- 📨 适配器检测到发出的消息带授权指令（`/approve`、`/approve always`、`/always`、`/approve session`），就自动在那条消息上依次贴好这几个表情（间隔随机 0.1–0.4 秒），并在消息末尾附上「点击下方表情快速授权」说明
- 👆 你贴表情后，适配器监听 `group_msg_emoji_like` 通知，把表情翻译成对应指令、**以你的身份**发给网关，授权即刻生效
- 🔒 只对被记录的授权消息生效（LRU 缓存 200 条，贴过一次即失效），避免误触与重放；没有 `/approve session` 的请求不会贴 324
- 💬 仅群聊可用（私聊通知没有实体消息可贴）
- 🧩 依赖 NapCat 的表情回应扩展（`set_msg_emoji_like`），其它 OneBot 实现未必支持

### 🏗️ 核心重构（全程人工编写）

- ✂️ `main.py` 从 1084 行瘦到约 640 行，只保留「接收 → 过滤 → 唤醒 → 分发」和「发送」两条主链路
- 🧩 原 `tools.py`（561 行大杂烩）按职责拆成两个模块：
  - `message.py`：消息组件模型，每种消息段一个 dataclass，`to_str()` 负责给 LLM 看的可读文本，`get()` 负责按需下载 / 拉取
  - `utils.py`：日志、LRU 缓存、文件下载、正则编译
- 🧾 新增 `config.py`：独立 `Config` 类 + YAML 后端兼容层（PyYAML 与 ruamel.yaml 装哪个都能跑）
- 🗑️ 删除 `napcat_http.py`：HTTP API 调用器整个拿掉，所有调用统一走反向 WS
- 🧠 昵称 / 群名缓存合并为一个泛型 `简易LRU缓存`，放进 `WS` 层统一维护
- 📨 发给网关的消息统一为「文本 + 结构化标签」，媒体不再单独分类，标签示例：`[图片:file=/tmp/x.jpg]`、`[图片:url=https://…]`、`[QQ表情:id=66]`、`[合并转发消息:msg_id=…]`、`@昵称(QQ号)`

### ✨ 新增

- 🛡️ **群白名单** `allowed_groups`：3.x 只能限制用户，现在可以限制群；`*` 代表全部，群内仍需通过用户白名单
- 🧭 **首次启动向导**：终端下未配置白名单时，交互式引导填写 QQ 号 / 群号，确认后自动写入 Hermes 的环境变量文件
- ⚡ **私聊始终唤醒** `private_always_wake`：开启后私聊无需指令前缀，每条消息都响应（默认关闭）
- 🌐 **中文授权指令**：`/批准`、`/批准一次`、`/会话批准`、`/一直批准`、`/拒绝`、`/取消` 等精准映射到对应授权指令
- 🔗 **引用回复递归保护**：被引用的消息里再引用别的消息时，只保留 id 不再继续拉取，杜绝无限递归
- 🟢 **连接状态更真实**：反向 WS 在监听 ≠ NapCat 在线；客户端未连上时状态为 degraded，连上才算 connected（兼容没有 `_mark_degraded` 的老版本 Hermes）
- ⏳ **调用前等待连接**：客户端未连接时调用 API 最多等 40 秒，启动通知不再直接撞上「未连接」
- 🤖 **机器人 QQ 号自动获取**：连上后调用 `get_login_info`，并随心跳定期刷新，不再需要 `bot_self_id`
- 🔐 **旧连接不干扰新连接**：断线时只清理自己的状态，避免旧连接把新连接清掉；断线时所有待响应请求立即以连接错误结束
- 🎨 **彩色日志**：独立 logger `NapCat`，ERROR 及以上整行染红；`log_level` 单独控制插件日志级别；`NAPCAT_NO_PRINT` 可关闭终端 `print`
- 🧾 **插件目录独立配置**：把 `config.yaml.example` 复制为 `config.yaml` 放在插件目录即可配置；启用后 Hermes 自带配置不合并、直接失效，环境变量仍可覆盖（`download_limits` 除外）
- 📦 **下载限制更灵活**：支持 KB / MB / GB / 小数，无单位视为 MB；设为 `0` 或 `-1` 表示不限制
- 📤 **`auto_send_local_files`**：是否把 AI 回复里的本地路径当文件发送（默认关闭，发文件请用 CQ 码）
- 🔤 **自定义指令前缀** `command_prefix`（默认 `/`，3.x 写死）
- 🏷️ **LLM 提示更新**：附 CQ 码示例，并提醒语音 / 视频 / 文件必须单独发

### 🔧 改进

- 🧭 白名单默认收紧：未配置 `allowed_qqs` 时拒绝所有用户（启动时红色警告 + 向导），必须显式 `*` 才放行
- 🧹 唤醒逻辑更干净：艾特自己会从指令文本中剔除；指令里艾特了别人直接丢弃；正则匹配删除后没有内容的消息丢弃并告警；未解析出任何组件的消息丢弃并告警
- 🐢 获取昵称前随机抖动 20–100ms，避免并发把 API 打爆；群成员信息拉取失败自动回退陌生人信息
- 🧰 `简易LRU缓存` 改为泛型，支持下标读写 / `in` / `len`
- 🤖 LLM 工具：`auto_escape` 兼容布尔与 `"true"` / `"1"` 等字符串写法；返回值统一转字符串
- 💥 初始化失败抛出带反馈链接的 `RuntimeError`，并用 `raise … from e` 保留原始堆栈
- 🔧 `merge_forward_threshold` 兼容 `800.0` 这类浮点写法
- 🧩 依赖检查同时覆盖 `ServerConnection`、`httpx` 与 YAML 库；连接状态判断兼容 `websockets` 新旧版本

### ⚠️ 破坏性变更（从 3.x 升级必读）

配置键几乎全部改名，**旧的 3.x 配置不会被识别**，请对照下表迁移：

| 3.x | 4.0.0-beta | 说明 |
|:---|:---|:---|
| `reverse_host` | `ws_host` | 默认仍为 `127.0.0.1` |
| `reverse_port` | `ws_port` | **默认 6700 → 16700**，NapCat 端记得同步改 |
| `access_token` / `reverse_token` | `ws_token` | 别名合并 |
| `allowed_qq_ids` | `allowed_qqs` | 环境变量 `NAPCAT_ALLOWED_USERS` → `NAPCAT_ALLOWED_QQS` |
| — | `allowed_groups` | 新增，群白名单 |
| `emoji_react: bool` | `emoji_ids: list` | 改为直接列出要回应的表情 ID，空则不启用 |
| `http_api_url` / `http_api_token` | — | HTTP API 已移除 |
| `bot_self_id` | — | 自动获取 |
| `forward_name` | — | 合并转发暂未实现 |
| `reply_text_max_length` | — | 引用回复不再截断 |

- 🧰 LLM 工具改名：`napcat_send_message` → `send_onebot_message`，`napcat_call_action` → `call_onebot_action`（依赖旧工具名的 Agent 提示需要同步）
- 🎚️ `NAPCAT_ALLOW_ALL_USERS` → `NAPCAT_ALLOW_ALL_QQS`；插件默认把它设为 1（放行交给插件自己的白名单过滤），显式关闭后 `allowed_qqs: "*"` 不再生效
- 🔤 `mention_patterns` 正则不再忽略大小写
- 📦 依赖变化：`pip install 'websockets>=13' httpx pyyaml`（或 `ruamel.yaml`）
- 📨 发给网关的消息一律是文本类型，媒体以标签形式内嵌，不再附带 `media_urls` / `media_types`

### 🚧 尚未实现（3.x 有、本版暂缺）

- 📤 `send_image` / `send_image_file` / `send_voice` / `send_document` 等网关媒体发送接口——暂请让 Agent 用 CQ 码发图、发文件
- 📜 长消息合并转发与超长拆分发送（`merge_forward_threshold` 配置保留但暂未生效）
- 📄 ```` ```CQ ```` 代码块直接发送 CQ 码
- 💬 引用回复发送（`send()` 的 `reply_to` 暂被忽略）与输入状态（`send_typing`）
- 👉 私聊戳一戳（`WS.戳一戳` 封装已就位，尚未接入）
- 🌐 HTTP API 调用器

### 📚 更早版本

3.x 及更早的更新记录暂保留在 [README.md](./README.md) 的「更新日志」小节。

---

<div align="center">

**项目仓库** · [hermes-qq-onebot](https://github.com/landamao/hermes-qq-onebot)

**运行平台** · [Hermes Agent](https://github.com/NousResearch/hermes-agent)

</div>
