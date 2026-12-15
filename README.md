<div align="center">

<img src="src/webui_static/archive_icon.svg" width="84" height="84" alt="Sakamichi Message Push Logo" />

# Sakamichi Message Push (坂道消息抓取、归档与推送系统)

> **专为乃木坂46 / 櫻坂46 / 日向坂46 / yodel 打造的私密消息、官方博客与社交媒体全自动智能抓取、永久本地归档、多渠道 AI 场景路由与高可靠通知分发系统。**

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Backend: FastAPI + Uvicorn](https://img.shields.io/badge/Backend-FastAPI%20%2B%20Uvicorn-009688.svg?style=flat-square&logo=fastapi&logoColor=white)](src/webui_modules/asgi_app.py)
[![Frontend: Vue 3 + Vite](https://img.shields.io/badge/Frontend-Vue%203%20%2B%20Vite-42b883.svg?style=flat-square&logo=vue.js&logoColor=white)](frontend/)
[![AI: Multi-Provider Hub](https://img.shields.io/badge/AI-Multi--Provider%20Hub-orange.svg?style=flat-square)](src/translation/presets.py)
[![Platform: Cross-Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux%20%7C%20macOS%20%7C%20Docker-lightgrey.svg?style=flat-square)]()
[![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-000000.svg?style=flat-square)](https://github.com/astral-sh/ruff)
[![Tests: Pytest](https://img.shields.io/badge/tests-pytest%20passing-success.svg?style=flat-square)](tests/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg?style=flat-square)](LICENSE)

[✨ 核心功能](#-核心功能--features) • [🚀 快速开始](#-快速开始--quick-start) • [📖 使用指南](#-使用指南--getting-started) • [🔑 登录凭证手顺](docs/login-credentials-guide.md) • [🖥️ Web 管理端](#️-web-管理端一览) • [🛠️ 运维与发布](#️-常用运维工具与生产发布--operations--release) • [❓ 常见问题](#-常见问题--faq)

</div>

---

## ✨ 核心功能 / Features

本项目核心聚焦于**偶像消息的全自动采集、高保真永久归档与企业级可靠投递**：

- 💬 **全渠道 Message 智能抓取**：完整支持**乃木坂46、櫻坂46、日向坂46**及 **yodel** 平台（跨团体成员按账号与 ID 独立去重），实时抓取文本、语音原声、高清原图、视频以及**粉丝信件（Fan Letters）原图**；
- 💾 **本地永久归档、全文检索与美图画廊**：全量多媒体本地落盘；内置 **SQLite WAL + FTS5 全文索引**，支持正序/倒序切换、月历日期跳转与毫秒级中日双语搜索；**纯享美图画廊**聚合 Message 与博客原图（自动过滤旧版装饰表情与分割线小图），预生成 WebP 缩略图，支持**瀑布流 / 网格视图切换**、来源/成员/年份筛选、全屏灯箱翻页与原上下文直达；支持后台**存储瘦身**与**完整性核查**；
- 📝 **官方博客解析、长图卡片渲染与断点续传**：定时轮询三大团体官方博客，精准保留段落排版与原位配图；支持 **Playwright 长图卡片渲染**（后台可自定义公开站点 URL 与底栏水印）、Web 端可视化历史回填，以及多段推送的**逐段持久回执与断点续传**；
- 🌐 **全平台社交动态与直播监控**：支持 **𝕏 (Twitter)**、**Instagram (Feed / Story / Reels，支持匿名 SSR 与 Cookie 双模式)**、**TikTok 视频**，以及 **TikTok Live / SHOWROOM 直播秒级开播探测与 `ffmpeg` 无损录制**；内置水位线防旧帖误推、后台手动推链（与主动巡查共享同一投递管线）、媒体预览代理与定向通道路由；
- 🤖 **统一多渠道 AI 模型中心与场景路由**：
  - **12 类渠道预设与四大协议**：内置 OpenAI、Claude (Anthropic)、Google Gemini、DeepSeek、智谱 GLM、通义千问 Qwen、Kimi、xAI Grok、MiniMax、小米 MiMo、腾讯混元及自定义中转/本地服务（OneAPI / OpenRouter / Ollama / CPA），原生支持 `openai_chat`、`openai_responses`、`anthropic_messages`、`gemini` 四大协议；
  - **五大场景独立编排与两级翻译控制**：在「`渠道仓库` / `场景路由` / `能力与参数`」三页签中按**消息翻译、博客翻译、AI 群聊、图片识图打标、语音转写**分别编排候选模型优先级与思考级别，支持拖拽排序、单卡开关级联禁用、批量连通测速、429 / 零配额自动冷却切流，以及**全局 AI 自动翻译总开关 + 分域/单通道独立覆写**和普通用户**博客 AI 翻译独立权限与每日配额**；
- 📢 **高可靠多通道通知与群聊互动**：支持 **Telegram 频道**、**QQ 官方 Bot** 与 **NapCat (OneBot 11)**，支持多群路由矩阵、成员/博客/社媒/直播精细订阅筛选与单通道翻译开关：
  - **防重投闭环**：成员消息默认持久化发送意图，遇超时或回执不确定态自动暂挂隔离，可通过后台**「确认已送达 / 显式重发」**核实恢复；
  - **NapCat 扩展互动**：支持入站社媒链接解析（复用统一推链策略）、群内本地美图指令（`/` 或 `#` 前缀）与拟人 AI 群聊，入站监听内置持久队列与背压保护；
- 🛡️ **WebUI 安全防护与访客审计**：
  - **独立审计库与离线 GeoIP**：基于隔离 SQLite WAL 安全库与异步批量采集器，内置 `py-ip2region` 与 GeoLite2 融合离线归属地识别，提供访客风险分析与高危状态洞察；
  - **防伪造真实 IP 与主动防御**：从右至左解析受信任代理链（`trusted_proxies` 与 `WEBUI_PROXY_SECRET`），支持**轻量前置 WAF**（SSRF / 路径穿越 / 敏感探测 / 注入探针 / 扫描器指纹）、**国家/地区地理封锁**、分级滑动窗口限流、高危路径扫描自动封禁、CIDR 黑白名单、持久登录失败锁定及私密安全告警/日报；
- 🎨 **全站统一 V2 前端与可扩展主题引擎**：基于 **FastAPI + Uvicorn** 异步后端与 **Vue 3 + Vite** 前端重构，内置**「坂道时光归档」**（默认）与**「日系纸媒杂志」**官方主题，全面适配浅色/深色模式与桌面/移动端（涵盖全部 19 个管理子页），并支持 Komari 风格第三方 `.zip` CSS / 独立 SPA 主题包在线上传、预览与切换。

---

## 🚀 快速开始 / Quick Start

### 方式 A：Docker Compose 部署（强烈推荐）

适用于群晖 Synology NAS、威联通 QNAP、Unraid、1Panel、Portainer、各类云服务器及本地 Docker 环境。

1. **准备目录与 `.env` 文件**：
   在工作目录下创建挂载目录并初始化 `.env`（**务必先创建文件再启动容器**，避免 Docker 将 `./.env` 自动建为目录）：
   ```bash
   mkdir -p config data logs
   touch .env
   ```

2. **创建 `docker-compose.yml`**：
   ```yaml
   services:
     sakamichi-push:
       image: ghcr.io/tomisatonao/nogizaka-message-push:${APP_IMAGE_TAG:-latest}
       container_name: sakamichi-push
       restart: unless-stopped
       ports:
         - "${WEB_ADMIN_BIND:-0.0.0.0}:46046:46046"    # Web 管理端与归档浏览端口
         - "${NAPCAT_EVENT_BIND:-127.0.0.1}:46047:46047" # NapCat 反向 WS 入站端口（按需暴露）
       environment:
         - TZ=${TZ:-Asia/Shanghai}
       volumes:
         - ./config:/app/config
         - ./data:/app/data
         - ./logs:/app/logs
         - ./.env:/app/.env
   ```
   > 如需一键拉起 **NapCat (OneBot 11)** 容器联动 QQ 群推送与互动，可直接使用仓库根目录的 [`docker-compose.with-napcat.yml`](docker-compose.with-napcat.yml) 并参考 [`.env.example`](.env.example) 填写相关变量。

3. **拉起容器并获取初始管理员密码**：
   ```bash
   docker compose up -d
   docker logs sakamichi-push
   ```
   控制台会输出自动生成的初始 `admin` 密码。在浏览器打开 **`http://<服务器IP>:46046/`** 即可登录管理后台。

> [!TIP]
> **版本锁定建议**：个人试用可保留 `APP_IMAGE_TAG=latest`；生产环境建议在 `.env` 中固定为 CI 发布的 `sha-xxxxxxx` 不可变镜像，升级时执行 `docker compose pull && docker compose up -d`。

---

### 方式 B：原生 Python 环境运行

需要 **Python 3.10+** 及系统已安装 **`ffmpeg`**（用于音视频提取与 TikTok / SHOWROOM 直播录制）；如需本地生成博客/社媒长图卡片，还需安装 Playwright Chromium。

1. **克隆代码与安装依赖**：
   ```bash
   git clone https://github.com/TomisatoNao/nogizaka-message-push.git
   cd nogizaka-message-push

   pip install -r requirements.txt
   # 可选：若启用博客/社媒长图卡片渲染
   python -m playwright install chromium
   ```

2. **启动程序**：
   ```bash
   python main.py
   ```
   初次启动时，终端会打印初始 `admin` 密码及访问地址，浏览器打开 **`http://127.0.0.1:46046/`** 即可进入系统。

---

## 📖 使用指南 / Getting Started

> [!TIP]
> **全流程可视化操作**：账号凭证录入、成员订阅、AI 模型渠道与场景路由、通知通道及安全防护策略均可在 Web 管理端直接配置并实时生效，无需手改复杂 JSON 文件。

### 第一步：登录管理后台并修改初始密码
使用终端或 `docker logs sakamichi-push` 打印的初始密码登录，建议首次登录后前往「**安全 ➔ 用户权限**」修改管理员密码。

### 第二步：录入 Message 凭证与订阅成员
项目支持 **浏览器 F12 复制 `signin` cURL 一键智能解析**，并可在「+ 新增账号」弹窗内一步完成建号、写凭证与自动握手（详见图文教程：📖 [**获取登录凭证图文手顺**](docs/login-credentials-guide.md)）：

1. 打开浏览器**无痕窗口（Incognito）**，访问对应团体 Message 网页版（如 `https://message.nogizaka46.com/welcome`）；
2. 按 **`F12`** 打开开发者工具，切换到 **「网络 (Network)」** 标签页，勾选 **「保留日志 (Preserve log)」** 并筛选 **「Fetch/XHR」**；
3. 完成授权登录，在请求列表中找到 `POST` **`signin`** 请求，**右键 ➔ 复制 ➔ 以 cURL (cmd / bash) 格式复制**；
4. 进入管理后台「**监控 ➔ 账号与成员**」，点击右上角 **「+ 新增账号」**，填写账号 ID 与所属团体，在智能解析框粘贴 cURL 并点击「一键解析填入」，随后点击 **「创建并自动握手」** 即可一步原子保存并完成验证；
5. 点击「**添加监控成员**」拉取成员目录并勾选需要监控归档的偶像成员；官方博客与 𝕏 / Instagram / TikTok / SHOWROOM 调度可在「**监控 ➔ 调度与社媒**」按需开启。

### 第三步：配置 AI 模型渠道与场景路由（可选）
1. 进入「**模型 ➔ 渠道仓库**」，选择预设模板（如 Google Gemini、智谱 GLM、DeepSeek、OpenAI、Claude 等或自定义兼容中转），填入 API Key（支持同时配置多个渠道）并测试模型连通性；
2. 前往「**模型 ➔ 场景路由**」，按**消息翻译、博客翻译、AI 群聊、图片识图打标、语音转写**分别编排模型顺序；当主渠道触发 429 限流或零配额时，系统会自动冷却并切换至备用模型；
3. 按需前往「**模型 ➔ 能力与参数**」开启或调整**AI 自动翻译总开关**、消息/博客/社媒分域翻译控制与全局默认模型参数。

### 第四步：配置通知渠道与群聊互动（可选）
进入「**推送**」模块按需配置分发目标：
- **推送 ➔ 通道与测试**：配置 **Telegram**（Bot Token + Target Chat ID）、**QQ 官方 Bot**（AppID + Client Secret）或 **NapCat / OneBot 11**（HTTP API 地址与目标群号），支持多群路由、白名单过滤与一键测试推送；
- **推送 ➔ Bot 互动**：按需开启 NapCat 入站社媒链接解析、AI 拟人群聊及群内本地美图指令（支持 `/` 或 `#` 前缀：`抽张美图`、`抽美图`、`随机美图`、`美图`、`pic`、`photo`，可附带成员名定向抽取）。

### 第五步：浏览归档、画廊与全局检索
点击管理后台右上角「**返回归档**」（或直接访问 `/v2/archive`）：
- **首页**：展示近期动态轮播、归档统计概览与各频道快捷入口；
- **消息**：按成员、时间、类型检索历史私密消息，支持正序/倒序与月历日期跳转；
- **博客**：查阅保留段落排版、原位配图与中日双语对照的官方博客，支持长图卡片下载与按权限触发 AI 翻译；
- **相册**：聚合 Message 照片与博客原图，支持瀑布流/网格切换、来源/成员/年份筛选、全屏灯箱翻页及直达原消息/博客上下文；
- **信件**：集中阅览已归档的粉丝信件（Fan Letters）原图；
- 支持快捷键 **`Ctrl+K`** 全局全文搜索与右上角浅色/深色模式一键切换；如需免登录分享给同好，可在「**安全 ➔ 用户权限**」开启「归档公开访问（游客免登录）」。

---

## 🖥️ Web 管理端一览

V2 管理后台收敛为 **7 大模块 / 19 个子页签**，全面适配桌面、平板与移动端操作：

| 模块 | 子页签 | 核心功能 |
|---|---|---|
| **总览** | — | 实时巡查轮次、下轮倒计时、账号 Token 寿命、存储概览、系统健康状态及手动触发巡查。 |
| **监控** | `账号与成员` / `调度与社媒` | 一体化「+ 新增账号」弹窗与 `signin` cURL 智能解析、成员订阅与社媒/SHOWROOM 绑定；官方博客、𝕏 / Instagram / TikTok / TikTok Live / SHOWROOM 调度与手动推链预览。 |
| **推送** | `通道与测试` / `Bot 互动` / `链路诊断` | Telegram / QQ 官方 Bot / NapCat 多群路由矩阵、精细订阅筛选与单通道翻译覆写；NapCat 入站社媒解析、美图指令与 AI 群聊；路由投递诊断与暂挂消息核实恢复。 |
| **模型** | `渠道仓库` / `场景路由` / `能力与参数` | 12 类 AI 预设与自定义协议网关管理、启停开关、模型发现与批量测速；五大场景拖拽优先级路由与冷却容灾查看；AI 自动翻译总开关、分域翻译控制与全局参数配置。 |
| **归档** | `补档任务` / `存储瘦身` / `完整性与策略` | 消息回填、博客回填、信件归档持久化后台任务（支持中断恢复）；媒体/缩略图存储瘦身；归档完整性核查与博客长图水印/策略设置。 |
| **安全** | `访客总览` / `访客明细` / `封禁名单` / `用户权限` / `代理策略` | 访客风险洞察与融合离线 GeoIP 分布、请求明细审计、轻量前置 WAF 与国家/地区地理封锁及 CIDR 黑白名单、多角色用户与博客翻译配额/游客访问开关、`trusted_proxies` 与真实 IP 诊断。 |
| **系统** | `实时日志` / `外观站点` / `运维配置` | 脱敏实时运行日志筛选；切换「坂道时光归档」/「日系纸媒杂志」或上传管理第三方 `.zip` 主题包；全局配置编辑、历史快照回滚与静音/代理设置。 |

---

## 🛠️ 常用运维工具与生产发布 / Operations & Release

### `tools/` 辅助运维脚本

日常运行完全由 Web 后台接管；仓库 [`tools/`](tools/) 目录额外提供用于一致性备份、密码重置与离线批处理的 CLI 脚本：

| 脚本命令 | 作用说明 |
|---|---|
| `python tools/backup_data.py` | **SQLite 在线一致性快照备份**：通过官方 `backup()` API 导出、执行 `PRAGMA quick_check` 自检、排除 WAL/SHM 并原子归档 |
| `python tools/manage_users.py passwd admin <新密码>` | 重设管理员密码（忘记密码时使用，密码需 ≥ 8 位） |
| `python tools/backfill_archive.py <成员名> --from 2024-01-01` | 回填指定成员的历史 Message 消息与媒体 |
| `python tools/backfill_blogs.py --group nogizaka --download-images` | 批量回填指定团体的全量历史官方博客与配图 |
| `python tools/archive_letters.py [成员名]` | 批量归档粉丝信件（Fan Letters）原图入库 |
| `python tools/sync_archive_db.py` | 扫描磁盘静态归档并全量重构 SQLite 索引与全文检索库 |

### CI 门禁与 NAS 固定镜像版本发布

推送至 `main` 后，[GitHub Actions CI](.github/workflows/ci.yml) 会执行 4 项门禁校验：**`lint-typecheck`**（`ruff` + `pyright` + `compileall`）、**`test`**（Python 3.10 / 3.12 单元测试）、**`browser-tests`**（Playwright 浏览器与视觉回归）以及 **`frontend`**（`vue-tsc` + Vitest + Vite 构建）。全部通过后自动构建并推送双架构（`linux/amd64` / `linux/arm64`）`sha-<7位提交号>` 不可变镜像。

在生产环境 NAS 上，可在 `.env` 中锁定目标镜像标签：

```dotenv
APP_IMAGE_TAG=sha-1234abc
```

除手动执行 `docker compose pull && docker compose up -d` 外，还可使用 [`tools/deploy_release.py`](tools/deploy_release.py) 进行带锁原子发布与健康校验自动回滚（仅使用 SSH 密钥，不接收或保存密码）：

```powershell
$env:NAS_HOST = "<your-nas-host>"
$env:NAS_USER = "<deploy-ssh-user>"
$env:NAS_SSH_KEY = "C:\path\to\deploy_key"
$env:NAS_DOCKER_BIN = "/usr/local/bin/docker"
python tools/deploy_release.py --tag sha-1234abc
```

安全部署器会自动执行：
1. 获取带元数据与 300s 超时自愈的目录互斥锁（`.deploy-lock`）；
2. 校验镜像 `delivery-reader-epoch` 安全回滚下限，防止意外降级破坏暂挂状态；
3. 记录当前运行镜像作为回滚基线，拉取并仅重建 `sakamichi-push` 容器（不干扰同编排下的 NapCat 等服务）；
4. 校验容器健康状态与 `/api/health/status`，失败时自动回滚并写入无凭证的 `.deploy-state` 结果记录。

---

## ❓ 常见问题 / FAQ

<details>
<summary><b>Q1: 首次启动没看清 admin 密码怎么办？</b></summary>

在项目目录下执行 `python tools/manage_users.py passwd admin <你的新密码>`（密码需 ≥ 8 位）即可直接重置密码。
</details>

<details>
<summary><b>Q2: 复制了 cURL 粘贴后提示「未包含有效凭证」或找不到 signin 请求？</b></summary>

1. **务必勾选「保留日志 (Preserve log)」**：登录跳转会经过重定向，未勾选保留日志时关键的 `signin` 请求会被浏览器清空；
2. **推荐使用无痕窗口 (Incognito)**：避免历史登录 Cookie 导致跳过登录接口；
3. **必须复制 `signin` 请求**：`profile` 等其他接口不包含完整的登录授权会话；
4. 完整图文示例请查阅 [**获取登录凭证图文手顺**](docs/login-credentials-guide.md)。
</details>

<details>
<summary><b>Q3: 如何将消息归档免登录公开分享给朋友或粉丝群？</b></summary>

在 Web 管理后台「**安全 ➔ 用户权限**」中开启「归档公开访问（游客免登录）」并保存。关闭时匿名访客会被路由守卫直接引导至登录页；开启后管理后台仍受密码保护，而归档与相册页面（`/v2/archive` 及兼容入口 `/archive`）允许免登录浏览。
</details>

<details>
<summary><b>Q4: 为什么抓取到了消息但没有中文翻译？</b></summary>

请依次检查：
1. 「**模型 ➔ 渠道仓库**」中目标 AI 渠道是否已启用、API Key 是否有效且连通测试通过；
2. 「**模型 ➔ 场景路由**」中对应的`消息翻译` / `博客翻译`场景是否已配置至少一个启用的候选模型（推荐配置多个备选模型，触发 429 或零配额时系统会自动冷却并切换）；
3. 「**模型 ➔ 能力与参数**」中的 AI 自动翻译总开关及对应分域开关（以及对应推送通道的翻译选项）是否已启用。
</details>

<details>
<summary><b>Q5: 某条推送因为超时被标为「暂挂 / 待核实」怎么办？</b></summary>

为避免网络超时导致群内重复刷屏，系统对不确定是否送达的通道请求会自动暂挂保护。管理员可在「**推送 ➔ 链路诊断**」打开待核实列表，核对目标群或频道实际送达情况后一键选择**「确认已送达」**或**「显式重发」**。
</details>

<details>
<summary><b>Q6: 接入反向代理后访客 IP 全是内网地址，或误触发扫描封禁怎么办？</b></summary>

请在「**安全 ➔ 代理策略**」将反代服务器地址加入 `trusted_proxies`（可配合 `WEBUI_PROXY_SECRET` 防伪造），系统会从右至左解析真实客户端 IP；误封的 IP 可在「**安全 ➔ 封禁名单**」一键解封或加入白名单。如遇极端情况需临时停用拦截，可设置环境变量 `SECURITY_DISABLE_ENFORCEMENT=1` 紧急旁路。
</details>

---

## 📄 开源协议与免责声明 / License

本项目采用 [MIT License](LICENSE) 开源协议。

> [!IMPORTANT]
> **免责声明**：本项目仅供粉丝个人技术研究、学习交流与偶像应援使用。所涉及的偶像消息、官方博客及媒体资源版权均归各运营方（乃木坂46合同会社、Seed & Flower合同会社等）及原作者所有。请勿将本项目用于任何商业营利用途，使用本项目所产生的一切后果由使用者自行承担。
