# 获取 Message 登录凭证图文手顺

本指南介绍如何从浏览器抓取官方 Message 网页版的 **`signin`** 登录请求，并在 Web 管理后台一键完成账号创建、凭证写入与自动握手。

> [!WARNING]
> **隐私与安全提醒**：抓包得到的 `cURL` 文本包含你的第三方登录授权载荷或会话 Cookie，系统解析后只会以加密/环境变量形式写入服务端本地 `.env` 文件，**切勿将抓包内容发送给他人、截图外泄或提交到 Git 仓库**。

---

## 一、官方网页版登录入口

请根据你要监控的账号所属平台，选择对应的网页版入口（下文以乃木坂46为例，其余团体与 Yodel 操作完全一致）：

| 平台 / 团体 | 账号 `group` 值 | 官方网页版登录地址 |
|---|---|---|
| **乃木坂46 Message** | `nogizaka46` | <https://message.nogizaka46.com/welcome> |
| **櫻坂46 Message** | `sakurazaka46` | <https://message.sakurazaka46.com/welcome> |
| **日向坂46 Message** | `hinatazaka46` | <https://message.hinatazaka46.com/welcome> |
| **Yodel Message** | `yodel` | <https://service.yodel-app.com/welcome> |

---

## 二、4 步完成凭证获取与导入

### 第一步：打开无痕窗口并准备好 F12 抓包面板

1. 在 Chrome / Edge 中打开**无痕窗口（Incognito / InPrivate）**（快捷键 `Ctrl+Shift+N`，macOS 为 `Cmd+Shift+N`），访问对应平台的 `/welcome` 页面；
2. 先不要点击登录，按 **`F12`** 打开浏览器开发者工具，依次确认右侧三项设置（见下图红框）：
   - 切换到 **「网络 (Network)」** 标签页；
   - 勾选 **「保留日志 (Preserve log)」**（极其关键，防止登录重定向清空关键请求）；
   - 将筛选类型切到 **「Fetch/XHR」**（方便快速定位接口）。

![第一步：无痕模式打开登录页并勾选保留日志与 Fetch/XHR](images/login-credentials/step1-devtools-prepare.png)

---

### 第二步：完成授权登录并定位 `signin` 请求

1. 在左侧页面勾选《服务条款》和《隐私政策》，点击 **「启动」**，选择你的登录方式（Google / Apple / LINE 等）并完成第三方授权；
2. 登录成功跳回确认页面时，在右侧网络请求列表中找到名为 **`signin`** 的请求：
   - 确认「标头」中的请求方法为 **`POST`**、状态代码为 **`200 OK`**；
   - 请求网址应为 `https://api.message.<团体>.com/v2/signin`（Yodel 为 `https://api.service.yodel-app.com/v2/signin`）。

> [!IMPORTANT]
> 请务必选中 **`signin`**，不要误选下方的 `profile` 或 `groups` 请求——只有 `signin` 的登录响应才会下发用于长期自动续期的完整 `session` 会话 Cookie。

![第二步：授权后在 Fetch/XHR 列表中定位 POST 200 的 signin 请求](images/login-credentials/step2-find-signin.png)

---

### 第三步：右键复制 `signin` 请求为 cURL

1. 在 **`signin`** 请求上**鼠标右键 ➔ 复制 ➔ 选择以下任意一种 cURL 格式**：
   - **Windows 推荐**：`以 cURL (cmd) 格式复制`
   - **macOS / Linux / 通用**：`以 cURL (bash) 格式复制`
2. 服务端已内置 Windows `cmd` 转义字符（`^"`、`^{` 等）与 `bash` 单引号双格式兼容解析，两种复制方式都可以直接粘贴使用。

![第三步：右键 signin 复制为 cURL (cmd) 或 cURL (bash)](images/login-credentials/step3-copy-curl.png)

---

### 第四步：在管理后台一步新增账号并自动握手

1. 登录 Web 管理后台，进入 **「监控 ➔ 账号与成员」**，点击右上角 **「+ 新增账号」**；
2. 在弹窗中按顺序操作（见下图标注）：
   - **① 填写账号信息**：输入账号 ID（仅限小写字母开头，由小写字母、数字和下划线组成，如 `hinata_main`），选择对应的**所属团体**与 **`web (JWT + Cookie)`** 模式；
   - **② 智能解析凭证**：在默认展开的「抓包智能解析」文本框中粘贴刚才复制的 `cURL`，点击 **「一键解析填入」**，系统会自动向登录接口换取并填充 `Access Token (JWT)` 与可长期自动续期的 `session Cookie`；
   - **③ 保存并自动握手**：点击右下角 **「创建并自动握手」**。系统会将账号配置与凭证一次性原子写入服务端 `config.json` 和 `.env`、立即热重载并完成握手验证，**无需再点击底部保存栏**。

![第四步：在管理后台新增账号弹窗中粘贴 cURL 一键解析并自动握手](images/login-credentials/step4-admin-import.png)

3. 握手成功后，即可点击下方 **「添加监控成员」** 拉取该账号下的订阅花名册并勾选需要抓取归档的偶像成员。

---

## 三、后续凭证续期与移动端模式

### 1. 已有账号如何续期 / 更换凭证

正常情况下，只要一并填入了 `signin` 响应下发的 `session Cookie`，系统会在 Token 临近过期时自动刷新续期，无需人工干预。当账号因长期未登录或官方风控被踢出、卡片状态显示「**已失效**」时：

1. 按照上文 **第一步 ➔ 第三步** 重新抓取一次 `signin` cURL；
2. 在管理后台对应账号卡片上点击 **「凭证 / 续期」**，展开智能解析框粘贴并点击「一键解析填入」，然后点 **「保存并自动握手」** 即可就地更新并热重载。

### 2. 移动端模式（`mobile` / Refresh Token）说明

如果你是通过抓包移动端 App 获得的 **`Refresh Token`**（UUID 格式），在「新增账号」弹窗中将「鉴权模式」切换为 **`mobile (Refresh Token)`**，直接填入或粘贴包含 `refresh_token` 的文本解析即可。绝大多数用户推荐直接使用上述 **`web` 网页版 `signin` cURL** 方式，无需配置手机代理抓包。

---

## 四、常见问题排查（FAQ）

<details>
<summary><b>1. 点击「一键解析填入」后提示未识别出有效凭证，或找不到 signin 请求？</b></summary>

- **没有勾选「保留日志 (Preserve log)」**：登录过程涉及第三方 OAuth 跳转，未勾选保留日志时浏览器会自动清空跳转前的网络记录；
- **没有使用无痕窗口**：普通窗口如果保留了旧版登录 Cookie，刷新页面会直接跳过 `signin` 接口，只发送 `profile` 请求；
- **粘贴内容不完整**：请确保复制的是完整的 `cURL`（包含 `signin` URL 以及 `--data-raw` / `-d` 请求体），而不是只复制了网址。
</details>

<details>
<summary><b>2. 我复制了 `profile` 请求也能解析出 Token，为什么不建议用？</b></summary>

`profile` 请求虽然带有当前短期有效的 JWT `Authorization` 头，但通常只持续约 1 小时，且缺少登录接口下发的完整长效 `session` Cookie，导致到期后无法自动续期。使用 `signin` cURL 则可由后台自动完成换取并长期续期。
</details>

<details>
<summary><b>3. 账号 ID 有什么命名限制？</b></summary>

账号 ID 会自动映射为 `.env` 中的环境变量前缀（例如 `hinata_main` ➔ `HINATA_MAIN_TOKEN`、`HINATA_MAIN_COOKIE`），因此仅支持**以小写字母开头，由小写字母、数字和下划线 `_` 组成**（最多 32 位，如 `nogi_main`、`saku_sub1`）。
</details>
