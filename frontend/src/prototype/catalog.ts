import type { PrototypePageEntry } from "./types";

export const PROTOTYPE_CATALOG: PrototypePageEntry[] = [
  // ------------------------------------------------------------------
  // 1. 通用与认证 (auth)
  // ------------------------------------------------------------------
  {
    id: "login",
    group: "auth",
    title: "登录页",
    route: "/login",
    summary: "独立全屏登录卡片，接入全站 --skin-* 暖色变量、Sun/Moon 切换、密码显隐与错误提醒。",
    actions: [
      { id: "login-error", label: "触发错误态", kind: "login-error", note: "提交空密码显示 role=alert 错误框" },
      { id: "login-pw-toggle", label: "切换密码显隐", kind: "dom-click", target: ".sk-auth-pw-toggle" },
    ],
    resolved: [
      "接入 --skin-* 语义变量，支持自定义 .zip 主题换肤与暖色基调",
      "主题按钮统一为 Lucide Sun / Moon 图标（移除旧 ◐ 字符）并对齐 40px 尺寸",
      "补齐 100dvh 视口高度与深色主按钮高对比度（保持去彩虹条的克制设计）",
      "零 CLS 提交按钮双层动效与错误抖动提示已就绪",
    ],
    issues: [],
    sourceFiles: ["frontend/src/views/LoginView.vue"],
  },
  {
    id: "not-found",
    group: "auth",
    title: "404 页面",
    route: "/not-found-demo",
    summary: "未匹配路由时的兜底提示页，展示无效路径与按角色区分的返回入口。",
    actions: [],
    resolved: [
      "接入 --skin-* 暖色变量（移除旧冷蓝黑 #0b0e17）与 Sun / Moon 图标",
      "按 authStore.isAdmin 动态控制「前往管理后台」入口显示",
    ],
    issues: [],
    sourceFiles: ["frontend/src/views/NotFoundView.vue"],
  },

  // ------------------------------------------------------------------
  // 2. 访客归档站 (archive) — 5 views
  // ------------------------------------------------------------------
  {
    id: "archive-home",
    group: "archive",
    title: "归档 · 首页",
    route: "/archive?section=home",
    summary: "Hero 痛包卡套 + 4 格统计 + 那年今日 + 1+4 画册/轮播 + 三团频道卡 + 双栏最新动态。",
    actions: [
      { id: "home-search", label: "全局搜索 (Ctrl+K)", kind: "archive-modal", target: "#searchFab" },
      { id: "home-pw", label: "用户菜单 / 改密", kind: "auth-modal", target: "password" },
      { id: "home-preview", label: "切换主题预览条", kind: "skin-preview", target: "tokyo-zine" },
    ],
    resolved: [
      "顶栏深浅色按钮改为响应式 Lucide Sun / Moon 图标",
      "移动端顶栏 .icon-btn 触控热区提升至 40×40px，补齐 :focus-visible 焦点环",
      "index.html 异步无阻塞加载 Cormorant Garamond 与 JetBrains Mono 字体",
    ],
    issues: [
      "P3：sakamichi.css（7,400+ 行）存在多轮覆写层，待模块化拆分清理",
    ],
    sourceFiles: [
      "frontend/src/skins/sakamichi/SakamichiArchiveShell.vue",
      "frontend/src/skins/sakamichi/sakamichiEngine.js",
      "frontend/src/skins/sakamichi/styles/sakamichi.css",
    ],
  },
  {
    id: "archive-messages",
    group: "archive",
    title: "归档 · 消息流",
    route: "/archive?section=messages",
    summary: "三团/成员分组筛选、文字/图片/视频/语音波形时间线、收藏与标签编辑、时间详情气泡。",
    actions: [
      { id: "msg-cal", label: "打开月历弹窗", kind: "archive-modal", target: "#msgCalBtn, .cal-btn, [id*='Cal']" },
      { id: "msg-search", label: "全局搜索", kind: "archive-modal", target: "#searchFab" },
      { id: "msg-lightbox", label: "打开图片灯箱", kind: "archive-modal", target: ".msg-media-img, .msg-photo-item img, .msg-card img.zoomable" },
      { id: "msg-member", label: "展开成员选择", kind: "dom-click", target: ".member-picker-btn, .gm-trigger, #msgMemberTrigger" },
    ],
    resolved: [
      "支持从 URL query（member / q / date）深链接预填筛选（与周期回顾联动）",
      "全局 :focus-visible 键盘焦点环与持久化弹簧滑块筛选条已生效",
    ],
    issues: [
      "P3：sakamichiEngine.js（7,500+ 行）为命令式 DOM 拼接，长期按第 9 节红线演进至 Vue 组件",
    ],
    sourceFiles: [
      "frontend/src/skins/sakamichi/sakamichiEngine.js",
      "frontend/src/skins/sakamichi/styles/sakamichi.css",
    ],
  },
  {
    id: "archive-blogs",
    group: "archive",
    title: "归档 · 博客列表",
    route: "/archive?section=blogs",
    summary: "官方博客列表、双语标题、作者/日期/关键词筛选、分页与跳页，点击进入阅读器弹窗。",
    actions: [
      { id: "blog-reader", label: "打开首篇博客阅读器", kind: "archive-modal", target: ".blog-row-card" },
      { id: "blog-cal", label: "打开月历弹窗", kind: "archive-modal", target: "#blogCalBtn, .cal-btn, [id*='Cal']" },
      { id: "blog-search", label: "全局搜索", kind: "archive-modal", target: "#searchFab" },
    ],
    resolved: [
      "支持从 URL query（group / q / date）深链接预填博客筛选",
    ],
    issues: [
      "后续：博客阅读器弹窗仍使用手写 .modal-mask，可随 P3 组件化统一迁至 BaseModal",
    ],
    sourceFiles: [
      "frontend/src/skins/sakamichi/SakamichiArchiveShell.vue",
      "frontend/src/skins/sakamichi/sakamichiEngine.js",
    ],
  },
  {
    id: "archive-gallery",
    group: "archive",
    title: "归档 · 相册",
    route: "/archive?section=gallery",
    summary: "痛包卡套瀑布流与网格双模式画廊，支持按来源/成员/年份筛选及渐进式高清灯箱。",
    actions: [
      { id: "gal-lightbox", label: "打开高清灯箱", kind: "archive-modal", target: ".masonry-card, .photo-card" },
      { id: "gal-view", label: "切换瀑布流 / 网格", kind: "dom-click", target: "[data-glayout]:not(.active)" },
      { id: "gal-search", label: "全局搜索", kind: "archive-modal", target: "#searchFab" },
    ],
    resolved: [
      "支持从 URL query（member）深链接定位成员相册",
      "持久化筛选条与瀑布流/网格弹簧滑块已上线",
    ],
    issues: [],
    sourceFiles: [
      "frontend/src/skins/sakamichi/sakamichiEngine.js",
      "frontend/src/skins/sakamichi/styles/sakamichi.css",
    ],
  },
  {
    id: "archive-letters",
    group: "archive",
    title: "归档 · 信件",
    route: "/archive?section=letters",
    summary: "仅管理员可见的 3 列信纸痛包卡片墙，支持成员筛选、收藏与同步信件确认。",
    actions: [
      { id: "let-lightbox", label: "打开信件图片灯箱", kind: "archive-modal", target: ".letter-card img, .letter-img" },
      { id: "let-sync", label: "触发同步操作", kind: "dom-click", target: "#letterSyncBtn, [data-letter-sync]" },
    ],
    issues: [
      "可选优化：信纸字体 LXGW WenKai 若需非 macOS 端手写体质感，可考虑按需子集加载",
    ],
    sourceFiles: [
      "frontend/src/skins/sakamichi/sakamichiEngine.js",
      "frontend/src/skins/sakamichi/styles/sakamichi.css",
    ],
  },

  // ------------------------------------------------------------------
  // 3. 周期回顾 (recap)
  // ------------------------------------------------------------------
  {
    id: "recap",
    group: "recap",
    title: "周期回顾（仅管理员）",
    route: "/recap",
    summary: "年/月/周切换、NumberFlow 动效统计卡、堆叠趋势柱图、内容构成、团体对比、高频词云与成员排行。",
    actions: [
      { id: "recap-cmd", label: "命令面板 (Ctrl+K)", kind: "dom-click", target: "command-palette" },
      { id: "recap-detail", label: "汇总明细弹窗", kind: "recap-modal", target: ".rp-stat" },
      { id: "recap-mentions", label: "高频词来源弹窗", kind: "recap-modal", target: ".rp-word" },
    ],
    resolved: [
      "修复 origin/main 中 groupOptions TDZ 白屏 Bug",
      "主容器版心对齐 1320px / 24px 左右边距，补齐 SAKAMICHI RECAP 页脚",
      "顶栏接入 GlobalCommandPalette（Ctrl+K），按钮样式与归档/后台顶栏保持统一",
      "打通「回顾 → 归档」深链接下钻，并补齐错误态深色对比度与移动端 40px 触控高度",
    ],
    issues: [
      "可选统一：RecapDetailsDialog / RecapMentionsDialog 当前为原生 <dialog>，后续可按需迁至 BaseModal",
    ],
    sourceFiles: [
      "frontend/src/views/RecapView.vue",
      "frontend/src/components/shared/RecapDetailsDialog.vue",
      "frontend/src/components/shared/RecapMentionsDialog.vue",
    ],
  },

  // ------------------------------------------------------------------
  // 4. 管理后台 (admin) — 7 tabs, 20 entries (overview + 19 sub-tabs)
  // ------------------------------------------------------------------
  {
    id: "admin-overview",
    group: "admin",
    subGroup: "总览",
    title: "运行状态总览",
    route: "/admin",
    summary: "状态 Hero、4 格可点击指标卡、AI 翻译冷却告警条、账号凭证健康列表与最近异常日志。",
    actions: [
      { id: "ov-cmd", label: "命令面板 (Ctrl+K)", kind: "dom-click", target: "command-palette" },
      { id: "ov-savebar", label: "预览底部未保存条", kind: "admin-modal", target: "dirty-bar" },
      { id: "ov-pw", label: "用户改密弹窗", kind: "auth-modal", target: "password" },
    ],
    resolved: [
      "顶栏搜索/命令按钮前后台统一为 34×34px .icon-btn，并统一 Lucide 图标（移除 ↻/⚡/🔑/🚪/🎬/⚠）",
      "明确区分「配置快照 rev:」与「运行版本 sha-7d21d4d」，避免混淆",
      "修复深色主按钮 #120f1c 高对比度、浅色 -500 状态字发虚与 Teleported 弹窗开关掉皮",
      "统一 z-index 叠层（下拉 40 < 顶栏 48 < 用户菜单 49 < 预览条 52 < 弹窗 60 < 命令面板 70 < Toast 95）",
      "补齐全局 :focus-visible 焦点环、BaseModal 嵌套滚动锁与移动端 40px 触控热区",
    ],
    issues: [],
    sourceFiles: [
      "frontend/src/skins/sakamichi/SakamichiAdminShell.vue",
      "frontend/src/skins/sakamichi/SakamichiAdminView.vue",
      "frontend/src/skins/sakamichi/styles/sakamichi-admin.css",
    ],
  },
  {
    id: "admin-monitor-accounts",
    group: "admin",
    subGroup: "监控",
    title: "账号与成员",
    route: "/admin?tab=monitor&sub=accounts",
    summary: "坂道账号池 CRUD、凭证智能解析、监控成员列表、社媒绑定与成员选择。",
    actions: [
      { id: "acc-create", label: "新增账号弹窗", kind: "admin-modal", target: "btn-text:新增账号|添加账号" },
      { id: "acc-cred", label: "编辑凭证弹窗", kind: "admin-modal", target: "btn-text:凭证|更新凭证" },
      { id: "acc-rename", label: "改名弹窗", kind: "admin-modal", target: "btn-text:改名|重命名" },
      { id: "acc-social", label: "社媒绑定弹窗", kind: "admin-modal", target: "btn-text:社媒|绑定" },
      { id: "acc-pick", label: "挑选成员", kind: "admin-modal", target: "btn-text:添加监控成员|拉取成员|挑选" },
    ],
    issues: [
      "后续批次：AdminAccountsPanel（1,939 行）内部弹窗可逐步迁入 BaseModal 并拆分表单子组件",
    ],
    sourceFiles: ["frontend/src/components/shared/AdminAccountsPanel.vue"],
  },
  {
    id: "admin-monitor-schedule",
    group: "admin",
    subGroup: "监控",
    title: "调度与社媒",
    route: "/admin?tab=monitor&sub=schedule",
    summary: "轮询间隔、静默时段、Instagram / X / TikTok / SHOWROOM 平台监控与 IG Session 检测。",
    actions: [
      { id: "sched-savebar", label: "预览底部保存条", kind: "admin-modal", target: "dirty-bar" },
    ],
    resolved: [
      "已为紧凑数字输入框预留 .sk-compact-input 移动端防缩放豁免类",
    ],
    issues: [],
    sourceFiles: ["frontend/src/components/shared/AdminMonitorSchedulePanel.vue"],
  },
  {
    id: "admin-channels-routes",
    group: "admin",
    subGroup: "推送",
    title: "通道与测试",
    route: "/admin?tab=channels&sub=routes",
    summary: "全局通道总开关、QQ/NapCat/TG 路由矩阵、协议参数、OneBot QR 登录、测试推送与社媒手动解析推送。",
    actions: [
      { id: "ch-create", label: "新增通道弹窗", kind: "admin-modal", target: "open-create-channel" },
      { id: "ch-subfilter", label: "订阅过滤弹窗", kind: "admin-modal", target: "open-sub-filter" },
      { id: "ch-savebar", label: "底部未保存条", kind: "admin-modal", target: "dirty-bar" },
    ],
    issues: [
      "后续批次：AdminChannelDialog 与 SubFilterModal 可评估迁入 BaseModal 统一遮罩模糊",
    ],
    sourceFiles: [
      "frontend/src/components/shared/AdminChannelsManager.vue",
      "frontend/src/components/shared/AdminChannelDialog.vue",
      "frontend/src/components/shared/SubFilterModal.vue",
    ],
  },
  {
    id: "admin-channels-bot",
    group: "admin",
    subGroup: "推送",
    title: "Bot 互动",
    route: "/admin?tab=channels&sub=bot",
    summary: "OneBot 群聊问答、命令触发、群作用域白名单与孤儿群提示。",
    actions: [],
    resolved: [
      "已享受到统一的 :focus-visible 焦点环、40px 子导航与全局命令面板跳转",
    ],
    issues: [],
    sourceFiles: ["frontend/src/components/shared/AdminBotAdvancedPanel.vue"],
  },
  {
    id: "admin-channels-diagnostics",
    group: "admin",
    subGroup: "推送",
    title: "链路诊断",
    route: "/admin?tab=channels&sub=diagnostics",
    summary: "逐成员投递路由诊断、冲突/缺失检测与成员投递意图处理弹窗。",
    actions: [
      { id: "diag-detail", label: "打开详情/修复弹窗", kind: "admin-modal", target: "btn-text:详情|处理|配置意图|查看" },
    ],
    resolved: [
      "投递意图确认弹窗已迁入共享 BaseModal（支持移动端 Bottom Sheet 与 Esc 关闭）",
    ],
    issues: [],
    sourceFiles: ["frontend/src/components/shared/AdminDeliveryDiagnosticsPanel.vue"],
  },
  {
    id: "admin-ai-providers",
    group: "admin",
    subGroup: "模型",
    title: "渠道仓库",
    route: "/admin?tab=ai&sub=providers",
    summary: "AI 供应商预设、自定义 Endpoint、API Key 环境变量状态、模型拉取与连通性测试。",
    actions: [
      { id: "ai-add-provider", label: "新增渠道弹窗", kind: "admin-modal", target: "btn-text:新增渠道|添加渠道" },
    ],
    issues: [
      "后续批次：AiProviderManager（1,358 行）内联弹窗可迁入 BaseModal",
    ],
    sourceFiles: [
      "frontend/src/components/shared/AdminAiPanel.vue",
      "frontend/src/components/shared/AiProviderManager.vue",
    ],
  },
  {
    id: "admin-ai-routes",
    group: "admin",
    subGroup: "模型",
    title: "场景路由",
    route: "/admin?tab=ai&sub=routes",
    summary: "消息/博客/问答/打标/语音五大场景的备选模型链、拖拽排序、思考深度与单条/批量探活。",
    actions: [
      { id: "ai-batch-test", label: "触发批量探活", kind: "dom-click", target: "button" },
    ],
    resolved: [
      "已接入 @dnd-kit/vue 拖拽排序与移动端弹性换行适配",
    ],
    issues: [],
    sourceFiles: [
      "frontend/src/components/shared/AdminAiPanel.vue",
      "frontend/src/components/shared/AiScenarioRouter.vue",
    ],
  },
  {
    id: "admin-ai-capabilities",
    group: "admin",
    subGroup: "模型",
    title: "能力与参数",
    route: "/admin?tab=ai&sub=capabilities",
    summary: "AI 总开关（含关闭警示横幅）、翻译/打标/语音并发与温度参数。",
    actions: [],
    resolved: [
      "已享受到统一子导航、焦点环与 Ctrl+K 快速直达",
    ],
    issues: [],
    sourceFiles: ["frontend/src/components/shared/AdminAiPanel.vue"],
  },
  {
    id: "admin-archive-tasks",
    group: "admin",
    subGroup: "归档",
    title: "补档任务",
    route: "/admin?tab=archive&sub=tasks",
    summary: "历史补档任务列表、进度条详情与重试，含消息补档与博客补档创建弹窗。",
    actions: [
      { id: "task-msg", label: "消息补档弹窗", kind: "admin-modal", target: "btn-text:消息补档|新建消息补档" },
      { id: "task-blog", label: "博客补档弹窗", kind: "admin-modal", target: "btn-text:博客补档|新建博客补档" },
    ],
    issues: [
      "后续批次：两个补档创建弹窗可迁入 BaseModal 统一移动端 Bottom Sheet",
    ],
    sourceFiles: ["frontend/src/components/shared/AdminArchiveTasksPanel.vue"],
  },
  {
    id: "admin-archive-storage",
    group: "admin",
    subGroup: "归档",
    title: "存储瘦身",
    route: "/admin?tab=archive&sub=storage",
    summary: "存储占用分类统计、受保护数据标识、缓存清理确认与博客本地图片清理。",
    actions: [
      { id: "storage-clean", label: "清理确认弹窗", kind: "admin-modal", target: "btn-text:清理" },
    ],
    resolved: [
      "存储清理确认弹窗已迁入共享 BaseModal（支持 Bottom Sheet、Esc 与焦点回归）",
    ],
    issues: [],
    sourceFiles: ["frontend/src/components/shared/AdminStoragePanel.vue"],
  },
  {
    id: "admin-archive-integrity",
    group: "admin",
    subGroup: "归档",
    title: "完整性与策略",
    route: "/admin?tab=archive&sub=integrity",
    summary: "归档结构化完整性自检、缺失统计与本地归档/日报策略配置。",
    actions: [],
    resolved: [
      "界面精简清晰，可作为后台轻量化卡片布局标杆",
    ],
    issues: [],
    sourceFiles: ["frontend/src/components/shared/AdminArchiveIntegrityPolicyPanel.vue"],
  },
  {
    id: "admin-security-overview",
    group: "admin",
    subGroup: "安全",
    title: "访客总览",
    route: "/admin?tab=security&sub=overview",
    summary: "安全总览 KPI、双轴趋势图、来源地区/模块/IP 榜单与内网流量过滤。",
    actions: [],
    resolved: [
      "已收口到 AdminView 统一弹簧子导航栏（消除独立重复子 Tab 栏）",
    ],
    issues: [
      "P3：AdminSecurityPanel（3,580+ 行）长期可按 5 个子页拆分为独立小组件",
    ],
    sourceFiles: ["frontend/src/components/shared/AdminSecurityPanel.vue"],
  },
  {
    id: "admin-security-visitors",
    group: "admin",
    subGroup: "安全",
    title: "访客明细",
    route: "/admin?tab=security&sub=visitors",
    summary: "访客请求分页明细、IP/账号/模块下钻筛选与快捷封禁入口。",
    actions: [
      { id: "sec-quick-rule", label: "快速封禁弹窗", kind: "admin-modal", target: "btn-text:封禁|拉黑|规则" },
    ],
    resolved: [
      "已收口到 AdminView 统一弹簧子导航栏",
    ],
    issues: [
      "可选优化：宽表在手机端可增加卡片视图以减少横向滚动",
    ],
    sourceFiles: ["frontend/src/components/shared/AdminSecurityPanel.vue"],
  },
  {
    id: "admin-security-rules",
    group: "admin",
    subGroup: "安全",
    title: "封禁名单",
    route: "/admin?tab=security&sub=rules",
    summary: "手动黑白名单规则、自动封禁记录、国家/地区屏蔽与倒计时解除。",
    actions: [
      { id: "sec-add-rule", label: "新增/快速规则弹窗", kind: "admin-modal", target: "btn-text:新增规则|添加规则|封禁" },
    ],
    resolved: [
      "已收口到 AdminView 统一弹簧子导航栏",
    ],
    issues: [],
    sourceFiles: ["frontend/src/components/shared/AdminSecurityPanel.vue"],
  },
  {
    id: "admin-security-users",
    group: "admin",
    subGroup: "安全",
    title: "用户权限",
    route: "/admin?tab=security&sub=users",
    summary: "站点账号列表、新增用户、角色切换、修改密码弹窗与博客翻译授权弹窗。",
    actions: [
      { id: "user-pwd", label: "修改密码弹窗", kind: "admin-modal", target: "btn-text:改密|修改密码|密码" },
      { id: "user-perm", label: "翻译权限弹窗", kind: "admin-modal", target: "btn-text:权限|授权" },
    ],
    resolved: [
      "修改密码、翻译权限、删除确认 3 个弹窗全部迁入共享 BaseModal（手机端 Bottom Sheet）",
      "已收口到 AdminView 统一弹簧子导航栏",
    ],
    issues: [],
    sourceFiles: ["frontend/src/components/shared/AdminUsersPanel.vue"],
  },
  {
    id: "admin-security-diagnostic",
    group: "admin",
    subGroup: "安全",
    title: "代理策略",
    route: "/admin?tab=security&sub=diagnostic",
    summary: "反向代理可信 IP 诊断、请求头解析结果与受信任代理 CIDR 配置。",
    actions: [],
    resolved: [
      "已收口到 AdminView 统一弹簧子导航栏",
    ],
    issues: [],
    sourceFiles: ["frontend/src/components/shared/AdminSecurityPanel.vue"],
  },
  {
    id: "admin-system-logs",
    group: "admin",
    subGroup: "系统",
    title: "实时日志",
    route: "/admin?tab=system&sub=logs",
    summary: "SSE 实时日志流（原型每 4s 模拟推送）、级别筛选、错误归档与自动滚动。",
    actions: [],
    resolved: [
      "已接入统一 Ctrl+K 快速跳转（搜索「日志」直达）",
    ],
    issues: [],
    sourceFiles: ["frontend/src/components/shared/AdminLogsSystemPanel.vue"],
  },
  {
    id: "admin-system-appearance",
    group: "admin",
    subGroup: "系统",
    title: "外观站点",
    route: "/admin?tab=system&sub=appearance",
    summary: "Komari 风格主题卡片画廊、.zip 上传、本地预览、主题参数设置弹窗、开发规范弹窗与博客长图风格。",
    actions: [
      { id: "theme-settings", label: "主题参数弹窗", kind: "admin-modal", target: "btn-text:参数|设置" },
      { id: "theme-spec", label: "开发规范弹窗", kind: "admin-modal", target: "btn-text:规范|开发指南|开发规范" },
      { id: "theme-preview", label: "开启本地预览条", kind: "skin-preview", target: "tokyo-zine" },
    ],
    issues: [
      "后续批次：参数设置弹窗与开发规范弹窗可迁入 BaseModal",
    ],
    sourceFiles: ["frontend/src/components/shared/ThemeManagerPanel.vue"],
  },
  {
    id: "admin-system-maintenance",
    group: "admin",
    subGroup: "系统",
    title: "运维配置",
    route: "/admin?tab=system&sub=maintenance",
    summary: "立即巡查、热重载、重启确认、代理测试、配置历史快照查看/回滚与密钥写入。",
    actions: [
      { id: "maint-restart", label: "重启确认弹窗", kind: "admin-modal", target: "btn-text:重启" },
      { id: "maint-history", label: "查看配置快照", kind: "admin-modal", target: "btn-text:查看|快照" },
    ],
    resolved: [
      "优雅重启确认与明文/快照恢复确认弹窗均已迁入共享 BaseModal",
    ],
    issues: [],
    sourceFiles: ["frontend/src/components/shared/AdminSystemMaintenancePanel.vue"],
  },
];

export const GROUP_META: Record<
  PrototypePageEntry["group"],
  { label: string; description: string }
> = {
  auth: { label: "通用与认证", description: "登录与兜底错误页" },
  archive: { label: "访客归档站", description: "5 大核心归档视图与浮层" },
  recap: { label: "周期回顾", description: "统计看板与明细弹窗" },
  admin: { label: "管理后台", description: "7 大模块 · 20 个子视图" },
};
