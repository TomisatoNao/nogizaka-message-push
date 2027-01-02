"""历史消息回填归档：从指定日期开始分页拉取全部历史消息并归档。

主程序的实时归档只覆盖启用之后的新消息；这个工具补齐历史，
并会重试之前媒体下载失败（_download_failed）的消息。

用法:
    python tools/backfill_archive.py                          # 回填所有监控成员（断点续传）
    python tools/backfill_archive.py "冨里 奈央"               # 只回填指定成员（名字或 id 均可，可多个）
    python tools/backfill_archive.py "佐藤 優羽" --reset       # 重置断点，从最早期全量回填（换号后推荐）
    python tools/backfill_archive.py --from 2023-01-01        # 指定起始日期（默认 2013-01-01）
    python tools/backfill_archive.py --force                  # 跳过"主程序正在运行"检查（不建议）

说明:
    - ⚠️ 请先停止主程序：两个进程同时刷新同一账号的 Token 会让先刷的那个凭证作废。
      工具会自动检测主程序是否在跑（探测网页管理端端口），在跑就拒绝启动。
    - 复用项目的账号池与凭证（web / mobile 都支持），与主程序同一套续期逻辑。
    - 断点续传：进度存 data/archive_progress.json，中断后重跑从上次位置继续。
    - 已归档的消息自动跳过（除非其媒体下载失败）。
    - 成员串行处理，避免同账号并发请求；媒体下载内部限流 3 并发。
    - 可与主程序同时运行（写入按月加锁 + 原子替换），但为减小 API 压力，
      建议在主程序休眠时段或停机时执行。
"""
import asyncio
import json
import os
import sys
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import httpx

import src.config.config as cfg
from src.config.credentials import (
    load_all_accounts,
    proactive_refresh_if_expiring,
    validate_account_cred,
)
from src import archive, tagger
from src.logger import init_loggers, log_all
from src.member_directory import api_base, build_headers

PROGRESS_PATH = Path(cfg.TIME_RECORD_DIR).parent / "archive_progress.json"
PAGE_COUNT = 200
EMPTY_PAGES_TO_STOP = 3
DEFAULT_START = "2017-08-01T00:00:00Z"

# 坂道各团体官方 App Message 服务最早开通日期（各团 App 诞生首日）
APP_LAUNCH_DATES = {
    "nogizaka": "2017-08-02T00:00:00Z",
    "sakurazaka": "2017-08-02T00:00:00Z",
    "hinatazaka": "2019-04-10T00:00:00Z",
}

# 特定成员/期别正式开通 Message 服务的起始日（杜绝从远古日期无效空转）
MEMBER_LAUNCH_DATES = {
    # 乃木坂46 5期生 (2022-10-03 开通)
    "冨里 奈央": "2022-10-03T00:00:00Z",
    "井上 和": "2022-10-03T00:00:00Z",
    "一ノ瀬 美空": "2022-10-03T00:00:00Z",
    "菅原 咲月": "2022-10-03T00:00:00Z",
    "小川 彩": "2022-10-03T00:00:00Z",
    "奥田 いろは": "2022-10-03T00:00:00Z",
    "中西 アルノ": "2022-10-03T00:00:00Z",
    "五百城 茉央": "2022-10-03T00:00:00Z",
    "池田 瑛紗": "2022-10-03T00:00:00Z",
    "岡本 姫奈": "2022-10-03T00:00:00Z",
    "川﨑 桜": "2022-10-03T00:00:00Z",

    # 樱坂46 3期生 (2023-03-01 开通)
    "的野 美青": "2023-03-01T00:00:00Z",
    "小島 凪紗": "2023-03-01T00:00:00Z",
    "中嶋 優月": "2023-03-01T00:00:00Z",
    "小田倉 麗奈": "2023-03-01T00:00:00Z",
    "谷口 愛季": "2023-03-01T00:00:00Z",
    "村山 美羽": "2023-03-01T00:00:00Z",
    "村井 優": "2023-03-01T00:00:00Z",
    "山下 瞳月": "2023-03-01T00:00:00Z",
    "遠藤 理子": "2023-03-01T00:00:00Z",
    "向井 純葉": "2023-03-01T00:00:00Z",
    "石森 璃花": "2023-03-01T00:00:00Z",

    # 日向坂46 4期生 (2023-03-01 开通)
    "正源司 陽子": "2023-03-01T00:00:00Z",
    "藤嶌 果歩": "2023-03-01T00:00:00Z",
    "宮地 すみれ": "2023-03-01T00:00:00Z",
    "山下 葉留花": "2023-03-01T00:00:00Z",
    "清水 理央": "2023-03-01T00:00:00Z",
    "渡辺 莉奈": "2023-03-01T00:00:00Z",
    "平尾 帆夏": "2023-03-01T00:00:00Z",
    "石塚 瑶季": "2023-03-01T00:00:00Z",
    "平岡 海月": "2023-03-01T00:00:00Z",
    "竹内 希来里": "2023-03-01T00:00:00Z",
    "小西 夏菜実": "2023-03-01T00:00:00Z",
}


def get_member_earliest_date(member: dict) -> str:
    """获取该成员官方 Message 服务的最早开通起始时间戳（避免无意义的远古请求）。"""
    m_name = (member.get("m_name") or member.get("name") or "").strip()
    norm_name = m_name.replace(" ", "").replace("　", "").replace("_", "")
    for k, v in MEMBER_LAUNCH_DATES.items():
        if k == m_name or k.replace(" ", "").replace("　", "").replace("_", "") == norm_name:
            return v
    group = (member.get("group_type") or "").lower()
    return APP_LAUNCH_DATES.get(group, DEFAULT_START)


class AdaptivePacer:
    """自适应分页限速：顺畅时逐步提速，出错/被限流时指数退避。"""

    def __init__(self, base: float = 1.5, floor: float = 0.8, ceil: float = 90.0):
        self.delay = base
        self.floor = floor
        self.ceil = ceil

    def on_success(self) -> None:
        self.delay = max(self.floor, self.delay * 0.85)

    def on_error(self, rate_limited: bool = False) -> None:
        self.delay = min(self.ceil, max(self.delay, 1.5) * (3.0 if rate_limited else 2.0))

    async def wait(self) -> None:
        await asyncio.sleep(self.delay)


def main_program_running() -> bool:
    """探测主程序是否在跑（网页管理端端口被监听即视为在跑）。

    两个进程同时用同一账号刷新 Token 时，后刷的会让先刷的 Token 失效，
    导致主程序推送中断——这类事故靠人自觉很难避免，这里做成硬检查。
    """
    import socket
    if not getattr(cfg, "WEB_ADMIN_ENABLED", False):
        return False
    host = getattr(cfg, "WEB_ADMIN_HOST", "127.0.0.1")
    probe_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    try:
        with socket.create_connection((probe_host, int(cfg.WEB_ADMIN_PORT)), timeout=1.5):
            return True
    except OSError:
        return False


def _load_progress() -> dict:
    if PROGRESS_PATH.exists():
        try:
            return json.loads(PROGRESS_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    return {}


def _save_progress(progress: dict) -> None:
    PROGRESS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PROGRESS_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, PROGRESS_PATH)


async def backfill_member(client: httpx.AsyncClient, member: dict,
                          start_from: str, progress: dict,
                          reset_cursor: bool = False,
                          user_specified_start: bool = False) -> str:
    import time
    m_name = member["m_name"]
    account_id = member["account_id"]
    acc_cfg = cfg.ACCOUNTS.get(account_id, {})
    # 游标键名绑定账号 ID 与成员 ID，当用户为成员切换不同账号时自动互不干扰
    key = f"{account_id}_{member['group_type']}_{member['m_id']}"
    legacy_key = f"{member['group_type']}_{member['m_id']}"

    ok, reason = validate_account_cred(account_id)
    if not ok:
        print(f"  ✗ 跳过 {m_name}：账号 {account_id} 凭证不可用（{reason}）")
        return f"账号 {account_id} 凭证不可用：{reason}"

    archived_ids, failed_ids = archive.load_archived_ids(m_name)
    saved_cursor = None if reset_cursor else (progress.get(key) or progress.get(legacy_key))
    earliest_date = get_member_earliest_date(member)

    if user_specified_start:
        cursor = start_from
    elif reset_cursor:
        # 全量重置：使用该成员的智能起始日（如 5期生 2022-10-03），绝不盲目从远古年份重扫
        cursor = earliest_date
    else:
        # 增量断点续传：优先读取已存游标，未存时回退至智能起始日
        cursor = saved_cursor or earliest_date

    print(f"▸ {m_name}（账号 {account_id}）从 {cursor} 开始，已归档 {len(archived_ids)} 条"
          + (f"，待重试媒体 {len(failed_ids)} 条" if failed_ids else ""))

    base = acc_cfg.get("api_base") or api_base(account_id, acc_cfg)
    empty_pages = 0
    total_new = 0
    pacer = AdaptivePacer()

    # ── 1. 优先拉取新订阅成员过去 24 小时历史消息 (/past_messages) ──
    past_url = f"{base.rstrip('/')}/v2/groups/{member['m_id']}/past_messages"
    try:
        past_resp = await client.get(past_url, headers=build_headers(account_id, acc_cfg))
        if past_resp.status_code == 200:
            past_msgs = past_resp.json().get("messages", [])
            if past_msgs:
                past_new = await archive.archive_messages_batch(
                    member, past_msgs, archived_ids=archived_ids, failed_ids=failed_ids
                )
                if past_new:
                    print(f"  📥 [past_messages] 成功归档 {past_new} 条过去 24h 消息")
                    total_new += past_new
    except Exception as e:
        print(f"  ⚠️ 抓取 past_messages 失败: {e}")

    # ── 2. 分页回填时间线 (timeline) ──
    retries_net = 0
    retries_401 = 0
    retries_429 = 0
    MAX_RETRIES = 3
    last_token_check = 0.0
    zero_new_streak = 0
    task_error = ""

    while True:
        # Token 检查限频：每隔 5 分钟或首页检查一次，避免每页刷屏日志
        if time.time() - last_token_check > 300:
            await proactive_refresh_if_expiring(account_id, 0)
            last_token_check = time.time()

        url = (f"{base.rstrip('/')}/v2/groups/{member['m_id']}/timeline"
               f"?updated_from={quote(cursor)}&count={PAGE_COUNT}&order=asc")
        try:
            resp = await client.get(url, headers=build_headers(account_id, acc_cfg))
        except Exception as e:
            retries_net += 1
            pacer.on_error()
            if retries_net > MAX_RETRIES:
                task_error = f"连续网络请求失败达 {MAX_RETRIES} 次 ({type(e).__name__}: {e})"
                print(f"  ✗ 连续网络请求失败达 {MAX_RETRIES} 次 ({type(e).__name__}: {e})，跳过 {m_name}")
                break
            print(f"  ✗ 请求失败: {type(e).__name__}: {e}，{pacer.delay:.0f}s 后重试 ({retries_net}/{MAX_RETRIES})")
            await pacer.wait()
            continue

        if resp.status_code == 401:
            retries_401 += 1
            if retries_401 > 1:
                task_error = f"账号 {account_id} 凭证续期后仍返回 HTTP 401"
                print(f"  ✗ 账号 {account_id} 凭证续期后仍返回 HTTP 401，跳过 {m_name}")
                break
            print(f"  🔄 凭证过期 (401)，尝试续期账号 {account_id}…")
            refreshed = await proactive_refresh_if_expiring(account_id, 0)
            last_token_check = time.time()
            if not refreshed:
                task_error = f"账号 {account_id} 续期失败"
                print(f"  ✗ 账号 {account_id} 续期失败，跳过 {m_name}")
                break
            await asyncio.sleep(2)
            continue

        if resp.status_code == 429:
            retries_429 += 1
            pacer.on_error(rate_limited=True)
            if retries_429 > MAX_RETRIES:
                task_error = f"连续触发 429 限流达 {MAX_RETRIES} 次"
                print(f"  ⏳ 连续触发 429 限流达 {MAX_RETRIES} 次，暂停跳过 {m_name}")
                break
            print(f"  ⏳ 被限流 (429)，退避 {pacer.delay:.0f}s ({retries_429}/{MAX_RETRIES})…")
            await pacer.wait()
            continue

        if resp.status_code in (400, 403, 404):
            task_error = f"遇到不可恢复错误 HTTP {resp.status_code}: {resp.text[:120]}"
            print(f"  ✗ 遇到不可恢复错误 HTTP {resp.status_code}: {resp.text[:120]}，跳过 {m_name}")
            break

        if resp.status_code != 200:
            retries_net += 1
            pacer.on_error()
            if retries_net > MAX_RETRIES:
                task_error = f"连续异常状态码 HTTP {resp.status_code}"
                print(f"  ✗ 连续异常状态码 HTTP {resp.status_code}，跳过 {m_name}")
                break
            print(f"  ✗ HTTP {resp.status_code}: {resp.text[:120]}，{pacer.delay:.0f}s 后重试 ({retries_net}/{MAX_RETRIES})")
            await pacer.wait()
            continue

        # 成功响应：重置重试计数器
        retries_net = 0
        retries_401 = 0
        retries_429 = 0
        pacer.on_success()

        msgs = resp.json().get("messages", [])
        if not msgs:
            empty_pages += 1
            if empty_pages >= EMPTY_PAGES_TO_STOP:
                break
            await asyncio.sleep(2)
            continue
        empty_pages = 0

        # 高性能批量归档：多媒体并发下载 + 月度 JSON 单次合并 + SQLite 批量提交
        page_new = await archive.archive_messages_batch(
            member, msgs, archived_ids=archived_ids, failed_ids=failed_ids
        )
        total_new += page_new
        new_cursor = msgs[-1].get("updated_at", cursor)
        if new_cursor == cursor:
            break   # 游标不再前进，防止死循环
        cursor = new_cursor
        progress[key] = cursor
        if legacy_key in progress and legacy_key != key:
            progress.pop(legacy_key, None)
        _save_progress(progress)

        if page_new > 0:
            zero_new_streak = 0
            print(f"  … 游标 {cursor}（本页新归档 {page_new} 条，累计 {total_new}，间隔 {pacer.delay:.1f}s）")
        else:
            zero_new_streak += 1
            if zero_new_streak % 5 == 1:
                print(f"  … 游标 {cursor}（扫描中，已归档消息秒级跳过，累计新归档 {total_new} 条）")

        await pacer.wait()   # 自适应分页间隔

    progress[key] = cursor
    if legacy_key in progress and legacy_key != key:
        progress.pop(legacy_key, None)
    _save_progress(progress)
    if task_error:
        print(f"  ⚠️ {m_name} 处理结束但存在失败：{task_error}")
    else:
        print(f"  ✅ {m_name} 完成，本次新归档 {total_new} 条")
    return task_error


def _member_task_key(member: dict) -> str:
    return f"{member.get('account_id', '')}:{member.get('group_type', '')}:{member.get('m_id', '')}"


def _member_task_payload(member: dict) -> dict:
    return {
        "member_key": _member_task_key(member),
        "member_name": member.get("m_name") or member.get("name") or "",
        "account_id": member.get("account_id") or "",
        "group_type": member.get("group_type") or "",
        "m_id": member.get("m_id") or "",
    }


async def _retry_media_items(member: dict, items: list[dict], task_store, task_id: str) -> None:
    from src import archive

    member_name = member.get("m_name") or member.get("name") or ""
    archived_ids, _ = archive.load_archived_ids(member_name)
    for item in items:
        payload = item.get("payload", {})
        message_id = str(payload.get("message_id") or "")
        key = str(item.get("key") or "")
        attempt = int(item.get("attempt") or 1)
        if not message_id:
            task_store.set_item(task_id, "media", key, "failed", attempt=attempt, error="媒体失败项缺少 message_id", payload=payload)
            continue
        task_store.set_item(task_id, "media", key, "running", attempt=attempt, payload=payload)
        records = archive.load_messages_by_ids(member_name, [message_id])
        if not records:
            task_store.set_item(task_id, "media", key, "failed", attempt=attempt, error="归档记录不存在，无法重试媒体", payload=payload)
            continue
        for record in records:
            record.setdefault("account_id", member.get("account_id", ""))
            record.setdefault("group_type", member.get("group_type", ""))
        try:
            await archive.archive_messages_batch(
                member, records, archived_ids=archived_ids, failed_ids={message_id},
            )
            _, remaining_failed = archive.load_archived_ids(member_name)
            if message_id in remaining_failed:
                task_store.set_item(task_id, "media", key, "failed", attempt=attempt, error="媒体下载仍失败", payload=payload)
            else:
                task_store.set_item(task_id, "media", key, "completed", attempt=attempt, payload=payload)
        except Exception as exc:  # noqa: BLE001 - failed media remains independently retryable
            task_store.set_item(
                task_id, "media", key, "failed", attempt=attempt,
                error=f"{type(exc).__name__}: {exc}", payload=payload,
            )


def _record_failed_media(member: dict, task_store, task_id: str) -> None:
    from src import archive

    member_name = member.get("m_name") or member.get("name") or ""
    _, failed_ids = archive.load_archived_ids(member_name)
    member_payload = _member_task_payload(member)
    for message_id in sorted(failed_ids):
        key = f"{member_payload['member_key']}:{message_id}"
        task_store.set_item(
            task_id, "media", key, "failed", error="媒体下载失败",
            payload={**member_payload, "message_id": message_id},
        )


async def main() -> None:
    args = sys.argv[1:]
    if any(a in ("-h", "--help") for a in args):
        print(__doc__)
        return

    task_id = None
    if "--task-id" in args:
        task_index = args.index("--task-id")
        if task_index + 1 < len(args):
            task_id = args[task_index + 1]
            args = args[:task_index] + args[task_index + 2:]
    force = "--force" in args
    args = [a for a in args if a != "--force"]

    task_store = None
    heartbeat_stop = None
    retry_items: list[dict] = []
    retry_task_item = None
    if task_id:
        from src import archive_tasks as task_store

        task_store.mark_task_running(task_id)
        heartbeat_stop = task_store.start_heartbeat(task_id)
        retry_items = task_store.get_items(task_id, status="queued")
        retry_task_item = next((item for item in retry_items if item.get("type") == "task"), None)
        retry_items = [item for item in retry_items if item.get("type") in {"member", "media"}]
        if retry_task_item:
            task_store.set_item(
                task_id, "task", str(retry_task_item.get("key") or "execution"), "running",
                attempt=int(retry_task_item.get("attempt") or 1),
                payload=retry_task_item.get("payload", {}),
            )

    if "--" in args:
        sep_idx = args.index("--")
        positional_after_sep = args[sep_idx + 1:]
        args = args[:sep_idx]
    else:
        positional_after_sep = []

    reset = "--reset" in args
    args = [a for a in args if a != "--reset"]

    user_specified_start = False
    start_from = DEFAULT_START
    if "--from" in args:
        i = args.index("--from")
        start_from = f"{args[i + 1]}T00:00:00Z"
        user_specified_start = True
        args = args[:i] + args[i + 2:]

    args = args + positional_after_sep

    if main_program_running() and not force:
        print("🚫 检测到主程序正在运行（网页管理端端口已被监听）。")
        print("   两个进程同时刷新同一账号的 Token 会让其中一个凭证作废，导致推送中断。")
        print("   请先停止主程序再回填；确认无冲突可加 --force 跳过此检查。")
        if task_store and task_id:
            task_store.finish_task(task_id, error="检测到主程序正在运行，拒绝启动消息回填")
            if heartbeat_stop:
                heartbeat_stop.set()
        return

    init_loggers()
    load_all_accounts()

    targets = list(cfg.MONITOR_LIST)
    if args:
        wanted_norm = {a.replace(" ", "").replace("　", "").replace("_", "") for a in args}
        wanted_raw = set(args)
        targets = [
            m for m in targets
            if m["m_name"] in wanted_raw
            or m["m_id"] in wanted_raw
            or m["m_name"].replace(" ", "").replace("　", "").replace("_", "") in wanted_norm
        ]
    if retry_items:
        from src.webui_modules.archive.task_retry import filter_message_targets

        targets = filter_message_targets(targets, retry_items, _member_task_key)
    if not targets:
        message = f"未在 monitor 里找到：{'、'.join(args)}" if args else "失败项对应的成员已不在 monitor 列表中"
        print(message)
        print(f"可选成员：{'、'.join(m['m_name'] for m in cfg.MONITOR_LIST)}")
        if task_store and task_id:
            task_store.set_item(task_id, "member", "unresolved", "failed", error=message)
            task_store.finish_task(task_id)
            if heartbeat_stop:
                heartbeat_stop.set()
        return

    if not cfg.ARCHIVE_ENABLED:
        print("⚠️ config.json 的 archive.enabled 是关闭的——回填仍会写入归档目录，"
              "但主程序不会实时归档新消息。")

    print(f"═══ 历史回填（{len(targets)} 个成员，起始 {start_from}"
          + ("，--reset 强制从头扫描" if reset else "") + "）═══")
    limits = httpx.Limits(max_keepalive_connections=20, max_connections=30)
    client = httpx.AsyncClient(timeout=30, limits=limits)
    archive.initialize(client)
    tagger.initialize(client)
    progress = _load_progress()
    task_error = ""
    try:
        for index, member in enumerate(targets, start=1):      # 串行：避免同账号并发
            member_key = _member_task_key(member)
            member_payload = _member_task_payload(member)
            retry_member = next(
                (item for item in retry_items if item.get("type") == "member" and item.get("key") == member_key),
                None,
            )
            media_items = [
                item for item in retry_items
                if item.get("type") == "media" and item.get("payload", {}).get("member_key") == member_key
            ]
            item_attempt = int((retry_member or {}).get("attempt") or 1)
            media_only_retry = bool(retry_items and not retry_member)
            if task_store and task_id and not media_only_retry:
                task_store.set_item(
                    task_id, "member", member_key, "running", attempt=item_attempt,
                    payload=member_payload,
                )
                task_store.set_progress(task_id, f"member:{member['m_name']}", index - 1, len(targets))
            try:
                if media_items:
                    await _retry_media_items(member, media_items, task_store, task_id)
                if media_only_retry:
                    if task_store and task_id:
                        task_store.set_progress(task_id, f"media:{member['m_name']}", index, len(targets))
                    continue
                error = await backfill_member(
                    client,
                    member,
                    start_from,
                    progress,
                    reset_cursor=reset,
                    user_specified_start=user_specified_start,
                )
                if task_store and task_id:
                    task_store.set_item(
                        task_id, "member", member_key, "failed" if error else "completed",
                        attempt=item_attempt, error=error, payload=member_payload,
                    )
                    _record_failed_media(member, task_store, task_id)
            except Exception as exc:  # noqa: BLE001 - keep other selected members running
                error = f"{type(exc).__name__}: {exc}"
                print(f"  ✗ {member['m_name']} 回填异常: {error}")
                if task_store and task_id:
                    task_store.set_item(
                        task_id, "member", member_key, "failed", attempt=item_attempt,
                        error=error, payload=member_payload,
                    )
            if task_store and task_id:
                task_store.set_progress(task_id, f"member:{member['m_name']}", index, len(targets))
        await tagger.wait_pending(timeout=10)
        if task_store and task_id and retry_task_item:
            task_store.set_item(
                task_id, "task", str(retry_task_item.get("key") or "execution"), "completed",
                attempt=int(retry_task_item.get("attempt") or 1),
                payload=retry_task_item.get("payload", {}),
            )
    except Exception as exc:  # noqa: BLE001 - persist unexpected worker failure
        task_error = f"{type(exc).__name__}: {exc}"
        if task_store and task_id and retry_task_item:
            task_store.set_item(
                task_id, "task", str(retry_task_item.get("key") or "execution"), "failed",
                attempt=int(retry_task_item.get("attempt") or 1), error=task_error,
                payload=retry_task_item.get("payload", {}),
            )
        raise
    finally:
        await client.aclose()
        if task_store and task_id:
            task_store.finish_task(task_id, error=task_error)
        if heartbeat_stop:
            heartbeat_stop.set()
    log_all("历史回填完成", is_debug=True)
    print("═══ 全部完成 ═══")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n⏸ 已中断，进度已保存，重跑将从断点继续")
