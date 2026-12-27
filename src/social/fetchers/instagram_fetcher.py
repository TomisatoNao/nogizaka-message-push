"""
fetchers/instagram_fetcher.py — Instagram 监控

支持内容：
  * Feed 帖子（单图 / 多图 Carousel / Reel）
  * Story（图片 / 视频）—— Story 更新同步推送

定时发现只使用已配置会话的 Feed 接口。yt-dlp 的 `instagram:user` 已被
上游标记为失效；匿名 `web_profile_info` 在部署出口被限流，均不能把失败
当作“没有新帖”。已知帖子链接的 yt-dlp / Embed 解析仍保留作逐帖兜底。

关于「免登录」的实测结论（2026-09）：
 公开单帖 Embed 仍可在部分情况下匿名取得媒体，但不能替代账号 Feed
 的定时发现能力。匿名定时发现暂不执行；Story 也需要有效登录态。

  因此这里还提供一条「不需要在本程序里登录」的可行路径：
      platforms.instagram.cookies_from_browser = "chrome"   （或 edge / firefox）
  程序会直接复用你浏览器里已有的 Instagram 登录态（不接触账号密码、
  不产生新的登录行为）。X 与 TikTok 则完全免登录，无需任何 cookies。

多图 Carousel 由 yt-dlp 返回成 playlist，下载后目录里会出现多个文件，
downloader 通过「扫描目录差集」把它们全部收集为 MediaItem。
"""

import json
import logging
import os
import random
import re
import threading
import time
from datetime import datetime, timezone, timedelta

import httpx

from src.monitor_schedule import MonitorSchedule
from src.social.fetchers.social_base import SocialFetcher
from src.social.http_client import new_social_http_client
from src.social.instagram_embed import snowflake_epoch_seconds
from src.social.models import Post

log = logging.getLogger("social")

_JST = timezone(timedelta(hours=9))
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

USER_URL = "https://www.instagram.com/{account}/"
STORY_URL = "https://www.instagram.com/stories/{account}/"
POST_URL = "https://www.instagram.com/p/{shortcode}/"
WEB_PROFILE = ("https://www.instagram.com/api/v1/users/web_profile_info/"
               "?username={account}")
# 公开的 Web App ID（Instagram 前端自身使用的常量）
_IG_APP_ID = "936619743392459"
_JSON_SCRIPT_RE = re.compile(
    r'<script\b[^>]*\btype=["\']application/json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)


def _find_polaris_edges(obj: object) -> list[dict] | None:
    """在嵌套 SSR JSON 中定位 polaris_ordered_timeline_connection.edges 列表。"""
    stack: list[object] = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            conn = cur.get("polaris_ordered_timeline_connection")
            if isinstance(conn, dict) and isinstance(conn.get("edges"), list):
                return conn["edges"]
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    return None


def _extract_ssr_entries_from_html(html_text: str) -> list[dict] | None:
    """从 Instagram 主页 HTML 的 SSR script 节点提取公开帖子列表。

    若页面未包含 timeline SSR 数据（如壳页或登录墙），返回 ``None``，
    以便上层将其识别为「发现源不可用」而非误判为「无新帖」。
    """
    if not html_text or "polaris_ordered_timeline_connection" not in html_text:
        return None
    for match in _JSON_SCRIPT_RE.finditer(html_text):
        raw_json = (match.group(1) or "").strip()
        if "polaris_ordered_timeline_connection" not in raw_json:
            continue
        try:
            data = json.loads(raw_json)
        except ValueError:
            continue
        edges = _find_polaris_edges(data)
        if not edges:
            continue
        out: list[dict] = []
        seen: set[str] = set()
        for edge in edges:
            node = edge.get("node") if isinstance(edge, dict) else None
            if not isinstance(node, dict):
                continue
            code = str(node.get("code") or "").strip()
            if not code or code in seen:
                continue
            seen.add(code)
            pk = str(node.get("pk") or node.get("id") or "").strip()
            caption = str(((node.get("caption") or {}).get("text")) or "").strip()
            mt = int(node.get("media_type") or 1)
            ptype = str(node.get("product_type") or "").strip().lower()
            carousel_cnt = int(node.get("carousel_media_count") or 0)
            if mt == 8 or carousel_cnt > 1:
                kind = "carousel"
            elif mt == 2 or ptype in {"clips", "igtv"}:
                kind = "reel"
            else:
                kind = "post"
            url = (
                f"https://www.instagram.com/reel/{code}/"
                if kind == "reel"
                else POST_URL.format(shortcode=code)
            )
            ts = int(node.get("taken_at") or 0) or snowflake_epoch_seconds(
                media_id=pk, shortcode=code
            )
            out.append({
                "id": code,
                "url": url,
                "timestamp": ts,
                "title": caption,
                "kind": kind,
                "source": "anonymous_ssr",
            })
        if out:
            return out
    return None


class InstagramSessionRejected(RuntimeError):
    """A logged-in Instagram endpoint explicitly rejected the session."""


class InstagramDiscoveryUnavailable(RuntimeError):
    """No reliable account-feed discovery source is available."""


def _safe_feed_reason(error: Exception) -> str:
    """Avoid exposing URLs, cookies or proxy credentials in the status API."""
    if isinstance(error, InstagramDiscoveryUnavailable):
        return str(error)
    match = re.search(r"feed/username HTTP (\d{3})", str(error))
    if match:
        return f"Feed 接口 HTTP {match.group(1)}"
    if "feed/username 响应缺少 items" in str(error):
        return "Feed 接口响应格式异常"
    return type(error).__name__


class InstagramFetcher(SocialFetcher):
    platform_name = "instagram"
    kinds = ("post", "carousel", "reel", "story")
    _last_blocked_log: float = 0.0

    def __init__(self, config: dict, store=None, downloader=None,
                 on_session_lost=None):
        super().__init__(config, store, downloader)
        # 登录态失效时的告警回调（由 SyncManager 注入，用于推送 QQ）
        self._on_session_lost = on_session_lost
        from src.config.store import get_config

        proxy = (
            self.cfg.get("proxy")
            or config.get("proxy")
            or get_config().runtime.proxy
            or os.environ.get("HTTP_PROXY")
            or os.environ.get("HTTPS_PROXY")
            or os.environ.get("ALL_PROXY")
            or ""
        )
        self._proxy = str(proxy or "")
        self._session = new_social_http_client(
            headers={
                "User-Agent": _UA,
                "X-IG-App-ID": _IG_APP_ID,
                "Accept": "*/*",
                "Accept-Language": "ja,en;q=0.8",
            },
            proxy=self._proxy or None,
            follow_redirects=True,
        )
        self._warmed = False
        self._session_fingerprint: tuple | None = None
        self._session_lock = threading.RLock()
        self._login_hint_shown = False
        self._last_blocked_log = 0.0
        # 每个账号单独维护 Story 限频状态；不能让先轮询的账号压住其它账号。
        self._story_checked: dict[str, float] = {}
        self._story_next_gap: dict[str, int] = {}
        # 账号名 → 数字 ID（Story 接口需要，解析一次即缓存）
        self._uid_cache: dict[str, str] = {}
        self._feed_status_lock = threading.Lock()
        self._feed_status: dict[str, dict] = {}
        self._last_unavailable_reason: dict[str, str] = {}

    def discovery_status(self) -> dict:
        """Runtime-only, non-secret Feed check results for the admin status page."""
        with self._feed_status_lock:
            return {account: status.copy() for account, status in self._feed_status.items()
                    if account in self.accounts}

    def _record_feed_status(self, account: str, state: str, reason: str = "") -> None:
        now = time.time()
        with self._feed_status_lock:
            previous = self._feed_status.get(account, {})
            status = {
                "state": state,
                "last_attempt_at": now,
                "last_success_at": previous.get("last_success_at"),
                "consecutive_failures": previous.get("consecutive_failures", 0),
                "reason": reason[:160],
            }
            if state == "ok":
                status["last_success_at"] = now
                status["consecutive_failures"] = 0
            elif state in ("error", "unavailable"):
                status["consecutive_failures"] += 1
            self._feed_status[account] = status

    @property
    def has_cookies(self) -> bool:
        """当前会话是否真的加载了 Instagram 登录态。

        不能仅凭 ``cookies_file`` / ``cookies_from_browser`` 有值就认为已
        登录：路径可能失效、浏览器读取可能失败。Feed 的匿名路径应在这种
        情况下继续工作，而 Story 则应明确跳过。
        """
        if self._warmed and self._session_source_fingerprint(self.cfg) != self._session_fingerprint:
            self._warm_session()
        if self._session.cookies.get("sessionid"):
            return True
        if self._warmed:
            return False
        cfg = self.cfg
        cfile = (cfg.get("cookies_file") or "").strip()
        browser = (cfg.get("cookies_from_browser") or "").strip()
        try:
            from src.social import ig_session
            return bool(ig_session.resolve_cookies(cfile, browser).get("sessionid"))
        except Exception:
            return False

    def get_interval(self) -> int:
        """Dual-mode polling interval: isolate anonymous SSR frequency from logged-in Cookies."""
        cfg = self.cfg
        if not self.has_cookies and cfg.get("anonymous_ssr_enabled", True) is not False:
            now = datetime.now(timezone.utc)
            schedule = MonitorSchedule.from_config(self._config)
            is_night = schedule.interval_phase(now) == "night"
            rng = (
                cfg.get("anonymous_night_interval_range_seconds") if is_night else None
            ) or cfg.get("anonymous_interval_range_seconds")
            if isinstance(rng, (list, tuple)) and len(rng) == 2:
                try:
                    lo, hi = int(rng[0]), int(rng[1])
                    if lo > hi:
                        lo, hi = hi, lo
                    if lo > 0:
                        return max(5, random.randint(lo, hi))  # nosec B311
                except (TypeError, ValueError):
                    pass
        return super().get_interval()

    @staticmethod
    def _cookie_file_marker(cfile: str) -> tuple:
        if not cfile:
            return ()
        path = os.path.expanduser(cfile)
        try:
            stat = os.stat(path)
        except OSError:
            return ("missing", path)
        return (int(stat.st_mtime_ns), int(stat.st_size))

    def _session_source_fingerprint(self, cfg: dict) -> tuple:
        """Return only non-secret inputs that determine session loading."""
        from src.social import ig_session

        cfile = (cfg.get("cookies_file") or "").strip()
        return (
            (cfg.get("user_agent") or "").strip(),
            cfile,
            self._cookie_file_marker(cfile),
            (cfg.get("cookies_from_browser") or "").strip().lower(),
            ig_session.cookie_store_version(),
        )

    # ── 会话准备 ─────────────────────────────────────────

    def _warm_session(self) -> None:
        """Load an existing session without touching Instagram anonymously."""
        cfg = self.cfg
        source_fingerprint = self._session_source_fingerprint(cfg)
        with self._session_lock:
            if self._warmed and source_fingerprint == self._session_fingerprint:
                return

            # Cookies 可由 WebUI 热更新。配置对象本身不一定变化，因此一旦
            # 来源版本改变，必须清掉旧 session，避免用旧 sessionid 继续请求。
            if self._warmed:
                self._session.cookies.clear()
                self._session.headers.pop("X-CSRFToken", None)
                self._uid_cache.clear()
            self._warmed = True
            self._session_fingerprint = source_fingerprint

            # UA 应与建立该会话的浏览器一致 —— 同一个 sessionid 换客户端指纹
            # 是明显的风险信号，配置里填了就用配置的
            ua = (cfg.get("user_agent") or "").strip()
            self._session.headers["User-Agent"] = ua or _UA

            # 1) 复用已有登录态：cookies_file 优先，其次 SQLite / 环境变量，其次浏览器
            cfile = (cfg.get("cookies_file") or "").strip()
            from src.social import ig_session
            cookies = ig_session.read_cookie_file(cfile)
            if cookies:
                log.info("[instagram] 已加载登录态 cookies（%s 个）", len(cookies))
            if not cookies:
                browser = (cfg.get("cookies_from_browser") or "").strip()
                if browser:
                    cookies = _cookies_from_browser(browser)
                    if cookies:
                        log.info("[instagram] 已复用 %s 浏览器中的登录态（%s 个 cookie）",
                                 browser, len(cookies))

            if cookies:
                self._session.cookies.update(cookies)
                # csrftoken 必须取自**同一套** cookies；若用预热请求拿到的匿名
                # token，会和 sessionid 对不上，导致接口直接拒绝
                if cookies.get("csrftoken"):
                    self._session.headers["X-CSRFToken"] = cookies["csrftoken"]
            # 匿名主页发现已暂停；无凭证时不再预热主页，避免无效请求。

    def _session_failed(self, reason: str) -> None:
        """标记登录态失效并（首次）告警。

        cookies 的失效时间不可预测（浏览器退出登录、改密码、IG 判定异常都会
        立刻作废），所以不能靠猜 —— 只能在真的用不了时立刻发现并通知。
        """
        from src.social import ig_session
        if not self.has_cookies:
            return          # 本来就没配 cookies，不算「失效」
        if not ig_session.mark_invalid(reason):
            return          # 之前已经标记过，不重复告警
        msg = ("【社媒监控提醒】Instagram 登录态已失效\n"
               f"原因：{reason}\n"
               "影响：Instagram 的 Feed 与 Story 已停止抓取（其它平台不受影响）\n"
               "处理：在后台「Instagram 登录态」页重新粘贴 cookies 即可")
        log.warning("[instagram] ⚠️ 登录态失效：%s", reason)
        if self._on_session_lost:
            try:
                self._on_session_lost(msg)
            except Exception as e:
                log.debug("[instagram] 登录态失效告警发送失败: %s", e)

    def _session_ok(self) -> None:
        from src.social import ig_session
        try:
            ig_session.mark_valid()
        except Exception:  # nosec B110
            pass

    # ── 登录态引导（仅触发一次）─────────────────────────────

    def _hint_login_once(self) -> None:
        if self._login_hint_shown:
            return
        self._login_hint_shown = True
        log.warning(
            "[instagram] ⚠️ 当前未配置有效登录态，Feed 定时发现与 Story 已暂停；"
            "已知公开单帖链接仍可尝试匿名 Embed，私密或受限内容无法抓取。\n"
            "建议在具有 Instagram 正常访问权限的环境中配置登录态（任选其一）：\n"
            "  ① 安装浏览器扩展（如 Get cookies.txt LOCALLY），导出 "
            "instagram.com 的 cookies.txt，填到 config.json → "
            'platforms.instagram.cookies_file；\n'
            '  ② 或设置 "cookies_from_browser": "chrome"（需完全关闭该浏览器；'
            "较新版 Chrome/Edge 启用了 App-Bound 加密，可能读取失败）。\n"
            "两种方式都只是复用你浏览器里已有的登录态，程序不接触账号密码。"
            "X 与 TikTok 完全免登录，不受此限制。")

    # ── 主流程 ───────────────────────────────────────────

    def fetch(self) -> list[Post]:
        """Instagram 严格串行遍历所有账号，并在账号之间加入礼貌间隔，避免并发风暴触发 WAF 429。"""
        from src.social.ig_safety import Blocked, get_guard
        posts: list[Post] = []
        accounts = self.accounts
        if not accounts:
            log.debug("[%s] 未配置监控账号，跳过", self.platform_name)
            return posts

        guard = get_guard()
        ssr_ok = 0
        ssr_fail = 0
        ssr_paused = 0
        for idx, account in enumerate(accounts):
            # 1. 检查是否处于熔断、静默时段或达到每小时上限；若是则直接中断整轮，不再继续请求后续账号
            try:
                guard.peek_blocked(self._config)
            except Blocked as e:
                if self.cfg.get("include_feed", True):
                    for pending_account in accounts[idx:]:
                        self._record_feed_status(pending_account, "paused", str(e))
                ssr_paused += len(accounts) - idx
                now = time.time()
                if now - self._last_blocked_log > 60:
                    self._last_blocked_log = now
                    log.info("[instagram] ⏸ %s（本轮巡查已安全暂停）", e)
                else:
                    log.debug("[instagram] ⏸ %s", e)
                break

            log.debug("[%s] 🔎 开始检查账号 @%s (%d/%d)", self.platform_name, account, idx + 1, len(accounts))
            try:
                got = self._fetch_account(account)
            except Exception as e:
                if self.cfg.get("include_feed", True):
                    self._record_feed_status(account, "error", _safe_feed_reason(e))
                log.warning("[%s] @%s 检查失败: %s", self.platform_name, account,
                            _safe_feed_reason(e))
                got = []

            state = self.discovery_status().get(account, {}).get("state")
            if state == "ok":
                ssr_ok += 1
            elif state == "paused":
                ssr_paused += 1
            elif state in ("unavailable", "error"):
                ssr_fail += 1

            if got:
                m_name = self.member_name(account)
                for p in got:
                    if m_name:
                        p.extra["member_name"] = m_name
                    p.extra["account"] = account
                log.info("[%s] 🆕 @%s 发现 %s 条新内容", self.platform_name, account, len(got))
                posts.extend(got)
            else:
                if state in ("error", "unavailable", "paused"):
                    log.debug("[%s] @%s 未取得新内容（Feed 检查状态：%s）",
                              self.platform_name, account, state)
                else:
                    log.debug("[%s] ✅ @%s 无新内容", self.platform_name, account)

            # 2. 若不是最后一个账号，在账号间增加 2.0 ~ 4.5 秒的随机休眠，模拟真人浏览节奏
            if idx < len(accounts) - 1:
                time.sleep(random.uniform(2.0, 4.5))  # nosec B311

        if (
            not self.has_cookies
            and self.cfg.get("include_feed", True)
            and self.cfg.get("anonymous_ssr_enabled", True) is not False
        ):
            alert_msg = guard.record_ssr_round_result(
                self._config,
                ok_count=ssr_ok,
                fail_count=ssr_fail,
                paused_count=ssr_paused,
            )
            if alert_msg:
                log.warning("[instagram] ⚠️ %s", alert_msg)
                if self._on_session_lost:
                    try:
                        self._on_session_lost(f"【社媒告警】{alert_msg}")
                    except Exception as exc:  # nosec B110
                        log.debug("[instagram] 匿名 SSR 告警推送失败: %s", exc)

        return posts

    def _fetch_account(self, account: str) -> list[Post]:
        """抓取单个账号。所有网络行为都先经过风控闸门。"""
        from src.social.ig_safety import Blocked, get_guard
        posts: list[Post] = []
        cfg = self.cfg
        guard = get_guard()

        try:
            guard.peek_blocked(self._config)
        except Blocked as e:
            if cfg.get("include_feed", True):
                self._record_feed_status(account, "paused", str(e))
            now = time.time()
            if now - self._last_blocked_log > 60:
                self._last_blocked_log = now
                log.info("[instagram] ⏸ %s", e)
            else:
                log.debug("[instagram] ⏸ %s", e)
            return posts

        if cfg.get("include_feed", True):
            try:
                posts.extend(self._fetch_feed(account))
                self._last_unavailable_reason.pop(account, None)
                mode_note = "" if self.has_cookies else "anonymous_ssr"
                self._record_feed_status(account, "ok", mode_note)
                guard.record_ok()
            except Blocked as e:
                self._record_feed_status(account, "paused", str(e))
                log.info("[instagram] ⏸ %s", e)
                return posts
            except InstagramDiscoveryUnavailable as e:
                reason = str(e)
                self._record_feed_status(account, "unavailable", reason)
                throttle_key = (
                    "no_session_ssr"
                    if (not self.has_cookies and "未配置有效登录态" in reason)
                    else reason
                )
                if self._last_unavailable_reason.get(account) != throttle_key:
                    self._last_unavailable_reason[account] = throttle_key
                    log.warning("[instagram] @%s Feed 未检查：%s", account, reason)
                else:
                    log.debug("[instagram] @%s Feed 仍未检查（同原因已节流）：%s", account, reason)
            except Exception as e:
                self._record_feed_status(account, "error", _safe_feed_reason(e))
                self._note_risk(e)
                log.warning("[instagram] @%s Feed 检查失败: %s", account,
                            _safe_feed_reason(e))
        else:
            self._record_feed_status(account, "disabled")

        # Story 是强登录态接口，审查更严 —— 未配置 Cookies 时直接跳过，避免无效 401/403
        if cfg.get("include_stories", True) and self._story_due(account):
            if not self.has_cookies:
                log.debug("[instagram] @%s 未配置 Cookies，跳过 Story 抓取", account)
            else:
                try:
                    posts.extend(self._fetch_stories(account))
                    guard.record_ok()
                    self._story_checked[account] = time.time()
                except Blocked as e:
                    log.info("[instagram] ⏸ Story：%s", e)
                except Exception as e:
                    self._note_risk(e)
                    log.warning("[instagram] @%s Story 检查失败: %s", account,
                                str(e).replace("\n", " ")[:200])
        return posts

    def _story_due(self, account: str) -> bool:
        """该账号的 Story 是否到检查时间。

        每个账号独立抽取并维持等待时长；轮询是串行的，若共享最近检查时间，
        排在前面的账号会让后续账号永远不再检查 Story。
        """
        last = self._story_checked.get(account, 0)
        if not last:
            return True
        gap = self._story_next_gap.get(account)
        if gap is None:
            gap = self._roll_story_gap()
            self._story_next_gap[account] = gap
        if (time.time() - last) >= gap:
            self._story_next_gap[account] = self._roll_story_gap()
            return True
        return False

    def _roll_story_gap(self) -> int:
        import random
        rng = self.cfg.get("story_interval_range_seconds")
        if isinstance(rng, (list, tuple)) and len(rng) == 2:
            try:
                lo, hi = int(rng[0]), int(rng[1])
                if lo > hi:
                    lo, hi = hi, lo
                if lo > 0:
                    return random.randint(lo, hi)  # nosec B311
            except (TypeError, ValueError):
                pass
        return int(self.cfg.get("story_interval_seconds", 3600) or 3600)

    def _note_risk(self, e: Exception) -> None:
        """把 401/403/429 记为风控信号，累计到阈值就熔断。

        ⚠️ 关键区分：
          401 / 403 → **登录态真的失效**，需要提示重新导出 cookies
          429       → 只是**限流**，会话可能完全正常。实测某些接口
                      （如 web_profile_info）对本机 IP 恒返回 429，
                      拿它判定失效会造成「一上来就说登录态失效」的误报。
        """
        from src.social.ig_safety import get_guard
        msg = str(e)
        has_session = self.has_cookies
        for code in (401, 403):
            if str(code) in msg:
                get_guard().record_failure(self._config, code, has_session=has_session)
                self._session_failed(f"接口返回 HTTP {code}，登录态已失效")
                return
        if "429" in msg:
            if get_guard().record_failure(self._config, 429, has_session=has_session):
                if has_session:
                    log.warning("[instagram] 连续限流已触发熔断 —— "
                                "这是频率问题，登录态未必失效")
            return

    # ── Feed ─────────────────────────────────────────────

    def _fetch_feed(self, account: str) -> list[Post]:
        entries = self._list_feed_entries(account)
        if not entries:
            self._touch_polled_if_bootstrapped(account, kind="feed")
            return []

        ids = [f"instagram_{e['id']}" for e in entries]
        if self._bootstrap_guard(account, ids, kind="feed"):
            return []

        fresh = [e for e in entries
                 if not self.is_sent(f"instagram_{e['id']}")]
        fresh = self._filter_stale_posts(
            fresh,
            account,
            id_fn=lambda e: f"instagram_{e['id']}",
            ts_fn=lambda e: e.get("timestamp") or 0,
            kind="feed",
        )
        fresh.sort(key=lambda e: e.get("timestamp") or 0)
        if len(fresh) > self.max_items_per_poll:
            log.info("[instagram] @%s Feed 新内容 %s 条，本轮先处理最新 %s 条",
                     account, len(fresh), self.max_items_per_poll)
            fresh = fresh[-self.max_items_per_poll:]

        out: list[Post] = []
        for e in fresh:
            try:
                p = self._build_feed_post(account, e)
                if p is not None:
                    out.append(p)
            except Exception as ex:
                log.warning("[instagram] 处理帖子 %s 失败: %s", e.get("id"), ex)
        return out

    def _api_feed_entries(self, account: str) -> list[dict]:
        """带登录态的 Feed 接口（实测唯一稳定可用的一条）。

        `i.instagram.com/api/v1/feed/user/<name>/username/` 在有会话时返回
        完整的 items 列表（含 shortcode / 时间戳 / 正文 / 轮播 / 原图与视频直链）。

        为什么不用其它路径（都实测过）：
          * yt-dlp 的 instagram:user → "Unable to extract data"，已失效
          * web_profile_info → 对本机 IP **恒返回 429**，与登录态无关
        直接拿到媒体直链还有个额外好处：不必再让 yt-dlp 逐帖解析，请求数大幅减少。
        """
        from src.social.ig_safety import get_guard
        get_guard().check(self._config, what="feed API")
        url = (f"https://i.instagram.com/api/v1/feed/user/"
               f"{account}/username/")
        r = self._session.get(url, timeout=self._dl.timeout)
        if r.status_code in (401, 403):
            self._session_failed(f"Feed 接口返回 HTTP {r.status_code}")
            raise RuntimeError(f"feed/username HTTP {r.status_code}（登录态被拒）")
        if r.status_code != 200:
            raise RuntimeError(f"feed/username HTTP {r.status_code}")
        try:
            data = r.json()
        except ValueError as e:
            raise RuntimeError(f"feed/username 返回非 JSON: {e}") from e

        items = data.get("items")
        if not isinstance(items, list):
            raise RuntimeError("feed/username 响应缺少 items 列表，不能视为无新帖")
        self._session_ok()
        out: list[dict] = []
        for m in items:
            code = m.get("code")
            if not code:
                continue
            mt = int(m.get("media_type") or 1)
            kind = ("carousel" if mt == 8 else
                    "reel" if mt == 2 else "post")
            out.append({
                "id": code,
                "url": POST_URL.format(shortcode=code),
                "timestamp": int(m.get("taken_at") or 0),
                "title": ((m.get("caption") or {}).get("text") or ""),
                "kind": kind,
                "media": _extract_media(m),
            })
        log.debug("[instagram] Feed 接口取得 @%s 的 %s 条帖子", account, len(out))
        return out

    def _resolve_uid(self, account: str) -> str:
        """账号名 → 数字 ID（Story 接口需要）。结果缓存，避免重复请求。"""
        if account in self._uid_cache:
            return self._uid_cache[account]
        from src.social.ig_safety import get_guard
        get_guard().check(self._config, what="uid 解析")
        r = self._session.get(
            f"https://i.instagram.com/api/v1/feed/user/{account}/username/",
            timeout=self._dl.timeout)
        if r.status_code in (401, 403):
            reason = f"Story account lookup returned HTTP {r.status_code}"
            self._session_failed(reason)
            raise InstagramSessionRejected(reason)
        if r.status_code != 200:
            raise RuntimeError(f"Story account lookup returned HTTP {r.status_code}")
        uid = ""
        try:
            d = r.json()
            uid = str((d.get("user") or {}).get("pk")
                      or (d.get("user") or {}).get("id") or "")
            if not uid and d.get("items"):
                uid = str(((d["items"][0].get("user") or {}).get("pk")) or "")
        except ValueError as e:
            raise RuntimeError("Story account lookup returned invalid JSON") from e
        if uid:
            self._uid_cache[account] = uid
        return uid

    def _api_story_entries(self, account: str) -> list[dict]:
        """带登录态的 Story 接口。

        `feed/reels_media/?reel_ids=<uid>` 返回该账号当前全部 Story
        （含原图 / 视频直链与过期时间）。

        为什么不用 yt-dlp：实测它的 `instagram:story` extractor 对本账号
        **恒返回 0 条**，即使当时确实有 Story —— 已经失效了。
        """
        from src.social.ig_safety import get_guard
        uid = self._resolve_uid(account)
        if not uid:
            raise RuntimeError("无法解析账号数字 ID")

        get_guard().check(self._config, what="story API")
        r = self._session.get(
            "https://i.instagram.com/api/v1/feed/reels_media/",
            params={"reel_ids": uid}, timeout=self._dl.timeout)
        if r.status_code in (401, 403):
            reason = f"Story API returned HTTP {r.status_code}"
            self._session_failed(reason)
            raise InstagramSessionRejected(reason)
        if r.status_code != 200:
            raise RuntimeError(f"reels_media HTTP {r.status_code}")
        self._session_ok()
        try:
            data = r.json()
        except ValueError as e:
            raise RuntimeError(f"reels_media 返回非 JSON: {e}") from e

        reels = data.get("reels") or {}
        reel = reels.get(uid) or (list(reels.values())[0] if reels else {})
        out: list[dict] = []
        for it in (reel.get("items") or []):
            sid = str(it.get("pk") or it.get("id") or "")
            if not sid:
                continue
            out.append({
                "id": sid,
                "url": STORY_URL.format(account=account),
                "timestamp": int(it.get("taken_at") or 0),
                "title": "",
                "kind": "story",
                "media": _extract_media(it),
                "expiring_at": reel.get("expiring_at", 0),
            })
        log.debug("[instagram] Story 接口取得 @%s 的 %s 条", account, len(out))
        return out

    def _ssr_feed_entries(self, account: str) -> list[dict]:
        """无登录态时的公开主页 HTML SSR 发现源（仅限公开 Feed，不含 Story）。"""
        from src.social.ig_safety import get_guard

        guard = get_guard()
        guard.check(self._config, what="anonymous SSR feed")
        url = USER_URL.format(account=account)
        headers = {
            "Accept": (
                "text/html,application/xhtml+xml,application/xml;q=0.9,"
                "image/avif,image/webp,image/apng,*/*;q=0.8"
            ),
            "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "Upgrade-Insecure-Requests": "1",
        }
        timeout = getattr(self._dl, "timeout", 20) or 20
        try:
            r = self._session.get(url, headers=headers, timeout=timeout)
        except (httpx.HTTPError, OSError) as exc:
            guard.record_ssr_outcome("error")
            raise InstagramDiscoveryUnavailable(
                "未配置有效登录态；匿名主页发现源网络异常，未进行 Feed 检查"
            ) from exc

        if r.status_code == 429:
            guard.record_ssr_outcome("rate_limit")
            guard.record_failure(self._config, 429, has_session=False)
            raise InstagramDiscoveryUnavailable(
                "未配置有效登录态；匿名主页发现源被限流 (HTTP 429)，已自动退避"
            )
        if r.status_code != 200:
            guard.record_ssr_outcome("error")
            raise InstagramDiscoveryUnavailable(
                f"未配置有效登录态；匿名主页发现源暂不可用 (HTTP {r.status_code})"
            )
        if "/accounts/login" in str(getattr(r, "url", "")):
            guard.record_ssr_outcome("shell")
            raise InstagramDiscoveryUnavailable(
                "未配置有效登录态；匿名主页触发登录墙，未进行 Feed 检查"
            )

        entries = _extract_ssr_entries_from_html(getattr(r, "text", "") or "")
        if not entries:
            guard.record_ssr_outcome("shell")
            raise InstagramDiscoveryUnavailable(
                "未配置有效登录态；匿名主页发现源暂不可用，未进行 Feed 检查"
            )
        guard.record_ssr_outcome("ok")
        log.debug("[instagram] 匿名 SSR 发现 @%s 的 %s 条公开帖子", account, len(entries))
        return entries

    def _list_feed_entries(self, account: str) -> list[dict]:
        """双模式 Feed 发现：有登录态走官方 API，无登录态退化为公开主页 SSR。

        - 若已有 Cookies：严格只走 ``i.instagram.com`` 登录态 Feed API，绝不静默
          降级为匿名请求，以免掩盖会话失效告警。
        - 若无 Cookies：可通过 ``platforms.instagram.anonymous_ssr_enabled`` 控制
          是否启用匿名 HTML SSR 发现（默认开启）。遇到壳页/登录墙/429 时抛出
          ``InstagramDiscoveryUnavailable``，绝不误判为“无新帖”。
        """
        self._warm_session()
        if self.has_cookies:
            return self._api_feed_entries(account)
        if self.cfg.get("anonymous_ssr_enabled", True) is False:
            raise InstagramDiscoveryUnavailable(
                "未配置有效登录态；匿名主页发现源暂不可用，未进行 Feed 检查")
        return self._ssr_feed_entries(account)

    def _web_profile_entries(self, account: str) -> list[dict]:
        from src.social.ig_safety import get_guard
        self._warm_session()
        get_guard().check(self._config, what="web_profile_info")
        hdrs = {"Referer": USER_URL.format(account=account), "X-IG-App-ID": _IG_APP_ID}
        r = self._session.get(WEB_PROFILE.format(account=account),
                              headers=hdrs, timeout=self._dl.timeout)
        if r.status_code in (401, 403):
            self._hint_login_once()
            self._session_failed(f"web_profile_info 返回 HTTP {r.status_code}")
            raise RuntimeError(f"web_profile_info HTTP {r.status_code}（登录态被拒）")
        if r.status_code == 429:
            # 该接口对部分 IP 恒 429，与登录态无关 —— 不判失效，交给上层换后端
            raise RuntimeError("web_profile_info HTTP 429（接口限流，非登录态问题）")
        if r.status_code == 200:
            self._session_ok()
        if r.status_code != 200:
            raise RuntimeError(f"web_profile_info HTTP {r.status_code}")
        data = r.json()
        edges = (((data.get("data") or {}).get("user") or {})
                 .get("edge_owner_to_timeline_media") or {}).get("edges") or []
        out = []
        for edge in edges:
            node = edge.get("node") or {}
            code = node.get("shortcode")
            if not code:
                continue
            caption = ""
            cap_edges = ((node.get("edge_media_to_caption") or {}).get("edges") or [])
            if cap_edges:
                caption = (cap_edges[0].get("node") or {}).get("text", "")
            typename = node.get("__typename", "")
            kind = ("carousel" if typename == "GraphSidecar"
                    else "reel" if node.get("is_video") else "post")
            out.append({
                "id": code,
                "url": POST_URL.format(shortcode=code),
                "timestamp": node.get("taken_at_timestamp") or 0,
                "title": caption,
                "kind": kind,
            })
        log.debug("[instagram] web_profile_info 列出 @%s 的 %s 条帖子",
                  account, len(out))
        return out

    def _fetch_public_embed_for_feed(self, account: str, item_id: str, url: str) -> Post | None:
        """为缺少直链媒体的 Feed 帖子执行一次匿名公开 Embed 补全。"""
        if self.cfg.get("public_embed_enabled", True) is False:
            return None
        try:
            from src.social.instagram_embed import fetch_public_post

            public_embed_post = fetch_public_post(
                url,
                proxy=self._proxy,
                timeout=self.cfg.get("public_embed_timeout_seconds", 25),
                max_media=self.cfg.get("public_embed_max_media", 20),
            )
            log.info(
                "[instagram] 公开 Embed 补全 @%s/%s | 媒体 %s 条",
                account,
                item_id,
                len(public_embed_post.media),
            )
            return public_embed_post
        except Exception as ex:
            log.debug(
                "[instagram] 公开 Embed 补全失败 %s: %s",
                item_id,
                str(ex).replace("\n", " ")[:160],
            )
            return None

    def _build_feed_post(self, account: str, entry: dict) -> Post | None:
        item_id = entry["id"]
        post_id = f"instagram_{item_id}"
        url = entry["url"]
        kind = entry.get("kind") or "post"
        self.mark_seen(post_id, account, kind)

        # 登录态 Feed API 已经给出正文、时间和媒体直链，不再对每条帖子
        # 重复发起 yt-dlp 解析；匿名 SSR 发现的图文/轮播优先走公开 Embed，
        # Reel 则直接走 yt-dlp 以拿到真实视频流。
        info: dict = {}
        public_embed_post: Post | None = None
        if not entry.get("media"):
            if not self.has_cookies and kind != "reel":
                public_embed_post = self._fetch_public_embed_for_feed(account, item_id, url)
                if public_embed_post is None:
                    info = self._dl.extract_info(url, platform_cfg=self.ytdlp_config()) or {}
            else:
                info = self._dl.extract_info(url, platform_cfg=self.ytdlp_config()) or {}
                if not info:
                    public_embed_post = self._fetch_public_embed_for_feed(account, item_id, url)

        # 只推送本人发布的内容：作者可识别且不是被监控账号 → 跳过（转发/合拍等）
        uploader = str(
            info.get("uploader_id")
            or info.get("channel")
            or ((public_embed_post.extra.get("username") if public_embed_post else ""))
            or ""
        ).lstrip("@").lower()
        if uploader and uploader != account.lower():
            log.info("[instagram] 跳过非本人内容 %s（作者 @%s）", item_id, uploader)
            self._store.mark_sent("instagram", post_id, account, kind)
            return None

        text = (info.get("description") or info.get("title")
                or (public_embed_post.text if public_embed_post else "")
                or entry.get("title") or "")
        ts = info.get("timestamp") or entry.get("timestamp") or 0
        if not ts and public_embed_post and public_embed_post.timestamp:
            ts_clean = public_embed_post.timestamp.strip()
            if ts_clean.endswith(" JST"):
                ts_clean = ts_clean[:-4].strip()
            try:
                ts = datetime.strptime(
                    ts_clean, "%Y-%m-%d %H:%M:%S"
                ).replace(tzinfo=_JST).timestamp()
            except ValueError:
                ts = 0
        if info.get("_type") == "playlist" and (info.get("playlist_count") or 0) > 1:
            kind = "carousel"

        log.info("[instagram] ⬇️ 开始下载 %s（%s）", item_id, kind)
        d = self.item_dir(account, item_id, kind)

        # Feed 接口已经给出媒体直链 → 直接下载，不必让 yt-dlp 再逐帖解析
        # （少一轮请求，对风控更友好，也避开了 yt-dlp 对 IG 已失效的问题）
        files = []
        direct = entry.get("media") or []
        if not direct and public_embed_post:
            direct = [
                {"type": m.type, "url": m.url}
                for m in public_embed_post.media
                if m.url
            ]
        if direct:
            tasks = []
            for i, m in enumerate(direct, 1):
                ext = ".mp4" if m["type"] == "video" else ".jpg"
                tasks.append((m["url"], os.path.join(d, f"{item_id}_{i}{ext}")))
            files = self._dl.download_many(
                tasks, referer="https://www.instagram.com/")
            if files:
                log.info("[instagram] 直链下载 %s/%s 个媒体", len(files), len(tasks))

        if not files:
            files = self._dl.download_via_ytdlp(
                url, d, platform_cfg=self.ytdlp_config(),
                outtmpl=f"{item_id}_%(playlist_index|1)s.%(ext)s",
            )
        if not files:
            # Instagram 帖子必然带媒体 —— 一个都没下到就跳过本条（未标记 sent），
            # 下轮自动重试，避免推送出「媒体数量：0」的空消息
            self._hint_login_once()
            raise RuntimeError(f"{item_id} 未下载到任何媒体（通常是缺少登录态），本条稍后重试")

        return Post(
            platform="instagram",
            post_id=post_id,
            author=self.display_name(account),
            text=str(text).strip(),
            media=self.build_media_items(files),
            timestamp=(datetime.fromtimestamp(float(ts), tz=_JST)
                       .strftime("%Y-%m-%d %H:%M:%S JST") if ts else ""),
            extra={"account": account, "kind": kind, "url": url,
                   "item_id": item_id},
        )

    def _fetch_posts(self, account: str) -> list[Post]:
        """[兼容] scripts/integration_test.py 使用的旧方法名，等价于 _fetch_feed()。"""
        self._warm_session()
        return self._fetch_feed(account)

    # ── Story ────────────────────────────────────────────

    def _fetch_stories(self, account: str) -> list[Post]:
        """Story 24 小时过期，因此每轮都全量列出、靠 SQLite 去重。

        优先走登录态 API（yt-dlp 的 story extractor 已失效，实测恒返回 0 条）。
        """
        self._warm_session()   # 幂等；直接调用本方法时也能带上登录态
        entries: list[dict] = []
        has_session = bool(self._session.cookies.get("sessionid")
                           or self.cfg.get("cookies_file")
                           or self.cfg.get("cookies_from_browser"))
        if has_session:
            from src.social.ig_safety import Blocked
            try:
                entries = self._api_story_entries(account)
            except Blocked:
                raise
            except InstagramSessionRejected as e:
                log.warning(
                    "[instagram] @%s Story 未检查：登录态已失效或被拒绝（%s）。"
                    "请在后台重新导出 cookies。", account, e)
                raise
            except Exception as e:
                log.warning(
                    "[instagram] @%s Story 检查失败：暂时无法判断是否有 Story，"
                    "将按计划重试（%s）", account,
                    str(e).replace("\n", " ")[:160])
                raise
        else:
            self._hint_login_once()
            log.warning("[instagram] @%s Story 未检查：未配置登录态。", account)
            return []
        if not entries:
            log.debug("[instagram] @%s 当前没有 Story（登录态有效，Story API 返回空列表）",
                      account)
            return []

        # 这里拿到的是 API 当前仍可见的 Story 列表，不等于「待推送的新内容」。
        # Story 在 24 小时内会被每轮重复返回，先记录扫描数，再单独统计去重结果，
        # 避免日志让人误以为每次「发现」都会再次推送。
        scan_count = len(entries)
        ids = [
            f"instagram_story_{e.get('id')}"
            for e in entries
            if e.get("id") is not None
        ]
        # ⚠️ Story **不做** first_run_skip。
        # bootstrap 的做法是「只标记已发送、不下载」，对 Feed 没问题（帖子长期存在，
        # 以后随时能补），但 Story **24 小时就过期**——跳过一次就等于永久丢失，
        # 而这恰恰是监控 Story 的全部意义。当前在线的 Story 至多几条，不会刷屏。
        if self.cfg.get("story_first_run_skip", False):
            if self._bootstrap_guard(account, ids, kind="story"):
                log.info(
                    "[instagram] @%s Story 首次监控守卫 | 扫描 %s | 已记录 %s | 推送 0",
                    account, scan_count, len(ids),
                )
                return []

        pending_entries: list[dict] = []
        dedup_count = 0
        invalid_count = 0
        for entry in entries:
            item_id = str(entry.get("id") or "")
            if not item_id:
                invalid_count += 1
                continue
            post_id = f"instagram_story_{item_id}"
            if self.is_sent(post_id):
                dedup_count += 1
            else:
                pending_entries.append(entry)

        pending_count = len(pending_entries)
        if not pending_entries:
            log.info(
                "[instagram] @%s Story 扫描完成 | API返回 %s | 已推送/去重 %s | "
                "待处理 0 | 不进入推送",
                account, scan_count, dedup_count,
            )
            if invalid_count:
                log.warning("[instagram] @%s Story 有 %s 条缺少媒体 ID，已跳过", account, invalid_count)
            return []

        log.info(
            "[instagram] @%s Story 扫描完成 | API返回 %s | 已推送/去重 %s | "
            "待处理 %s%s",
            account, scan_count, dedup_count, pending_count,
            f" | 无效 {invalid_count}" if invalid_count else "",
        )

        out: list[Post] = []
        processed_count = 0
        downloaded_count = 0
        failed_count = invalid_count
        for e in pending_entries:
            processed_count += 1
            item_id = str(e.get("id") or "")
            post_id = f"instagram_story_{item_id}"
            self.mark_seen(post_id, account, "story")
            url = (e.get("url") or e.get("webpage_url")
                   or STORY_URL.format(account=account))
            try:
                log.info("[instagram] ⬇️ 开始下载 Story %s", item_id)
                d = self.item_dir(account, item_id, "story")
                # Story 接口已给出直链 → 直接下，省掉 yt-dlp 的重复解析
                files = []
                direct = e.get("media") or []
                if direct:
                    tasks = []
                    for i, m in enumerate(direct, 1):
                        ext = ".mp4" if m["type"] == "video" else ".jpg"
                        tasks.append((m["url"],
                                      os.path.join(d, f"{item_id}_{i}{ext}")))
                    files = self._dl.download_many(
                        tasks, referer="https://www.instagram.com/")
                if not files:
                    files = self._dl.download_via_ytdlp(
                        url, d, platform_cfg=self.ytdlp_config(),
                        outtmpl=f"{item_id}.%(ext)s",
                    )
                if not files:
                    # Story 必然是图片或视频 —— 没下到就跳过，下轮重试
                    raise RuntimeError("Story 媒体下载失败")
                downloaded_count += 1
                ts = e.get("timestamp") or 0
                out.append(Post(
                    platform="instagram",
                    post_id=post_id,
                    author=self.display_name(account),
                    text=str(e.get("description") or e.get("title") or "").strip(),
                    media=self.build_media_items(files),
                    timestamp=(datetime.fromtimestamp(float(ts), tz=_JST)
                               .strftime("%Y-%m-%d %H:%M:%S JST") if ts
                               else time.strftime("%Y-%m-%d %H:%M:%S")),
                    extra={"account": account, "kind": "story",
                           "url": STORY_URL.format(account=account),
                           "item_id": item_id},
                ))
            except Exception as ex:
                failed_count += 1
                log.warning("[instagram] Story %s 处理失败: %s", item_id, ex)
            if len(out) >= self.max_items_per_poll:
                break

        deferred_count = max(0, pending_count - processed_count)
        log.info(
            "[instagram] @%s Story 处理完成 | 待处理 %s | 下载成功 %s | "
            "处理失败 %s | 待转发 %s | 延后 %s",
            account, pending_count, downloaded_count, failed_count,
            len(out), deferred_count,
        )
        return out


def _best_image(node: dict) -> str:
    """取最大尺寸的原图。"""
    cands = ((node.get("image_versions2") or {}).get("candidates") or [])
    best, area = "", -1
    for c in cands:
        a = int(c.get("width") or 0) * int(c.get("height") or 0)
        if c.get("url") and a > area:
            best, area = c["url"], a
    return best


def _best_video(node: dict) -> str:
    """取最高码率/尺寸的视频。"""
    vs = node.get("video_versions") or []
    best, area = "", -1
    for v in vs:
        a = int(v.get("width") or 0) * int(v.get("height") or 0)
        if v.get("url") and a > area:
            best, area = v["url"], a
    return best


def _extract_media(item: dict) -> list[dict]:
    """从 Feed API 的一条 item 里取出全部媒体直链。

    media_type: 1=图片 2=视频/Reel 8=轮播（carousel_media 里逐条再判断）
    """
    out: list[dict] = []

    def _one(node: dict):
        mt = int(node.get("media_type") or 1)
        if mt == 2:
            u = _best_video(node)
            if u:
                out.append({"type": "video", "url": u})
                return
        u = _best_image(node)
        if u:
            out.append({"type": "image", "url": u})

    if int(item.get("media_type") or 1) == 8:
        for sub in (item.get("carousel_media") or []):
            _one(sub)
    else:
        _one(item)
    return out


def _cookies_from_browser(browser: str) -> dict:
    """借用 yt-dlp 的浏览器 cookie 提取能力，取出 instagram.com 的 cookie。

    这样 config 里的 `cookies_from_browser` 一处配置即可同时作用于
    yt-dlp 通道与 requests 通道，用户无需在本程序做任何登录操作。
    """
    try:
        from yt_dlp.cookies import extract_cookies_from_browser
    except Exception as e:
        log.debug("[instagram] 无法读取浏览器 cookie（yt-dlp 不可用）: %s", e)
        return {}
    try:
        jar = extract_cookies_from_browser(browser.lower())
    except Exception as e:
        log.warning("[instagram] 读取 %s 浏览器 cookie 失败: %s",
                    browser, str(e)[:160])
        return {}
    out = {}
    for c in jar:
        if "instagram.com" in (c.domain or ""):
            out[c.name] = c.value
    return out


def _load_cookie_header(cookies_file: str) -> str:
    """把 Netscape cookies.txt 转成 Cookie 请求头（供 web API 兜底使用）。"""
    if not cookies_file or not os.path.exists(cookies_file):
        return ""
    pairs = []
    try:
        with open(cookies_file, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if line.startswith("#HttpOnly_"):
                    line = line[len("#HttpOnly_"):]
                elif not line or line.startswith("#"):
                    continue
                parts = line.split("\t")
                if len(parts) >= 7 and "instagram" in parts[0]:
                    pairs.append(f"{parts[5]}={parts[6]}")
    except OSError:
        return ""
    return "; ".join(pairs)
