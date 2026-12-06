<div align="center">

<img src="src/webui_static/archive_icon.svg" width="84" height="84" alt="Sakamichi Message Push Logo" />

# Sakamichi Message Push (坂道消息抓取、归档与推送系统)

> **专为乃木坂46 / 櫻坂46 / 日向坂46 / yodel 打造的私密消息、官方博客与社交媒体全自动智能抓取、永久本地归档、AI 双语翻译与高可靠多渠道通知系统。**

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Frontend: Vue 3](https://img.shields.io/badge/Frontend-Vue%203%20%2B%20Vite-42b883.svg?style=flat-square&logo=vue.js&logoColor=white)](frontend/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg?style=flat-square)](LICENSE)
[![Platform: Cross-Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux%20%7C%20macOS%20%7C%20Docker-lightgrey.svg?style=flat-square)]()
[![AI: Gemini & Zhipu](https://img.shields.io/badge/AI-Gemini%20%2F%20Zhipu%20GLM-orange.svg?style=flat-square&logo=google)]()
[![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-000000.svg?style=flat-square)](https://github.com/astral-sh/ruff)
[![Tests: Pytest](https://img.shields.io/badge/tests-pytest%20passing-success.svg?style=flat-square)](tests/)

[🚀 快速开始](#-快速开始--quick-start) • [✨ 核心功能](#-核心功能--features) • [📖 使用指南](#-具体怎么用--使用指南) • [🖥️ Web 管理端](#️-web-管理端一览) • [🛠️ 运维与工具](#️-常用运维工具) • [❓ 常见问题](#-常见问题--faq)

</div>

---

## ✨ 核心功能 / Features

本项目核心聚焦于**偶像消息的全自动采集、高保真永久归档与企业级可靠投递**：

- 💬 **全渠道 Message 智能抓取**：完整支持**乃木坂46、櫻坂46、日向坂46**及 **yodel** 平台（跨团体成员按账号与 ID 独立去重），实时抓取文本、语音原声、高清原图、视频以及**粉丝信件（Fan Letters）原图**；
- 💾 **本地永久归档与全文检索**：全量多媒体本地持久化落盘；内置 **SQLite WAL + FTS5 全文索引**，支持消息正序/倒序切换、日期跳转与毫秒级中日双语搜索，配合 **Gemini Vision** 智能识别图片场景分类（自拍/合影/舞台/美食等）；
- 📝 **官方博客解析、长图卡片与断点续传**：独立定时轮询三大团体官方博客，精准保留段落排版与原位配图；支持 **Playwright 长图卡片渲染**（后台可自定义公开站点 URL 与长图底栏水印）、Web 端可视化历史博文回填，以及多段推送的**逐段持久回执与断点续传**；
- 🌐 **全平台社交动态监控**：支持 𝕏 (Twitter)、Instagram (Feed/Story/Reels)、TikTok 视频，以及 **TikTok Live 直播开播秒级探测与 ffmpeg 无损录制**，投递结果与本地归档强绑定；
- 🖼️ **纯享美图画廊 (Gallery)**：聚合 Message 私密照片与博客配图（自动过滤旧版装饰表情与分割线小图），基于索引扫描实现毫秒级加载与预生成 WebP 缩略图，支持**瀑布流 / 网格视图切换**、来源/成员/年份筛选、原图全屏灯箱翻页与原上下文跳转；
- 🎨 **全站统一前端与可扩展主题引擎**：基于 **Vue 3 + Vite** 重构的全站统一界面，默认启用**「坂道时光归档」**官方主题（归档端、管理后台、登录页与 404 页统一毛玻璃胶囊视觉，原生适配浅色/深色主题与桌面/移动端），内置「日系纸媒杂志」等主题，并支持在线上传、预览、微调及管理第三方 CSS / 独立 SPA 主题包；
- 🤖 **AI 双引擎智能翻译与全链路加速**：Google Gemini 与智谱清言（GLM 系列）双引擎模型池自动冷却与无感容灾切流；Gemini 全链路统一采用**自适应低思考预算、原生 JSON 输出、长连接复用与 429 快速切流**（覆盖消息/博客翻译、语音转写、图片标签与 QQ AI 群聊），并支持为普通归档用户按需授予**博客 AI 翻译独立权限与每日配额**；
- 📢 **高可靠多通道通知分发**：按需广播至 **Telegram 频道**、**QQ 官方机器人** 或 **QQ 群（OneBot11/NapCat）**，支持多群路由分发与成员白名单过滤：
  - **防重投闭环**：默认开启成员消息**发送意图持久化落盘**，遇到网络超时或回执不确定态时自动暂挂隔离，绝不盲目重发刷屏，并提供 Web 管理端「确认已送达 / 显式重发」核实恢复工作流；
  - **抗脆弱运维**：支持 NapCat 入站持久队列与背压限流、单文件挂载配置安全原子写入与启动损坏自愈、夜间休眠唤醒自动回收空闲连接池。

---

## 🚀 快速开始 / Quick Start

### 方式 A：Docker Compose 部署 (强烈推荐)

适用于群晖 Synology NAS、威联通 QNAP、Unraid、1Panel、Portainer、各类云服务器及本地 Docker 环境。

1. **创建 `docker-compose.yml`**：
   在任意工作目录下创建 `docker-compose.yml` 文件：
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
         - TZ=Asia/Tokyo
       volumes:
         - ./config:/app/config
         - ./data:/app/data
         - ./logs:/app/logs
         - ./.env:/app/.env
   ```

2. **一键拉起容器**：
   ```bash
   docker compose up -d
   ```

3. **查看初始管理员账号与密码**：
   ```bash
   docker logs sakamichi-push
   ```
   控制台将高亮输出自动生成的初始管理员密码。在浏览器打开 **`http://<服务器IP>:46046/`** 即可进入系统。

> 💡 **后续升级**：个人试用可继续使用 `latest`。生产环境建议在 `.env` 中把
> `APP_IMAGE_TAG` 固定为 CI 发布的 `sha-xxxxxxx`，避免同一配置在不同时间拉到不同镜像。
> 修改版本后执行 `docker compose pull && docker compose up -d` 即可升级。

---

### 方式 B：原生 Python 环境运行

需要 **Python 3.10+** 及系统已安装 `ffmpeg`（音视频提取）。

1. **克隆代码与安装依赖**：
   ```bash
   git clone https://github.com/TomisatoNao/nogizaka-message-push.git
   cd nogizaka-message-push

   pip install -r requirements.txt
   ```

2. **启动程序**：
   ```bash
   python main.py
   ```
   初次启动时，终端会打印出初始 `admin` 密码及访问链接，浏览器访问 **`http://127.0.0.1:46046/`** 即可登录。

---

## 📖 具体怎么用 / 使用指南

> [!TIP]
> **全流程可视化操作**：系统内置了现代化 Web 管理面板（全面适配浅色/深色主题与桌面/移动端），所有的账号凭证录入、成员勾选、翻译配置、后台回填任务和通知渠道设置，**均可在网页端直接点选完成并实时热重载**，完全无需手动编辑复杂配置文件！

### 第一步：登录管理后台
在浏览器访问 `http://<IP>:46046/`，使用初始密码登录（建议首次登录后在后台「**用户**」页签修改密码）。

### 第二步：录入 Message 凭证（核心抓取配置）
项目支持 **浏览器 F12 一键复制 cURL 智能解析**，1 分钟即可完成全套凭证配置：

1. 打开浏览器**无痕窗口（Incognito）**，访问对应团体 Message 网页版（如 `https://message.nogizaka46.com/welcome`）；
2. 按 **`F12`** 打开开发者工具，切换到 **「网络 (Network)」** 标签页，勾选顶部的 **「保留日志 (Preserve log)」**；
3. 完成账号授权登录，在网络请求列表中找到名为 **`signin`** 的请求；
4. **右键该请求 ➔ 复制 ➔ 以 cURL 格式复制**；
5. 回到本系统后台「**账号**」页签，点击对应团体的「填写凭证」，展开「📋 智能一键解析」粘贴并点击「解析并填充」；
6. 保存后系统将自动完成握手鉴权，随后点击「添加监控成员」拉取账号目录（自动过滤无效空名占位项），勾选你需要监控归档的偶像成员即可！

### 第三步：配置 AI 翻译（可选）
进入后台「**设置**」页签，填入你的 **Google Gemini API Key**（[Google AI Studio 免费申请](https://aistudio.google.com/apikey)）或**智谱开放平台 API Key**（[免费申请](https://open.bigmodel.cn/)，国内直连免代）。系统将在抓取到新消息或博客时自动完成高质量双语翻译。

### 第四步：配置通知渠道（可选）
如果希望在手机或群聊中实时接收最新消息推送，可进入后台「**通道**」页签按需开启对应渠道：
- **Telegram**：填入 Bot Token 与频道 Target Chat ID；
- **QQ 官方 Bot**：填入腾讯开放平台 AppID 与 Client Secret；
- **NapCat / OneBot**：填入 OneBot HTTP API 地址与 QQ 群号。打开「高级与扩展功能」后，可分别配置入站社媒链接解析、群内美图指令和 AI 群聊；三者共用 NapCat 入站监听（带持久化缓冲队列与背压保护），但群范围独立控制。美图支持 `/抽张美图`、`/抽美图`、`/随机美图`、`/美图`、`/pic` 和 `/photo`。

### 第五步：随时查阅归档与画廊
点击后台右上角「**返回归档**」（或直接访问归档首页），通过顶栏导航随时切换视图，并支持全局搜索与浅色/深色模式一键切换：
- **首页**：展示近期动态轮播、归档统计概览与各频道快捷入口；
- **消息**：按成员、时间、类型检索所有历史私密消息，支持正序/倒序浏览与月历日期快速跳转；
- **博客**：查阅带段落排版还原、原位配图与中日双语对照的官方博客；
- **相册**：聚合浏览成员所有 Message 照片与博客原图，支持**瀑布流 / 网格**切换、来源/成员/年份筛选、全屏高清灯箱翻页及直达原消息/博客上下文；
- **信件**：集中阅览已归档的粉丝信件（Fan Letters）原图；
- 若希望免登录分享归档给同好浏览，可在后台「**用户**」页签中开启「归档公开访问（游客免登录）」并点击保存。

---

## 🖥️ Web 管理端一览

管理后台与归档端共享统一的 **「坂道时光归档」** 设计语言，全面适配 PC、平板与手机移动端浏览，并支持浅色/深色主题与自定义皮肤切换：

| 页签 | 功能介绍 |
|---|---|
| **总览** | 实时巡查轮次、下轮倒计时、账号 Token 寿命、系统健康指标及即时手动触发巡查。 |
| **账号** | Message 账号凭证填报、cURL 智能解析、握手状态监测、跨团体成员目录拉取与监控订阅勾选。 |
| **通道** | Telegram、QQ 官方机器人、NapCat 等通知通道开关、多群路由分发、成员/博客/社媒白名单过滤及 NapCat 高级扩展配置。 |
| **设置** | 整合**监控调度**（官方博客、𝕏 / Instagram / TikTok / TikTok Live 总控、AI 翻译密钥与长图底栏水印）与**系统设置**（网络代理探测、轮询与发送超时、静音休眠时段、每日健康报表）。 |
| **诊断** | **路由投递诊断面板**、**暂挂/待核实投递恢复入口**，以及可视化发起与追踪消息回填、博客回填、信件归档等后台持久化任务（支持中断恢复）。 |
| **运维** | 实时脱敏运行日志（支持关键词/级别筛选）、手动推链与维护工具、全局配置文件在线可视化编辑及**历史配置快照一键回滚**。 |
| **用户** | 用户鉴权、密码重置、多角色权限（管理员/只读访客）、**普通用户博客翻译独立授权与每日配额**，以及游客免登录归档开关。 |
| **主题** | 切换内置官方主题（默认「坂道时光归档」/「日系纸媒杂志」）、上传或删除第三方 CSS / 独立 SPA 主题包、在线预览与主题色彩微调。 |

---

## 🛠️ 常用运维工具

日常运行完全由 Web 后台接管。仓库 `tools/` 目录下额外提供了一些用于自动化运维、一致性备份与数据回填的辅助脚本：

| 脚本命令 | 作用说明 |
|---|---|
| `python tools/backup_data.py` | **SQLite 在线一致性快照备份**：通过官方 `backup()` API 导出、执行 `PRAGMA quick_check` 自检、排除 WAL/SHM 并原子归档 |
| `python tools/manage_users.py passwd admin <新密码>` | 重设管理员密码（忘记密码时使用） |
| `python tools/backfill_archive.py <成员名> --from 2024-01-01` | 回填指定成员的历史 Message 消息与媒体 |
| `python tools/backfill_blogs.py --group nogizaka --download-images` | 批量回填指定团体的全量历史官方博客与配图 |
| `python tools/archive_letters.py [成员名]` | 批量归档粉丝信件（Fan Letters）原图入库 |
| `python tools/sync_archive_db.py` | 扫描磁盘静态归档并全量重构 SQLite 索引与全文检索库 |

### 使用固定镜像版本部署到 NAS

推送到 `main` 后，GitHub CI 会先完成 **Frontend (Vue 3)**（Vite 构建与 Vitest 单元测试）及 **Python 3.10 / 3.12** 全量测试（含 ruff 静态检查与 Playwright 浏览器回归）。只有全部通过，才会构建并发布双架构（`linux/amd64` / `linux/arm64`）`sha-<提交号前 7 位>` 不可变镜像；`latest` 只是最新版指针，不建议作为生产版本依据。

NAS 项目目录的 `.env` 应保留所有现有凭证，并增加一行：

```dotenv
APP_IMAGE_TAG=sha-1234abc
```

可以在 NAS 上手动执行 `docker compose pull && docker compose up -d`，也可以从开发机运行安全部署器：

```powershell
$env:NAS_HOST = "你的 NAS 地址"
$env:NAS_USER = "仅拥有该项目部署权限的 SSH 用户"
$env:NAS_SSH_KEY = "C:\path\to\deploy_key"
$env:NAS_DOCKER_BIN = "/usr/local/bin/docker"
python tools/deploy_release.py --tag sha-1234abc
```

部署器只支持不可变的 `sha-xxxxxxx` 或 `v1.2.3` 标签，不接受 `latest`/`main`。它会：

1. 获取带元数据与超时自愈（300s）的目录互斥锁，防止并发或中断僵死锁；
2. 校验镜像 `delivery-reader-epoch` 安全回滚下限，防止意外降级破坏暂挂状态；
3. 保存当前容器镜像作为本地回滚版本，拉取并启动目标镜像（不重建 NapCat 等依赖服务）；
4. 校验容器状态、`/api/health/status` 和运行版本，验证失败时自动回滚至部署前镜像；
5. 将分阶段结果（`DEPLOY_STAGE` / `DEPLOY_OUTCOME`）写入 NAS 项目目录的 `.deploy-state`（不包含任何凭证）。

部署脚本不接受密码参数，也不会保存 SSH 密码。`config`、`data`、`logs` 和 `.env` 均通过卷挂载持久化，容器替换不会删除归档或运行配置。

---

## ❓ 常见问题 / FAQ

<details>
<summary><b>Q1: 首次启动没看清 admin 密码怎么办？</b></summary>

在项目目录下执行 `python tools/manage_users.py passwd admin <你的新密码>`（密码需 ≥ 8 位）即可直接重置密码。
</details>

<details>
<summary><b>Q2: 复制了 cURL 粘贴后提示「未包含有效凭证」或找不到 signin 请求？</b></summary>

1. **务必勾选「保留日志 (Preserve log)」**：登录跳转会经过重定向，若未勾选保留日志，关键的 `signin` 请求会被浏览器自动清空；
2. **推荐使用无痕窗口 (Incognito)**：避免历史登录 Cookie 导致跳过登录接口；
3. **必须复制 `signin` 请求**：`profile` 等其他接口不包含完整的登录授权会话。
</details>

<details>
<summary><b>Q3: 如何将消息归档免登录公开分享给朋友或粉丝群？</b></summary>

在 Web 管理后台「**用户**」页签中，开启「归档公开访问（游客免登录）」并点击底部保存栏保存。开启后，管理配置界面依然受到密码保护，而归档与相册页面（`/v2/archive` 及兼容入口 `/archive`）允许任何人直接访问浏览。
</details>

<details>
<summary><b>Q4: 为什么抓取到了消息但没有中文翻译？</b></summary>

请在 Web 管理端「**设置**」页签中检查是否已配置有效的 Google Gemini 或 智谱 API Key。推荐录入两个 API Key，系统会在一家超频或故障时自动无缝容灾切换。
</details>

<details>
<summary><b>Q5: 某条推送因为超时被标为「暂挂 / 待核实」怎么办？</b></summary>

为避免网络超时导致群内重复刷屏，系统对不确定是否已送达的通道请求会自动暂挂保护。管理员可在 Web 管理端「**诊断**」页签打开待核实列表，核对群内实际状态后一键选择**「确认已送达」**或**「显式重发」**，操作均带完整审计记录。
</details>

---

## 📄 开源协议与免责声明 / License

本项目采用 [MIT License](LICENSE) 开源协议。

> [!IMPORTANT]
> **免责声明**：本项目仅供粉丝个人技术研究、学习交流与偶像应援使用。所涉及的偶像消息、官方博客及媒体资源版权均归各运营方（乃木坂46合同会社、Seed & Flower合同会社等）及原作者所有。请勿将本项目用于任何商业营利用途，使用本项目所产生的一切后果由使用者自行承担。
