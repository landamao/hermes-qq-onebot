<div align="center">

# Hermes-QQ-OneBot

**Hermes Agent × QQ — 让 AI 在 QQ 里活起来**

[![Hermes Plugin](https://img.shields.io/badge/Hermes-Platform%20Plugin-7c3aed?logo=data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSIyNCIgaGVpZ2h0PSIyNCIgdmlld0JveD0iMCAwIDI0IDI0IiBmaWxsPSJub25lIiBzdHJva2U9IndoaXRlIiBzdHJva2Utd2lkdGg9IjIiPjxwYXRoIGQ9Ik0xMiAyTDIuNSA3djEwTDEyIDIybDkuNS0yVjciLz48L3N2Zz4=)](https://hermes-agent.nousresearch.com/docs)
[![OneBot v11](https://img.shields.io/badge/OneBot-v11-1677ff?logo=data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSIyNCIgaGVpZ2h0PSIyNCIgdmlld0JveD0iMCAwIDI0IDI0IiBmaWxsPSJub25lIiBzdHJva2U9IndoaXRlIiBzdHJva2Utd2lkdGg9IjIiPjxjaXJjbGUgY3g9IjEyIiBjeT0iMTIiIHI9IjEwIi8+PC9zdmc+)](https://github.com/botuniverse/onebot)
[![Version](https://img.shields.io/badge/version-4.1.0--beta-orange)](./plugin.yaml)
[![License](https://img.shields.io/badge/license-MIT-blue)](./LICENSE)

*基于 OneBot v11 协议的 QQ 平台适配器，为 [Hermes Agent](https://github.com/NousResearch/hermes-agent) 接入 QQ 生态*

</div>

---

## ✨ 亮点

<table>
<tr>
<td width="50%">

### 🔌 即装即用
一行命令安装启用，反向 WebSocket 零配置连接，NapCat 主动连过来

</td>
<td width="50%">

### 🧩 纯插件设计
不动 Hermes 一行源码，安装即生效，卸载即干净，零侵入

</td>
</tr>
<tr>
<td width="50%">

### 📦 CQ 码原生支持
Agent 直接在文本里写 `[CQ:image,file=...]` 发送复杂消息，无需额外 API

</td>
<td width="50%">

### 🛡️ 按需下载媒体
只在被唤醒时下载媒体，闲聊消息不碰磁盘，超限只保留 URL 由 Agent 按需取用

</td>
</tr>
<tr>
<td width="50%">

### ✂️ 长消息合并转发
群聊超长回复自动合并转发，CQ 码智能拆分为独立消息节点

</td>
<td width="50%">

### 🔑 关键词触发
正则匹配群聊消息自动响应，不用 @ 也能唤醒 Agent

</td>
</tr>
</table>

---

## 🏗️ 架构

```
📱 QQ 客户端
      ↕
🌊 NapCat / Lagrange / go-cqhttp / LLOneBot  (OneBot v11 实现)
      ↓ 反向 WebSocket (主动连接适配器)
🔌 hermes-qq-onebot
      ↓
🤖 Hermes Agent (完整 AI 能力: 终端/浏览器/文件/搜索/...)
```

> **反向 WebSocket** — 适配器起 Server，OneBot 实现主动连过来，无需公网 IP，无需开放端口。
>
> **HTTP API** — 可选但推荐，解决图片发送超时、文件获取等问题。

---

## 🚀 安装

```bash
hermes plugins install landamao/hermes-qq-onebot --enable
```

搞定！现在配置 NapCat 连接过来就行。

<details>
<summary>🔧 手动安装</summary>

```bash
# 克隆到 Hermes 插件目录
git clone https://github.com/landamao/hermes-qq-onebot.git ~/.hermes/plugins/napcat

# 安装依赖
pip install websockets

# 重启网关
hermes gateway restart
```
</details>

---

## 📋 兼容的 OneBot 实现

| 实现 | 状态 | 说明 |
|:-----|:----:|:-----|
| [NapCat](https://github.com/NapNeko/NapCatQQ) | ✅ 首选 | 推荐使用，功能最全面 |
| [Lagrange.OneBot](https://github.com/LagrangeDev/Lagrange.Core) | ✅ 兼容 | 正常工作 |
| [go-cqhttp](https://github.com/Mrs4s/go-cqhttp) | ⚠️ 旧版 | 可用但已停止维护 |
| [LLOneBot](https://github.com/LLOneBot/LLOneBot) | ✅ 兼容 | 正常工作 |

> 只要符合 OneBot v11 标准的实现都能用～

---

## 📁 模块结构

```
napcat/
├── plugin.yaml        # 插件元数据
├── adapter.py         # 注册入口（register 函数 + _创建适配器 工厂）
├── main.py            # 适配器主体（NapCat适配器 类）
├── ws.py              # 反向 WS 服务端（WS 类）
├── napcat_http.py     # HTTP API 调用器（NapcatHttp 类）
├── llm_tools.py       # LLM 工具（napcat_send_message + napcat_call_action）
└── tools.py           # 常量、LRU缓存、媒体下载、消息段构建/解析
```

---

## 🎯 功能一览

### 💬 消息能力

| 功能 | 说明 |
|:-----|:-----|
| 私聊 / 群聊 | 双模式消息收发 |
| @ 提及检测 | 被 @ 自动响应 |
| 关键词触发 | 正则匹配，不 @ 也能唤醒 |
| 引用回复 | 解析被引用的原文并截断，保留完整媒体标签 |
| 长消息合并转发 | 群聊超阈值自动合并，CQ 码拆分为独立节点 |
| 表情回应 / 戳一戳 | 默认关闭，按需开启 |
| LLM 工具 | Agent 可主动发消息、调用 OneBot API（见下方 LLM 工具） |

### 📎 媒体支持

| 类型 | 接收 | 发送 | 消息标签 |
|:-----|:----:|:----:|:---------|
| 🖼️ 图片 | ✅ | ✅ | `[图片:file=/tmp/xxx.jpg]` 或 `[图片:url=https://...]` |
| 🎤 语音 | ✅ | ✅ | `[语音:file=/tmp/xxx.ogg]` 或 `[语音:url=https://...]` |
| 🎬 视频 | ✅ | ✅ | `[视频:url=https://...]` 或 `[视频:file=/tmp/xxx.mp4]` |
| 📄 文件 | ✅ | ✅ | `[文件:name=report.pdf,file=/tmp/xxx]` |
| 😊 表情 | ✅ | ✅ | `[表情:id=123]` |
| 📢 @ 提及 | ✅ | ✅ | `@昵称(QQ:123456)` → `[CQ:at,qq=123]` |

> Agent 看到的是带路径/URL 的结构化标签，不需要额外处理就能拿到文件。

### 📤 CQ 码发送

Agent 直接在回复文本里写 CQ 码，适配器自动解析发送：

```
看看这个 [CQ:image,file=/tmp/test.jpg]
这是你要的文件 [CQ:file,file=/tmp/document.pdf,name=文档.pdf]
```

**支持的 CQ 码：** `[CQ:at]` · `[CQ:image]` · `[CQ:record]` · `[CQ:video]` · `[CQ:file]` · `[CQ:face]` · 以及更多 OneBot v11 标准 CQ 码

---

## 🤖 LLM 工具

v3.1.0 新增两个 LLM 工具，注册到 `napcat` toolset。网关运行时 Agent 可主动调用，直接复用适配器实例的 WS 连接和发送逻辑：

| 工具 | 说明 |
|:-----|:-----|
| `napcat_send_message` | 向群聊/私聊发送消息，支持 CQ 码，复用适配器的合并转发/拆分逻辑 |
| `napcat_call_action` | 调用 OneBot API：群历史消息、私聊历史消息、撤回消息、发文件、群成员列表等 |

工具通过适配器工厂函数存入模块级变量 `_适配器实例`，直接复用已建立的连接，无需通过框架获取。`check_fn` 检查适配器是否已初始化——网关未运行时工具不出现。

---

## ⚙️ 配置

在 `~/.hermes/config.yaml` 中添加：

```yaml
platforms:
  napcat:
    enabled: true
    extra:
      # 可以使用环境变量覆盖，格式为 NAPCAT_键大写
      # ── 反向 WS 配置 ──
      ws_host: "127.0.0.1"               # 监听地址
      ws_port: 16700                       # 监听端口
      ws_token: ""                        # 令牌（可选）

      # ── 媒体下载限制 ──，此项不支持环境变量覆盖
      # 没有 file_size 时不下载，有 file_size 时超限不下载，只保留 URL，0或-1表示不限制
      # 支持 KB/MB/GB（不区分大小写），支持1.5GB小数形式，无单位视为MB
      download_limits:
        image: 10MB                     # 图片限制
        record: 10MB                    # 语音限制
        video: 10MB                     # 视频限制
        file: 10MB                      # 文件限制

      # ── 长消息处理 ──
      # 长度按显示长度计：中文等全角字符1个计为1，英文/数字等半角字符2个计为1
      # 超过此长度的消息使用合并转发
      merge_forward_threshold: 800

      # ── 用户与群白名单 ──
      # 为空或不设置则拒绝所有用户，必须显式设置，防止刚安装就全放行
      # * 代表允许所有，多个用中英文逗号分隔或使用yaml的列表格式
      allowed_qqs: ""
      allowed_groups: ""
      # 授权危险命令，最终回复，提醒时，自动艾特allowed_qqs中的第一个
      auto_at: false

      # ── 唤醒，需先通过白名单 ──
      # 正则匹配唤醒
      # 群聊中匹配这些正则时自动响应，每个正则用 - 'xxx'，注意缩进，不支持逗号分割
      mention_patterns:
        - '。。\s*$'
      # 匹配后是否删除匹配的部分
      remove_matched: true

      # 艾特自己唤醒
      at_self_wake: true

      # —— 私聊始终唤醒 ——
      private_always_wake: false

      # ── 自定义指令前缀 ──
      # 该前缀开头的消息自动识别为指令，转换成 "/" 并发送给网关
      command_prefix: "/"

      # ── 表情回应列表，为空则不启用 ──
      # 多个用中英文逗号分隔或使用yaml的列表格式
      emoji_ids: 124，148，127868
      # 私聊消息不支持表情回应

      # —— 自动将AI回复里带路径的内容当成文件发送 ——
      # 通常这不是我们想要的，模型想发文件实际上应该用CQ码等，所以如果你未显示设置true，那么就是false
      auto_send_local_files: false

      # —— 单独设置本插件的日志级别 ——
      # 未设置或空则为info，不区分大小写，可选：debug，info，warn，error，crit
      log_level: info
```

<details>
<summary>🌍 环境变量覆盖</summary>

所有配置项都可通过环境变量覆盖。变量名 = `NAPCAT_` + 配置键名大写。

优先级：环境变量 > config.yaml > 默认值

```bash
# Websocket配置
NAPCAT_WS_HOST=127.0.0.1
NAPCAT_WS_PORT=6700
NAPCAT_WS_TOKEN=your_token

# 合并转发整数
NAPCAT_MERGE_FORWARD_THRESHOLD=1000

# 正则，使用环境变量时只支持一个值，不支持列表
NAPCAT_MENTION_PATTERNS='。。\s*$'

# 白名单
NAPCAT_ALLOWED_QQS=123456,789012
NAPCAT_ALLOWED_GROUPS=223456

# 允许所有用户
NAPCAT_ALLOWED_QQS='*'
```
</details>

---

## 🔗 NapCat 端配置

在 NapCat 配置文件中设置反向 WS 连接：

```json
{
  "ws_reverse": {
    "enable": true,
    "url": "ws://127.0.0.1:6700",
    "reconnect_interval": 3000,
    "token": ""
  }
}
```

> 如果配置了 `access_token`，NapCat 端也需要设置相同的 token。
>
> 同一时间只接受一个客户端：旧连接未断开时，一律关闭新连接（关闭码 1008，原因「已有客户端连接」），不会因新连接到来而探活或替换旧连接。需要切换客户端时，请先手动断开旧连接，再连接新客户端。

---

## 📟 启动信息

Hermes 默认日志级别为 WARNING，`logger.info()` 用户看不到，容易误以为插件没加载。因此不频繁的重要 info 日志（连接/断开/启动/异常）同时 `print()` 到终端；频繁的（收发消息）不加 print。

启动时会输出配置摘要，便于排查：

```
[NapCat插件] 反向WS模式启动，等待 NapCat 连接 端口 6700
[NapCat插件] HTTP接口已启用: http://127.0.0.1:5700
[NapCat插件] 配置: 监听地址=127.0.0.1 端口=6700 令牌=已设置
[NapCat插件] 配置: HTTP接口=已启用 表情回应=未启用
[NapCat插件] 配置: 机器人QQ号=未设置(自动学习) 合并转发阈值=800 引用文本最大字数=50
[NapCat插件] 配置: 允许所有用户=否 白名单用户(2): 123456, 789012
[NapCat插件] 配置: 下载限制={'image': '10MB', 'record': '10MB', 'video': '10MB', 'file': '10MB'}
[NapCat插件] 配置: 关键词触发模式数=2
```

---

## 🗑️ 卸载

```bash
rm -rf ~/.hermes/plugins/napcat
hermes gateway restart
```

---

## 🧩 作为 Hermes 插件

本项目是一个 Hermes Agent 平台适配器插件，注册到 Hermes 插件系统后自动生效：

- **插件名：** `napcat`
- **类型：** `platform`
- **注册平台：** `napcat` (NapCat QQ)
- **依赖：** `websockets`

插件入口自动注册平台适配器到 Hermes 网关，无需手动干预。

---

<details>
<summary><b>📖 与 v2.x 旧版的差异（点击展开）</b></summary>

v3.0.0 是对 v2.1.x 的重构升级，功能逻辑一致，以下为详细差异：

### 代码结构

| 项目 | v2.1.x (旧) | v3.0.0 (新) |
|------|-------------|-------------|
| 文件组织 | 单体文件 `napcat_adapter.py` (1530行) | 模块化拆分为 5 个文件 |
| WS 服务端 | 内嵌在主文件 | 独立 `ws.py`（WS 类） |
| HTTP 调用器 | 内嵌在适配器中 | 独立 `napcat_http.py`（NapcatHttp 类） |
| 工具函数 | 内嵌在主文件 | 独立 `tools.py`，有 `__all__` 导出列表 |
| API 边界 | 无，所有代码互相依赖 | 清晰的模块边界 |

### 配置类型校验

- **旧**：`extra_config.get()` + `os.getenv()` 简单回退，无类型检查，错误输入静默通过
- **新**：`获取配置()` 辅助函数，每个字段做 `isinstance` 类型校验，不合法时抛 `ValueError` 并给出详细错误信息

### 环境变量读取

- **旧**：直接从 `os.getenv()` 取值，只处理字符串，环境变量和配置文件两套独立逻辑
- **新**：统一走 `获取配置()` 函数，支持 JSON 解析 + 布尔关键词识别 + 字符串回退

### 安全性

| 项目 | v2.1.x | v3.0.0 |
|------|--------|--------|
| 默认监听地址 | `0.0.0.0`（所有接口） | `127.0.0.1`（仅本地） |
| 白名单为空 | 隐式允许所有用户 | 拒绝所有用户，启动时打印警告 |
| 允许所有用户 | 无显式机制 | 需设置 `"all"` 或 `"*"` 才放行 |

### 其他变更

- **私聊会话ID**：`napcat_{用户ID}` → `napcat_private_{用户ID}`
- **全局状态**：移除 `_全局接口调用器` 全局变量，WS 实例由适配器持有
- **WS API 超时**：60s → 120s（适配大文件获取等慢操作）
- **WS 事件过滤**：`post_type == "meta"` → `"meta_event"`（OneBot v11 标准字段名）
- **白名单解析**：新增 `int`/`float` 支持（YAML 裸数字自动转字符串）
- **HTTP API 令牌**：新增 `http_api_token`，默认回退到 `access_token`
- **启动信息**：不频繁的重要 info 日志同时 `print()` 到终端（Hermes 默认 WARNING 级，info 不可见）
- **消息段解析**：`构建完整文本()` 拆分为 `_格式化媒体标签()`、`_格式化文件标签()`、`_追加详细艾特文本()`
- **show_qq_id**：移除该选项，显示名称固定为 `昵称(QQ号)` 格式
- **配置项别名**：`reverse_token` 作为 `access_token` 别名；`NAPCAT_ALLOWED_USERS` 作为白名单备用环境变量

</details>

---

## 📋 更新日志

4.x 的更新记录与升级说明见 [CHANGELOG.md](./CHANGELOG.md)。

### v3.1.0

- 新增 LLM 工具 `napcat_send_message`：Agent 可主动向群聊/私聊发送消息，复用适配器的 CQ 码处理、合并转发、长消息拆分逻辑
- 新增 LLM 工具 `napcat_call_action`：调用 OneBot API（群历史消息、私聊历史消息、撤回消息、发文件、群成员列表等）
- 工具直接复用适配器实例的 WS 连接和 HTTP 调用器，通过工厂函数存入模块级变量 `_适配器实例`，无需通过框架获取
- `check_fn` 检查适配器是否已初始化——网关未运行时工具不出现

### v3.0.0

- 重构适配器架构，模块化拆分为 adapter/main/ws/napcat_http/tools 五个文件
- 反向 WS 监听地址默认 127.0.0.1（仅本地），白名单为空时拒绝所有用户
- 配置类型校验、环境变量 JSON 解析、合并转发阈值、引用文本截断等改进

MIT License © [懒大猫](https://github.com/landamao)
