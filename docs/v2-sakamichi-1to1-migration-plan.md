# V2 前端向 SPA（`sakamichi-time-spa`）1:1 全面迁移落地计划

> **状态**：待按阶段推进（规划已落地，**未修改任何生产环境或前端业务代码**）  
> **真源基准**：线上运行中的 `sakamichi-time-spa`（`v1.7.12`：`index.html` 12.9 KB / `style.css` 51.9 KB / `app.js` 142 KB · 3,223 行 / 5 份 SVG 资产）  
> **关联规范**：[frontend-design-guidelines.md](frontend-design-guidelines.md)、[frontend-design-optimization-plan.md](frontend-design-optimization-plan.md)（第 9 节）

---

## 1. 核心目标与不可逾越的红线

1. **归档端 UI 1:1 + 功能 1:1**：
   - 以线上最新 `sakamichi-time-spa` 为唯一视觉与功能真源，Vue 3 V2 归档端在布局、间距、圆角、色彩 token、字体层级、浅/深色主题、桌面/移动端响应式以及全部交互细节上必须达到 **1:1 无视觉偏差**。
2. **验收未通过，绝不动生产环境**：
   - 所有开发与验证均在本地分支完成，通过本地预览服务直连真实归档数据进行逐页、逐弹窗实拍对比。
   - 必须由用户逐张确认对比截图与功能清单全部达标后，才允许切换 V2 默认皮肤或部署生产。
3. **严禁混用任何旧纸媒（Editorial）归档组件**：
   - 严禁在新皮肤 `frontend/src/skins/sakamichi/` 中复用 `EditorialArchiveView.vue`、`ArchiveHomePortal.vue`、`BlogFilterBar.vue`、`GalleryFilterBar.vue`、`ArchiveGlobalSearchModal.vue`、`BlogReaderModal.vue`、`ArchiveLightbox.vue` 等旧纸媒组件。
   - 所有页面、筛选栏气泡、卡片、弹窗必须按 SPA 源码 DOM 结构与 CSS 类名独立 1:1 重建。
4. **严格向下兼容**：
   - 保留现有 `editorial` 皮肤与全部 CSS 换肤包（如 `tokyo-zine`）完整可用；
   - 未来切换默认皮肤或退役独立 SPA 主题时，旧 `active.json` 配置必须在启动/加载阶段静默回退，不报错、不破坏用户配置。
5. **前后台分批推进**：
   - 先 100% 完成并验收**归档端**，再按同一套 `sakamichi` 设计系统统一**管理端、登录页、404 页**，不在归档端未验收前混改后台。

---

## 2. 真源资产与接口契约清单（`sakamichi-time-spa v1.7.12`）

### 2.1 静态与样式真源
- `style.css`（51.9 KB）：全套浅/深色 CSS 变量、毛玻璃顶栏、筛选栏气泡 `.filter-bar`、芯片 `.chip-btn`、分组下拉 `.gsel-*`、统一细箭头 `<select>`、三列信件 `.letter-card`、最短列瀑布流 `.masonry`、392px 年月月历 `.cal-modal-card`、380px 删除确认弹窗 `.confirm-modal-card`、关键词高亮 `.hl-mark`、全局搜索三 Tab `.gs-tabs` 等。
- 5 份 SVG 视觉资产：`tri-slash.svg`、`hero-cards.svg`、`channel-nogi.svg`、`channel-saku.svg`、`channel-hina.svg`。
- `admin-tokens.css`（3.2 KB）：为 Phase 5 统一管理端预留的视觉 token 映射。

### 2.2 涉及的全部 25 个后端 API 契约（严禁更改后端路径与语义）
- **认证**：`/api/auth/me`、`/api/auth/logout`、`/api/auth/change_password`
- **首页与成员**：`/api/archive/home`、`/api/archive/members`
- **消息**：`/api/archive/messages`、`/api/archive/months`、`/api/archive/calendar`、`/api/archive/search`
- **博客**：`/api/archive/blogs`、`/api/archive/blog_authors`、`/api/archive/blog_calendar`、`/api/archive/blog_media/`、`/api/archive/blogs/translate`、`/api/archive/blogs/delete_translation`、`/api/archive/blogs/furigana`、`/api/archive/blogs/card`、`/api/archive/blogs/card_status`、`/api/archive/blogs/card_file`
- **相册**：`/api/archive/gallery`、`/api/archive/gallery_members`、`/api/archive/gallery_years`
- **信件**：`/api/archive/letters`、`/api/archive/letters/favorite`、`/api/archive/letters_sync`

---

## 3. 目标目录架构（零混用旧组件）

在 `frontend/src/skins/sakamichi/` 下建立完全独立的 Vue 3 皮肤包：

```text
frontend/src/skins/sakamichi/
├── assets/
│   ├── tri-slash.svg
│   ├── hero-cards.svg
│   ├── channel-nogi.svg
│   ├── channel-saku.svg
│   └── channel-hina.svg
├── styles/
│   └── sakamichi.css                # 1:1 承接 SPA style.css（作用域隔离不污染 editorial）
├── composables/
│   ├── useSakamichiState.ts         # 归档导航、筛选偏好持久化、请求取消(AbortController)、Toast
│   └── useSearchHighlight.ts        # 统一 escHighlight / extractMatchSnippet（全站 3 处搜索共用）
├── components/
│   ├── SakamichiTopbar.vue          # 桌面单行 / 移动双行毛玻璃顶栏 + 极简 [🔍] + 深浅色 + 用户菜单
│   ├── SakamichiGroupedSelect.vue   # 分组成员/作者下拉（无 (0) 闪烁）
│   ├── SakamichiConfirmModal.vue    # 380px 自定义确认弹窗（删译确认等，零原生 confirm）
│   ├── SakamichiPasswordModal.vue   # 修改密码弹窗
│   ├── SakamichiBlogModal.vue       # 博客阅读弹窗（双语标题/方案A正文/振假名/翻译/删译/长图下载）
│   ├── SakamichiCalendarModal.vue   # 392px 智能定位 + 年/月下拉月历弹窗
│   ├── SakamichiGlobalSearch.vue    # 三 Tab 真实总数 + 上下文高亮 + 无限加载更多全局搜索
│   └── SakamichiLightbox.vue        # 渐进式缩略图→原图 + 移动端滑动 + 原文直达灯箱
├── views/
│   ├── SakamichiHomeView.vue        # 首页：Hero → 4宫格统计 → 写真画廊横滑 → 三坂频道 → 双栏最新
│   ├── SakamichiMessagesView.vue    # 消息页：筛选气泡 + 实时防抖检索 + 高亮消息流 + 视频首帧
│   ├── SakamichiBlogsView.vue       # 博客页：三团/作者/月历/实时防抖 + 高亮摘要 + 单人12篇经典分页
│   ├── SakamichiGalleryView.vue     # 相册页：来源角标(博客/Message) + 年份芯片 + 最短列瀑布流/网格
│   └── SakamichiLettersView.vue     # 信件页：V1 三列信纸卡片 + 收藏 + 同步最新信件
├── SakamichiArchiveShell.vue        # 顶栏 + 主容器 + 右下角单一 ↑ TOP + 全部弹窗挂载
└── SakamichiArchiveView.vue         # 5 大视图切换与生命周期编排
```

---

## 4. 分阶段推进计划（Phase 0 ～ Phase 5）

### Phase 0：冻结真源与皮肤骨架搭建（不动生产、不切默认）
- [ ] 在 `frontend/src/skins/sakamichi/` 落位 5 份 SVG 资产与 `styles/sakamichi.css`。
- [ ] 在 `frontend/src/skins/registry.ts` 注册新皮肤 `sakamichi`（代码 `B`，名称「坂道时光归档」），**暂时保持 `editorial` 为默认皮肤**，避免未完工前影响现有默认行为。
- [ ] 调整 `frontend/src/views/ArchiveView.vue`：当激活皮肤为 `sakamichi` 时，不渲染旧纸媒的右下角悬浮搜索条、`ArchiveLoadMoreBar`、旧版 `ArchiveGlobalSearchModal` / `ArchiveLightbox` / `BlogReaderModal`，完全交由 `SakamichiArchiveShell` 接管（`editorial` 皮肤行为保持 100% 不变）。
- [ ] **锁定本地真实数据源（绝不使用假数据、绝不启动监控和推送）**：
  - 本地已有完整真实数据位于 `D:\workspace\nogizaka-message-push\data\`：
    - `data\archive\archive.db`（28.3 MB）：**10,978 条真实 Message + 6 封真实信件 + 19+ 成员本地媒体目录**
    - `data\archive\blogs.db`（334.7 MB）：**17,188 篇真实三团博客**
    - `data\blog_images\`：乃木坂46 / 櫻坂46 / 日向坂46 本地博客原图
  - 本地预览统一采用 **纯 WebUI 模式**（仅调用 `src.webui.start_webui()`，不启动 `app.py` 监控循环、不执行任何拉取与推送），通过 `PYTHONPATH` 指向特性分支工作区、工作目录指向真实 `data/` 目录运行，确保看到 100% 真实线上级数据与交互表现。

### Phase 1：顶栏、通用交互底座与样式规范 1:1
- [ ] `SakamichiTopbar.vue`：桌面单行毛玻璃顶栏（品牌三斜杠 + 首页/消息/博客/相册/信件 + 极简 `[🔍]` 图标 + `◐` 深浅色切换 + 用户菜单 + 管理后台）；移动端双行布局（顶行品牌与工具、次行横向滚动 Tab）。
- [ ] `SakamichiGroupedSelect.vue`：按乃木坂46 / 櫻坂46 / 日向坂46 分组展示成员/作者，未加载完时不显示 `(0)` 闪烁。
- [ ] 统一全站 `<select>` 极细 10px SVG 下拉箭头与深浅色下拉底色。
- [ ] `SakamichiConfirmModal.vue`（380px 精致弹窗）、`SakamichiPasswordModal.vue`、全局自定义 Toast（彻底杜绝原生 `alert`/`confirm`）、右下角单一 `↑ TOP` 悬浮按钮（滚动显示）。

### Phase 2：五大归档页面 1:1 重建
- [ ] **首页（`SakamichiHomeView.vue`）**：严格按「Hero 三卡插画 → 4 宫格数据统计 → 综合写真画廊横滑（含团体筛选）→ 三坂归档频道并列（点击直达对应团博客）→ 最新消息 & 最新博客双栏」顺序还原，含骨架屏加载态。
- [ ] **消息页（`SakamichiMessagesView.vue`）**：成员分组下拉 + 统一细箭头月份下拉 + 月历定位按钮 + 类型芯片（全部/文字/图片/语音/视频）+ 排序切换 + **320ms IME 安全防抖实时检索** + 命中词 `.hl-mark` 高亮 + 语音播放器 + 视频 `#t=0.001` 首帧预览 + 无限滚动加载。
- [ ] **博客页（`SakamichiBlogsView.vue`）**：团体芯片 + 分组作者下拉 + 博客月历 + **320ms IME 安全防抖实时检索** + 日/中双语标题与命中摘要 `.hl-mark` 高亮 + **「全部团体」下选单人自动单团 12 篇/页** + 经典页码分页与跳页表单。
- [ ] **相册页（`SakamichiGalleryView.vue`）**：来源芯片（全部图片/消息配图/博客配图）+ 无 `(0)` 跳变成员下拉 + 年份统计芯片 + 排序 + 瀑布流/网格切换；每张卡片清晰展示 `博客` / `Message` 来源角标与日期；瀑布流采用**最短列优先增量追加**与防抖重排。
- [ ] **信件页（`SakamichiLettersView.vue`）**：按 V1 风格 1:1 呈现 3 列信纸卡片（顶部信纸大图 + 悬浮查看大图 + 日期/收藏星标/字数 + 下方独立可滚动正文），支持成员筛选与「同步最新信件」。

### Phase 3：四大交互弹窗 1:1 重建
- [ ] **博客阅读弹窗（`SakamichiBlogModal.vue`）**：
  - 双语标题、对照/原文/中文三态切换、方案 A 正文排版；
  - 结构化振假名开关（`/api/archive/blogs/furigana`）；
  - 手动触发 AI 翻译（`/api/archive/blogs/translate`）与 **380px 确认弹窗保护的「删译」**（`/api/archive/blogs/delete_translation`）；
  - 长图生成与缓存状态查询（`card_status` / `card` / `card_file`），支持 `<a download>` 直接下载。
- [ ] **月历定位弹窗（`SakamichiCalendarModal.vue`）**：
  - `392px` 紧凑圆角卡片；
  - 顶部 `2011～当前年` 年份下拉 + `1～12 月` 月份下拉 + 左右翻月；
  - 打开时自动智能定位到当前列表最新博客/消息所在年月；
  - 有数据日期高亮并带 `N篇`/`N条` 角标，支持「清除日期」。
- [ ] **全局全文搜索弹窗（`SakamichiGlobalSearch.vue`）**：
  - 顶栏 `[🔍]` 或 `Ctrl+K` 唤起；
  - 顶部「全部 / 官方博客 / 成员消息」三 Tab 切换并显示后端**真实命中总数**；
  - 博客与消息结果均展示命中处前后上下文片段 + `.hl-mark` 高亮；
  - 解除 15/20 条硬上限，支持底部「加载更多博客 / 加载更多消息」按需翻完。
- [ ] **写真灯箱（`SakamichiLightbox.vue`）**：
  - 渐进式加载（先展示缩略图立即开箱，后台无缝替换原图）；
  - 键盘左右键与移动端触控左右滑动切图；
  - 「查看原博客 / 定位原消息」直达入口与原图下载。

### Phase 4：本地真数据 1:1 全量验收门禁（上线前唯一关卡）
在本地同时打开 **线上 SPA（`v1.7.12`）** 与 **本地 Vue 3 `sakamichi` 皮肤**，逐项实拍截图对比并请用户逐张签字确认：

| 验收维度 | 必验页面 / 弹窗 | 必验视口与主题 |
| :--- | :--- | :--- |
| **5 大主页面** | 首页、消息、博客、相册（瀑布流 & 网格）、信件 | 桌面 `1440×900`（浅色 + 深色）+ 移动 `375×812`（浅色 + 深色） |
| **4 大弹窗** | 博客阅读（含振假名/删译 380px 确认）、392px 月历、三 Tab 全局搜索、渐进式灯箱 | 桌面 `1440×900` + 移动 `375×812` |
| **核心交互回归** | 实时防抖检索 + 高亮、单成员 12 篇/页分页跳页、无 `(0)` 跳变、月历智能定位年月、相册来源角标、长图直出下载 | 本地真实数据全流程操作验证 |
| **工程质量门禁** | `npm run build`、`vitest`、`ruff check .`、`python -m compileall -q src config tools tests main.py`、`pytest` | 全部 100% 绿灯 |

> **硬性承诺**：Phase 4 任意一张截图存在肉眼可见的视觉偏差，或任意一项功能与原 SPA 不一致，均**留在本地修复直到完全 1:1**，绝不合入默认、绝不推送部署生产。

### Phase 5：全站统一收口（管理后台 + 登录页 + 404 页 + 最终上线）

> 归档端在 Phase 4 全部 1:1 签收后，按**完全一致的 `sakamichi` 视觉语言**（浅/深色 token、毛玻璃顶栏、三斜杠品牌徽标 `tri-slash.svg`、圆角软阴影卡片、统一细箭头 `<select>`、统一 380px 确认弹窗、无硬编码色值）推进全站其余页面，实现真正意义上的**全站一体化体验**。

#### Phase 5A：管理后台（`/v2/admin`）统一
- [ ] **新增 `SakamichiAdminShell.vue` 与 `SakamichiAdminView.vue`**（复用 `admin-tokens.css` 视觉体系，不改动任何现有后台 API 路径、表单字段 ID 与配置语义）：
  - **桌面端**：单行毛玻璃顶栏集成品牌标 + 8 个核心管理 Tab（总览 / 账号 / 频道 / 定时与 AI / 工具 / 任务与诊断 / 日志与系统 / 主题与用户）+ 深浅色切换 + 返回归档站入口；
  - **移动端**：双行顶栏（顶行品牌+工具、次行横向可滚动 Tab），卡片自动单列堆叠、触控目标 `≥44px`；
  - **全局统一**：表单输入框、按钮、开关、`<select>` 细箭头、保存条（`AdminSaveBar`）、二次确认弹窗全部对齐 `sakamichi` 圆角与浅/深色对比度规范。

#### Phase 5B：登录页（`/v2/login`）统一
- [ ] **改造 `frontend/src/views/LoginView.vue`**：
  - 彻底移除旧纸媒 1px 墨线/无圆角风格，改为 `sakamichi` 柔和三坂微光背景 + 居中圆角毛玻璃卡片；
  - 顶部展示 `tri-slash.svg` 坂道三斜杠徽标与「坂道时光归档」标题，右上角保留浅/深色一键切换；
  - 完整保留现有登录表单字段、错误提示、回车提交、登录成功后的重定向（`redirect`）与访客返回归档站链接。

#### Phase 5C：404 / 异常兜底页（`NotFoundView.vue`）统一
- [ ] **改造 `frontend/src/views/NotFoundView.vue`**：
  - 采用与登录页一致的 `sakamichi` 柔和渐变底色 + 居中圆角卡片风格（带 `tri-slash.svg` 品牌标识与清晰的 `404` 视觉层级）；
  - 提供「返回归档首页」主按钮与「前往管理后台」次按钮，浅/深色与移动端均完美居中对齐。

#### Phase 5D：全站验收门禁与平滑切换上线
- [ ] **全站实拍验收**：对管理后台（全部 8 Tab）、登录页、404 页补充桌面 `1440×900`（浅/深色）与移动 `375×812`（浅/深色）截图对比，逐项确认通过；
- [ ] **切默认 & 兼容回退**：将 `sakamichi` 设为 V2 全局默认皮肤，确认旧 `active.json` 配置静默兼容回退、保留 `editorial` 与 CSS 换肤包（如 `tokyo-zine`）可用；
- [ ] **CI 绿灯 & 部署生产**：通过 `npm run build`、`vitest`、`ruff check .`、`compileall`、`pytest` 全量门禁后再提交推送并部署 NAS。

---

## 5. 风险预防清单（吸取前两次教训）

- **杜绝「先凑合上线再修」**：未完成 Phase 4 全部 18+ 张实拍对比图与功能勾选项前，绝不触碰生产容器。
- **杜绝「样式穿透污染」**：`sakamichi.css` 与 `editorial` token 严格按 `data-skin="sakamichi"` 隔离，确保切换回 `editorial` 或 `tokyo-zine` 换肤包时零错位。
- **杜绝「大组件一锅炖」**：每个页面与弹窗独立拆文件，单组件职责清晰，便于逐页对照 SPA 源码做像素级微调。
