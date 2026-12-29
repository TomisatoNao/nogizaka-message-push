# Sakamichi Archive V2 — 独立 SPA 主题开发与验收规范

本文档面向社区开发者与 AI 代理，定义基于 **Komari 模式（`type: "spa"`）** 开发可插拔 `.zip` 归档站独立前端主题的强制契约、性能红线、交互标准、移动端适配规则与版本演进原则。

---

## 一、主题包结构与安全隔离

### 1.1 目录与清单（`sakamichi-theme.json`）

将所有文件打包为 `.zip`（压缩后 ≤ 10 MB，解压后 ≤ 25 MB，文件数 ≤ 500，禁止路径穿越 `..`，仅允许白名单静态扩展名）：

```json
{
  "id": "my-archive-spa",
  "name": "主题显示名称",
  "author": "Author",
  "version": "v1.0.0",
  "description": "一句话描述主题视觉气质与核心特性",
  "type": "spa",
  "entry": "index.html",
  "base_skin": "sakamichi",
  "preview": "preview.svg",
  "settings": [
    {
      "key": "accent",
      "label": "主强调色",
      "type": "select",
      "css_var": "--accent",
      "default": "#5b3f82",
      "options": [
        { "label": "乃木紫", "value": "#5b3f82" },
        { "label": "櫻坂粉", "value": "#d45f90" },
        { "label": "日向蓝", "value": "#2e94d1" }
      ]
    }
  ]
}
```

### 1.2 运行时注入与路由边界

- **服务端自动注入**：访问归档站（`/` -> `302 /archive`、`/archive`）时，服务端会自动向入口 `index.html` 的 `<head>` 注入：
  - `<base href="/themes/<id>/">`（因此主题包内直接写相对路径 `style.css`、`app.js`、`assets/hero.svg` 即可）；
  - `window.__SAKAMICHI_THEME__ = { id, name, version, preview, baseUrl, settings }`，主题应优先读取 `settings` 覆盖 CSS 变量，并在 `preview === true` 时展示顶部预览提示条。
- **管理后台安全隔离**：`/admin*`、`/login*`、`/api/*` 永远由官方内置前端与后端提供服务，SPA 主题**不得**试图劫持管理后台，确保任何时候均可安全切回官方主题。
- **零外部 CDN 依赖（强约束）**：所有 JS、CSS、图标、SVG 插画均须打包在 `.zip` 内，确保内网 NAS / 离线环境秒开，无外链阻塞。

---

## 二、后端 API 契约红线（严禁猜测字段）

所有接口请求必须携带同源 Cookie（`fetch(url, { credentials: "same-origin" })`）。

| 接口 | 必守契约与常见坑 |
| --- | --- |
| `GET /api/auth/me` | 返回 `{ user: { username, role }, auth_enabled }`。**严禁**在首屏启动时串行 `await` 它阻塞首页渲染，必须与首页请求并行。 |
| `GET /api/archive/home` | 统计字段位于 `summary.total_messages`、`total_blogs`、`total_media`、`member_count`、`today_stats.{messages,blogs}`、`first_date`、`last_date`、`last_updated`；成员消息总数位于 `member.stats.total`（或 `/api/archive/members` 的 `total`）；最新写真位于 `recent_pics`（带 `w`、`h`、`thumb_url`）；精选画册封面候选位于 `hero_pics`（最多 4 张，当归档写真超过 12 张时与 `recent_pics[:12]` 互斥）；最新动态位于 `recent_feed`（按 `type === "msg" \| "blog"` 区分）与 `recent_blogs`。 |
| `GET /api/archive/on_this_day` | 可选 `?mmdd=MM-DD`（缺省取 JST 当日 `MM-DD`），返回往年今日（严格排除当前年份）的消息与博客记忆：`{ ok, mmdd, items, total }`，最多 10 条。 |
| `GET /api/archive/random` | 随机漫游一条归档记忆（约 70% 消息 / 30% 博客，任一库为空时自动回退）：`{ ok, item }`（两库均为空时 `item` 为 `null`）。 |
| `GET /api/archive/months?member=<name>` | 获取某成员有消息的月份列表，字段兼容 `mo.ym` / `mo.year + mo.month` / `string`。按类型筛选时与消息列表同步传 `&type=text`、`picture`、`voice` 或 `video`，收藏筛选时传 `&favorite=1`。按成员、类型和收藏状态分别缓存，保留并显示 `count: 0` 的月份。已有主题可在补丁版本中适配。 |
| `GET /api/archive/messages` | **必须传入整数 `year` 和 `month` 参数**（缺省会返回 HTTP 400）；应显式传 `order=desc` 以最新优先展示。若成员无任何月份，直接展示空态，不发非法请求。 |
| `GET /api/archive/calendar` | `?member=<name>&year=<Y>&month=<M>`，返回 `{ days: { "YYYY-MM-DD": count } }`。 |
| `GET /api/archive/blogs` | **不支持 `group=all`**；查全部团体时须并发请求 `nogizaka`、`sakurazaka`、`hinatazaka` 后按时间倒序合并。列表数组字段为 `posts`；单篇详情 `?id=<id>` 返回 `post`（正文 `body_text`、译文 `translation`、配图 `resolved_images`）。 |
| `GET /api/archive/blog_calendar` | `?group=<g>&year=<Y>&month=<M>[&author=...][&q=...]`，返回 `{ days }`；全部团体时需合并三团。 |
| `GET /api/archive/search` | `?member=<name>&q=<kw>&page=1`，**返回的消息对象不含 `member` 字段**，前端发起并发检索时必须手动把所属成员名绑定到每条命中项；点击跳转时必须切到该成员与所在月份、清空干扰筛选并滚动高亮目标消息 `id`。 |
| `GET /api/archive/gallery` | `?source=all\|message\|blog&page=1&per_page=18&order=desc[&member=...][&year=...]`，返回 `{ photos, has_more }`，每项自带轻量 WebP `thumb_url` 与无损原图 `url`。 |
| `GET /api/archive/letters` | `?member=<name>`，信件图片字段为 `media_url \|\| file_url \|\| url \|\| thumbnail_url`。同步接口为 `POST /api/archive/letters_sync?member=<name>`。 |
| `GET /api/archive/recap` | 周期回顾（需管理员权限，非管理员返回 401/403；兼容别名 `/api/archive/report`）。`?period=year\|month\|week&anchor=YYYY-MM-DD[&group=<g>][&member=<归一化姓名>][&q=<人名关键词>][&words=40][&word_source=msg\|blog\|all]`；窗口按 JST 自然日（周一为周首）。返回 `range.{start,end,label,prev_anchor,next_anchor}`、`summary.{total,messages,text,picture,video,voice,blogs,blog_images,active_members,member_count}`、`timeline[]`（年→12 个月、月/周→每日）、`groups[]`、`members[]`（按 `total` 倒序，`q` 仅过滤此列表）、`top_words[{word,count}]`、`available_groups[]`。`member` 指定后汇总/趋势/高频词切换为个人。内置 Vue 页面位于 `/recap`（`/report` 自动重定向至此）；现有 SPA 主题无需升级，如需在主题内展示回顾可直接调用此接口（可选 minor 版本）。 |
| 高频词出处 | 点击词后按需请求 `GET /api/archive/recap`，沿用当前 `period/anchor/group/member/word_source`，追加 `word=<top_words 中的原词>&page=1`。返回 `{word,total,occurrences,page,has_more,items}`，每页 10 条，按 JST 时间倒序。total 是内容条数，occurrences 是出现次数。每项含 `id,type,member,display,date,title,count,parts`。type 为 blog 或消息类型。parts 是原文片段数组（博客为标题、换行和正文），奇数下标是命中词，按纯文本渲染，禁止作为 HTML 插入。关闭时取消请求，不持久化正文。需管理员权限，现有主题可选 minor 升级。 |
| 博客高阶交互 | 振假名：`POST /api/archive/blogs/furigana`；长图导出：`POST /api/archive/blogs/card` + 轮询 `GET /api/archive/blogs/card_status?job_id=...` + 下载 `/api/archive/blogs/card_file?job_id=...`。 |

### 回顾分类明细

点击汇总卡片时请求 `GET /api/archive/recap?category=voice&page=1`（兼容 `/api/archive/report`），同步传入回顾的 `period`、`anchor`、`group`、`member`。分类支持 `total`、`messages`、`text`、`picture`、`video`、`voice`、`blogs`，与 `word` 互斥。成员卡片直接使用回顾的 `member` 或 `members` 中本期有发布的成员。

需管理员权限，返回 `{ok,category,total,page,total_pages,items}`，每页 10 条，按 JST 时间倒序。每项包含 `id,type,member,display,date,title,text,media_url`。博客类型为 `blog`。正文按纯文本渲染，媒体缺失时保留记录。图片使用 `?thumb=1`，音视频使用 `preload="none"`，关闭时停止播放并中止请求。现有 SPA 主题无需升级，可在 minor 版本中接入。

### 成员名匹配规范
不同接口的成员名可能混用空格、全角空格与下划线（如 `小坂 菜緒` 与 `小坂_菜緒`）。前端匹配成员时，必须统一做 `str.replace(/[\s　_]+/g, "").toLowerCase()` 归一化后再比对。

---

## 三、性能与外网弱网加载规范

1. **首屏 0ms 感知（HTML 骨架屏 + localStorage SWR）**：
   - 入口 `index.html` 必须内置首页骨架屏 HTML，禁止只写一行纯文本「加载中…」导致白屏闪烁；
   - 首页需使用 `localStorage` 缓存上次 `/api/archive/home` 结果，打开时 0ms 渲染缓存并在后台静默刷新。
2. **禁止首屏抢占浏览器 6 并发连接（专治公网隧道排队）**：
   - 相册页首屏只发 1 个 `gallery` 请求（建议 `per_page=18`），等首屏照片渲染后再异步拉取 `gallery_members` / `gallery_years` 并缓存；
   - 博客页先发文章列表请求，渲染后再异步拉取 `blog_authors` 并缓存；
   - 切换页签时使用 `AbortController` 自动取消上一页未完成请求；已加载过的页签保留内存缓存，切回秒开。
3. **WebP 缩略图与原图分离**：
   - 首页轮播、相册瀑布流/网格、博客列表封面、消息流内嵌图统一使用 `thumb_url`（或为 `/api/archive/(media|blog_media)/...` 拼接 `?thumb=1`）+ `loading="lazy"`；
   - 仅在点击进入灯箱（Lightbox）查看大图时加载不带 `?thumb=1` 的无损原图 `url`。
4. **全站骨架屏与滚动懒加载**：
   - 所有列表页（首页、消息、博客、相册、信件）切换加载态均使用卡片骨架屏（Skeleton）；
   - 消息、博客、相册接入 `IntersectionObserver`（`rootMargin: "320px"`）触底自动懒加载下一页，同时保留手动「加载更多」按钮兜底。

---

## 四、核心组件与排版规范

1. **分组人员 / 作者选择器（强制）**：
   - 消息成员、博客作者、相册成员、信件成员 **严禁使用原生 `<select>` 长列表**；
   - 必须使用自定义分组下拉组件：顶部内置实时搜索输入框，列表按 **乃木坂46 / 櫻坂46 / 日向坂46 / 运营与其他** 分组并支持组别折叠与计数展示。
2. **中日双语对照排版（方案 A · 强制）**：
   - 禁止使用左竖线 + 缩进的引用块错落写法，避免大段中日文使用斜体或全段加粗；
   - 统一采用 **严格左对齐 + 字号灰度轻分层**：日文原文略小（`13px`）+ 次级灰（`muted`），中间以极淡虚线分隔，中文译文使用清晰主文字色（`14.5px`、`font-weight: 500`）。
3. **主页等高不等宽写真轮播**：
   - 卡片图片区域统一高度（桌面 ~`240px` / 移动 ~`250px`），宽度根据后端 `w / h` 比例动态计算（竖图不裁切、横图设上限）；
   - 支持自动轮播（悬停 / 触碰 / 灯箱打开时暂停）、同步指示圆点与三团筛选胶囊。
4. **标配实用工具**：
   - 消息页与博客页均提供七列月历网格定位弹窗；
   - 相册页支持**最短列优先瀑布流**（结合图片 `w / h` 宽高比与翻页时的真实 DOM 列高校准，保证底部尽量平齐且追加新页不重排已有照片）与网格切换 + 排序切换；
   - 博客页采用**经典分页（上一页 / 页码 / 下一页 + 跳页输入）**，相册与消息采用无限加载 + 底部兜底按钮；
   - **增量追加禁整页重绘**：相册翻页加载更多（无限滚动）与异步元信息（`gallery_members` / `gallery_years`）回填时，**禁止**整页覆盖 `main.innerHTML` 重建已有 `<img>` 节点（否则会触发几十上百张缩略图重新排队，阻塞后续点击原图加载）；必须仅向现有列/网格追加新卡片并就地更新筛选控件；
   - **渐进式灯箱与原文直达**：点击相册或首页写真打开灯箱时，应先 0ms 展示已缓存的 `thumb_url` 缩略图，再以 `fetchPriority = "high"` 后台升级为高清原图 `url`（并带递增版本号防快速切图竞态）；灯箱底部需提供「**前往原博客 / 前往原消息**」直达按钮（博客打开阅读弹窗，消息跳至对应成员与日期定位；在博客正文或消息卡片内部查看大图时隐藏该按钮）；
   - **博客振假名必须保留双语译文**：`POST /api/archive/blogs/furigana` 返回 `furigana_content_json`（结构化双语注音块 `[{type:"text", jp:"<ruby>...</ruby>", zh:"中文"}, {type:"img", src:"..."}]`）、`furigana_html`（纯日文注音）与 `title`（标题注音）；在 `对照 / 中文` 模式下**禁止**直接用 `furigana_html` 覆盖正文，必须优先解析 `furigana_content_json` 渲染「注音日文 + 中文译文」，仅在 `原文` 模式或无结构化块时回退 `furigana_html`；
   - **博客长图下载必须处理缓存直出且禁止 `window.open`**：`POST /api/archive/blogs/card` 命中服务端缓存时会直接返回 `status: "ready"` 与 64 位哈希 `job_id`（`card_status` 仅接受 32 位异步任务 ID），因此前端**必须先判断 `created.status === "ready"` 立即下载**；触发下载时必须使用动态 `<a href="/api/archive/blogs/card_file?job_id=..." download>` + `.click()`，**禁止**在 `await` 轮询后调用易被浏览器拦截的 `window.open()`；
   - **视频首帧预览**：消息页 `<video>` 推荐使用 `src="...#t=0.001"` + `preload="metadata"`，既避免下载整段视频又能立刻显示首帧封面与总时长（告别黑框 `0:00`）；
   - **全站筛选与成员记忆**：通过 `localStorage` 记忆用户上次选中的成员、团体、作者、排序、视图布局与博客阅读模式（不锁死临时搜索词和具体日期）；
   - **禁止原生浏览器弹窗**：严禁使用浏览器原生 `alert()` / `confirm()` / `prompt()`，所有提示与错误反馈必须使用主题内非阻塞 Toast 或自定义弹窗；
   - 全局提供 **全文搜索（`Ctrl+K` + 悬浮入口）** 与 **回到顶部按钮**（滚动 > `360px` 渐显，叠放于搜索按钮正上方，留足底部安全区）。

---

## 五、移动端与深浅色红线（360px / 375px / 390px + iOS Safari）

1. **零横向溢出（防 iOS 整页缩放）**：
   - `html, body { max-width: 100%; overflow-x: clip; }`；
   - 所有 CSS Grid / Flex 卡片容器（尤其是消息动态与博客列表）**必须**设置 `min-width: 0; max-width: 100%; overflow: hidden;`，防止单条长 URL 撑爆列宽导致 iOS Safari 整页缩小。
   - 博客阅读器正文容器（及其内部 `em, div, p, span, a, pre, code` 等元素）**必须**设置 `overflow-x: hidden; overflow-wrap: anywhere; word-break: break-word;`（且 `pre` 使用 `white-space: pre-wrap;`、`table` 使用水平滚动容器），因为 `content_json` 双语对照会将正文中的 URL 以纯文本渲染在 `<em>`/`<div>` 内而非仅 `<a>` 标签，只给 `a` 加换行仍会导致移动端横向滑动。
2. **导航互斥与触控热区**：
   - 若桌面端与移动端使用两套导航结构，必须通过严格互斥的媒体查询控制显隐（避免同权重 CSS 覆盖导致出现双导航）；
   - 移动端交互按钮与输入框触控高度 `>= 40px`，表单控件强制 `font-size: 16px !important` 防止 iOS 聚焦自动放大。
3. **弹窗与筛选栏适配**：
   - 博客阅读器在 `<= 768px` 全屏化（`100vw × 100dvh`，适配 `safe-area-inset`），头部改为上下两层（操作栏置顶、标题独立占满整行）；
   - 月历与搜索弹窗宽度严格 `<= calc(100vw - 24px)`，七列星期与翻月箭头完整可见；
   - 消息 / 博客 / 相册筛选栏移动端支持「收起 / 展开 + 实时条件摘要」，状态按页存入 `sessionStorage`；
   - 信件与消息图片在移动端占满内容宽度，灯箱支持左右触摸滑切。
4. **深浅色双模**：通过 `html[data-theme="dark"]` 与 `localStorage("sakamichi_v2_color_scheme")` 与官方主题共享深浅色偏好。

---

## 六、上线验收清单与后续版本演进原则

### 6.1 打包验收清单
- [ ] 通过后端上传校验（`_validate_and_extract_theme_zip`）且「新窗预览」正常；
- [ ] `Ctrl+Shift+R` 硬刷新首帧出骨架屏 / 缓存内容，无白屏阻塞；
- [ ] 桌面 `1440px` 与手机 `360px / 390px` 下首页、消息、博客、相册、信件五页零横向溢出、无重复导航；
- [ ] 浅色 / 深色模式切换文字对比度清晰；
- [ ] 全局搜索点击博客与成员消息均能精准跳转并高亮；
- [ ] 列表走 `?thumb=1` WebP 缩略图，灯箱先秒出缩略图再高优升级原图，且支持「前往原博客 / 前往原消息」。

### 6.2 主题契约演进与同步更新原则
- 后端 `/api/archive/*` 新增字段或新功能时，须坚持**向下兼容旧字段**，同时在本规范「二、后端 API 契约」中同步补充文档；
- 当平台新增重要归档能力（如新媒体类型、新筛选维度、新交互接口）或发生体验级架构升级时，应在合适节点同步迭代官方示例 SPA 主题包并递增 `version`，保持生态长期可用。
