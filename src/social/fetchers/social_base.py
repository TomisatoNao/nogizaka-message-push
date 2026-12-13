"""
fetchers/social_base.py — 社交平台 fetcher 公共基类

在既有 BaseFetcher 之上补充社交平台共性能力（纯新增，不改动 BaseFetcher）：

  * 账号列表 / 展示名读取
  * 独立轮询间隔 —— 覆写 get_interval()，使用配置的固定间隔 + 轻微抖动，
    不套用 melink 的 Pareto 活跃度模型（社交平台需求是「X 60秒」这类确定值）
  * SQLite 去重 —— fetch 阶段就跳过已推送项，避免重复下载媒体
  * 首次运行只记录不推送（first_run_skip），避免历史内容刷屏
  * 统一媒体落地目录与 MediaItem 构造
  * mark_synced() —— 成功推送后写入 SQLite

子类只需实现 _fetch_account(account) 返回该账号的新 Post 列表。
"""

import logging
import os
import random
import time
from datetime import datetime, timezone

from src.social.fetchers.base import BaseFetcher
from src.monitor_schedule import JST, MonitorSchedule
from src.social.models import MediaItem, Post
from src.social.downloader import MediaDownloader, classify_media
from src.social.settings import platform_settings, social_settings
from src.social.store import SocialStore

log = logging.getLogger("collink")

class SocialFetcher(BaseFetcher):
    """社交平台 fetcher 基类。"""

    #: 子类可声明本平台支持的内容形态（仅用于日志）
    kinds: tuple[str, ...] = ("post",)

    def __init__(self, config: dict,
                 store: SocialStore | None = None,
                 downloader: MediaDownloader | None = None):
        super().__init__(config)
        # store / downloader 由 SyncManager 注入并全平台共用；
        # 缺省时自行创建，保证单独实例化也能工作（便于脚本与测试）
        self._store = store or SocialStore()
        self._dl = downloader or MediaDownloader(config)

    # ── 配置 ─────────────────────────────────────────────

    @property
    def cfg(self) -> dict:
        """当前平台配置（每次读取，配置热更新即时生效）。"""
        return platform_settings(self._config, self.platform_name)

    def ytdlp_config(self) -> dict:
        """返回带平台标识的 yt-dlp 配置副本。

        下载器需要知道 cookies 属于哪个平台，避免把 Instagram 会话误
        注入 TikTok/X 请求；使用副本也不会污染热重载配置。
        """
        cfg = dict(self.cfg)
        cfg["_platform"] = self.platform_name
        return cfg

    @property
    def is_enabled(self) -> bool:
        return bool(self.cfg.get("enabled"))

    @property
    def member_social_keys(self) -> tuple[str, ...]:
        """TikTok Live 与短视频共用成员身份，同时兼容旧的 Live 绑定。"""
        if self.platform_name == "tiktok_live":
            return ("tiktok", "tiktok_live")
        if self.platform_name == "showroom":
            return ("showroom", "live")
        return (self.platform_name,)

    def _member_accounts(self, member: dict) -> list[str]:
        social = member.get("social", {})
        if not isinstance(social, dict):
            return []
        accounts = []
        for key in self.member_social_keys:
            raw = social.get(key) or []
            if isinstance(raw, str):
                values = [raw]
            elif isinstance(raw, list):
                values = raw
            else:
                continue
            for value in values:
                account = str(value).strip().lstrip("@").strip()
                if account and account not in accounts:
                    accounts.append(account)
        return accounts

    @property
    def accounts(self) -> list[str]:
        """监控账号列表（结合全局平台配置与成员绑定配置，统一去掉前导 @）。"""
        accounts_set: list[str] = []
        raw = self.cfg.get("accounts") or []
        for a in raw:
            s = str(a).strip().lstrip("@").strip()
            if s and s not in accounts_set:
                accounts_set.append(s)

        # 自动聚合 monitor 列表中的成员社交账号绑定
        for m in self._config.get("monitor", []):
            for account in self._member_accounts(m):
                if account not in accounts_set:
                    accounts_set.append(account)
        return accounts_set

    def member_name(self, account: str) -> str | None:
        """根据社媒账号反查其归属的 monitor 成员名。若为公共账号则返回 None。"""
        acc_clean = account.strip().lstrip("@").strip()
        for m in self._config.get("monitor", []):
            if acc_clean in self._member_accounts(m):
                return m.get("name") or acc_clean
        return None

    def display_name(self, account: str) -> str:
        names = self.cfg.get("display_names") or {}
        if account in names:
            return names[account]
        if f"@{account}" in names:
            return names[f"@{account}"]

        # 检查是否绑定了 monitor 成员名称
        m_name = self.member_name(account)
        if m_name and m_name != account:
            return f"{m_name} ({account})"

        return account

    @property
    def media_root(self) -> str:
        return self.cfg.get("download_dir") or os.path.join(
            "messages", f"{self.platform_name}_media")

    @property
    def max_items_per_poll(self) -> int:
        return max(1, int(self.cfg.get("max_items_per_poll", 5)))

    def get_interval(self) -> int:
        """计算下一次轮询的等待时间。

        两种配置形态：

          1. `interval_range_seconds: [1800, 3600]` —— **每轮在区间内重新随机取值**。
             推荐给 Instagram 这类风控敏感的平台：固定间隔（哪怕带小抖动）在
             服务端看来依然是规律性访问，而真人的间隔是散乱的。
          2. `interval_seconds` + 抖动系数 —— 原有形态，其它平台继续用。

        夜间可分别用 `night_interval_range_seconds` / `night_interval_seconds`。
        """
        cfg = self.cfg
        now = datetime.now(timezone.utc)
        schedule = MonitorSchedule.from_config(self._config)
        is_night = schedule.interval_phase(now) == "night"

        # 形态 1：区间随机（优先）
        rng = (cfg.get("night_interval_range_seconds") if is_night else None) \
            or cfg.get("interval_range_seconds")
        if isinstance(rng, (list, tuple)) and len(rng) == 2:
            try:
                lo, hi = int(rng[0]), int(rng[1])
                if lo > hi:
                    lo, hi = hi, lo
                if lo > 0:
                    return max(5, random.randint(lo, hi))  # nosec B311
            except (TypeError, ValueError):
                pass

        # 形态 2：基准值 + 抖动
        base = int(cfg.get("interval_seconds", 60) or 60)
        night = int(cfg.get("night_interval_seconds", 0) or 0)
        if night > 0 and is_night:
            base = night
        jmin = float(cfg.get("interval_jitter_min", 0.9) or 0.9)
        jmax = float(cfg.get("interval_jitter_max", 1.1) or 1.1)
        if jmax < jmin:
            jmin, jmax = jmax, jmin
        return max(5, int(base * random.uniform(jmin, jmax)))  # nosec B311

    # ── 去重 ─────────────────────────────────────────────

    def is_sent(self, item_id: str) -> bool:
        return self._store.is_sent(self.platform_name, item_id)

    def mark_seen(self, item_id: str, account: str = "", kind: str = "") -> None:
        self._store.mark_seen(self.platform_name, item_id, account, kind)

    def mark_synced(self, synced_posts: list[Post]) -> None:
        """成功推送后写入 SQLite —— 失败项不打标，下轮自动重试。"""
        for p in synced_posts:
            if p.platform != self.platform_name:
                continue
            self._store.mark_sent(
                self.platform_name, p.post_id,
                account=p.extra.get("account", ""),
                kind=p.extra.get("kind", ""),
            )

    def _touch_polled_if_bootstrapped(self, account: str, kind: str = "") -> None:
        if (
            hasattr(self._store, "is_bootstrapped")
            and hasattr(self._store, "touch_polled")
            and self._store.is_bootstrapped(self.platform_name, account, kind)
        ):
            self._store.touch_polled(self.platform_name, account, kind)

    def _bootstrap_guard(self, account: str, ids: list[str], kind: str = "") -> bool:
        """首次运行及长期停机重开基点守卫。

        返回 True 表示「本次只记录不推送」—— 把当前全部已存在内容标记为已发送：
          1. 账号首次纳入监控时；
          2. 账号停机/断更超过 ``resume_skip_after_hours`` 小时后重新开启时。
        """
        if not self.cfg.get("first_run_skip", True):
            return False
        if not self._store.is_bootstrapped(self.platform_name, account, kind):
            for i in ids:
                self._store.mark_sent(self.platform_name, i, account, kind)
            self._store.mark_bootstrapped(self.platform_name, account, kind)
            log.info("[%s] 🆕 首次监控 %s%s，已记录 %s 条现有内容（不推送）",
                     self.platform_name, account,
                     f"/{kind}" if kind else "", len(ids))
            return True

        scfg = social_settings(self._config)
        raw_resume = self.cfg.get("resume_skip_after_hours")
        if raw_resume is None:
            raw_resume = scfg.get("resume_skip_after_hours", 24)
        try:
            resume_hours = float(raw_resume)
        except (TypeError, ValueError):
            resume_hours = 24.0

        last_polled = (
            self._store.get_last_polled_time(self.platform_name, account, kind)
            if hasattr(self._store, "get_last_polled_time")
            else 0.0
        )
        now = time.time()
        if resume_hours > 0 and last_polled > 0 and (now - last_polled) >= resume_hours * 3600.0:
            unsent_count = sum(1 for item_id in ids if not self.is_sent(item_id))
            for i in ids:
                self._store.mark_sent(self.platform_name, i, account, kind)
            self._store.mark_bootstrapped(self.platform_name, account, kind)
            gap_hours = (now - last_polled) / 3600.0
            log.info(
                "[%s] 🔄 @%s%s 距上次巡查已间隔 %.1f 小时（阈值 %.0fh），"
                "已静默重建基点并跳过 %s 条积压内容",
                self.platform_name,
                account,
                f"/{kind}" if kind else "",
                gap_hours,
                resume_hours,
                unsent_count,
            )
            return True

        if hasattr(self._store, "touch_polled"):
            self._store.touch_polled(self.platform_name, account, kind, now=now)
        return False

    def _filter_stale_posts(
        self,
        items: list,
        account: str,
        *,
        id_fn,
        ts_fn,
        kind: str = "",
    ) -> list:
        """丢弃并静默标记超过 ``max_post_age_hours`` 小时的历史动态（ts<=0 不截断）。"""
        scfg = social_settings(self._config)
        raw_age = self.cfg.get("max_post_age_hours")
        if raw_age is None:
            raw_age = scfg.get("max_post_age_hours", 48)
        try:
            max_age_hours = float(raw_age)
        except (TypeError, ValueError):
            max_age_hours = 48.0
        if max_age_hours <= 0:
            return items

        cutoff = time.time() - max_age_hours * 3600.0
        kept: list = []
        dropped = 0
        for item in items:
            try:
                ts = float(ts_fn(item) or 0)
            except (TypeError, ValueError):
                ts = 0.0
            if ts > 0 and ts < cutoff:
                self._store.mark_sent(self.platform_name, id_fn(item), account, kind)
                dropped += 1
            else:
                kept.append(item)

        if dropped:
            log.info(
                "[%s] ⏭️ @%s%s 跳过 %s 条超过 %.0fh 的过期历史内容（不推送）",
                self.platform_name,
                account,
                f"/{kind}" if kind else "",
                dropped,
                max_age_hours,
            )
        return kept

    def _filter_before_bootstrap(self, items: list[dict], account: str,
                                  kind: str = "", ts_key: str = "timestamp") -> list[dict]:
        """过滤掉时间早于首次监控时刻的内容。

        TikTok embed 接口返回的内容列表不稳定（每次 ~10 条，但集合可能不同），
        导致 bootstrap 时看到的只是子集，后续轮次会冒出未标记过的老视频。
        本方法利用 bootstrap 时间戳做一刀切：比首次监控还早的内容直接丢弃。
        """
        boot_time = self._store.get_bootstrap_time(
            self.platform_name, account, kind)
        if not boot_time:
            return items
        kept = [i for i in items if i.get(ts_key, 0) >= boot_time]
        dropped = len(items) - len(kept)
        if dropped:
            log.debug("[%s] @%s 丢弃 %s 条 bootstrap 前的内容（时间戳 < %s）",
                      self.platform_name, account, dropped,
                      datetime.fromtimestamp(boot_time, tz=JST).strftime("%Y-%m-%d %H:%M JST"))
        return kept

    # ── 媒体 ─────────────────────────────────────────────

    def item_dir(self, account: str, item_id: str, kind: str = "") -> str:
        """单条内容的媒体目录：{download_dir}/{account}/{kind_}{item_id}/"""
        from src.social.live_recorder import safe_name
        sub = f"{kind}_{item_id}" if kind and kind not in ("post", "feed") else str(item_id)
        d = os.path.join(self.media_root, safe_name(account), safe_name(sub))
        os.makedirs(d, exist_ok=True)
        return d

    @staticmethod
    def build_media_items(files: list[str], urls: list[str] | None = None,
                          alt_texts: list[str] | None = None) -> list[MediaItem]:
        """本地文件列表 → MediaItem 列表（类型按扩展名判定）。"""
        items: list[MediaItem] = []
        for i, fp in enumerate(files):
            if not fp or not os.path.exists(fp):
                continue
            items.append(MediaItem(
                type=classify_media(fp),
                url=(urls[i] if urls and i < len(urls) else ""),
                local_path=os.path.abspath(fp),
                alt_text=(alt_texts[i] if alt_texts and i < len(alt_texts) else ""),
            ))
        return items

    def fetch(self) -> list[Post]:
        """多线程并发遍历所有账号；单账号异常被隔离，不影响其它账号。"""
        posts: list[Post] = []
        accounts = self.accounts
        if not accounts:
            log.debug("[%s] 未配置监控账号，跳过", self.platform_name)
            return posts

        def _check_one(account: str) -> list[Post]:
            log.debug("[%s] 🔎 开始检查账号 @%s", self.platform_name, account)
            try:
                got = self._fetch_account(account)
            except Exception as e:
                log.warning("[%s] @%s 检查失败: %s", self.platform_name, account,
                            str(e).replace("\n", " ")[:200])
                return []
            if got:
                m_name = self.member_name(account)
                for p in got:
                    if m_name:
                        p.extra["member_name"] = m_name
                    p.extra["account"] = account
                log.info("[%s] 🆕 @%s 发现 %s 条新内容",
                         self.platform_name, account, len(got))
                return got
            else:
                log.debug("[%s] ✅ @%s 无新内容", self.platform_name, account)
                return []

        if len(accounts) == 1:
            return _check_one(accounts[0])

        import concurrent.futures
        max_workers = min(len(accounts), 8)
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_acc = {executor.submit(_check_one, acc): acc for acc in accounts}
            for fut in concurrent.futures.as_completed(future_to_acc):
                try:
                    res = fut.result()
                    if res:
                        posts.extend(res)
                except Exception as e:
                    acc = future_to_acc[fut]
                    log.warning("[%s] @%s 线程异常: %s", self.platform_name, acc, e)

        return posts

    def _fetch_account(self, account: str) -> list[Post]:
        raise NotImplementedError

    # ── 向后兼容别名 ─────────────────────────────────────
    # scripts/integration_test.py 是按早期 X/IG/TikTok fetcher 的内部命名写的
    # （user_ids / usernames / _fetch_user）。保留这些别名让它继续可用，
    # 新代码请直接用 accounts / _fetch_account。

    @property
    def usernames(self) -> list[str]:
        """[兼容] 等价于 accounts。"""
        return self.accounts

    @property
    def user_ids(self) -> list[str]:
        """[兼容] 等价于 accounts。"""
        return self.accounts

    def _fetch_user(self, account: str) -> list[Post]:
        """[兼容] 等价于 _fetch_account()。"""
        return self._fetch_account(account)
