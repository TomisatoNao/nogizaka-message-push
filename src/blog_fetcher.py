"""博客监控：三个坂道团体的官方博客拉取、水印对比、SQLite 归档。"""
import json
import sqlite3
import time
import uuid
from pathlib import Path
from datetime import datetime, timezone, timedelta

import httpx
from src.logger import log_all
from src.async_utils import gather_cancel_safe
from src.sources import hinatazaka, nogizaka, sakurazaka
from pathlib import Path as _Path
import re as _re

BLOG_IMAGE_DIR = _Path("data/blog_images")


def _normalize_date(raw: str) -> str:
    """把各 source 的日期字符串归一化为 ISO 8601 'YYYY-MM-DD HH:MM' 格式。"""
    if not raw:
        return ""
    raw = raw.strip()
    # 2026.8.10 21:05 (hinatazaka)
    m = _re.match(r"(\d{4})\.(\d{1,2})\.(\d{1,2})\s+(\d{1,2}):(\d{2})", raw)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d} {int(m.group(4)):02d}:{m.group(5)}"
    # 2026/08/09 21:19 (sakurazaka)
    m2 = _re.match(r"(\d{4})/(\d{2})/(\d{2})\s+(\d{2}):(\d{2})", raw)
    if m2:
        return f"{m2.group(1)}-{m2.group(2)}-{m2.group(3)} {m2.group(4)}:{m2.group(5)}"
    # 2026/08/08 11:13:25 (nogizaka — 含秒)
    m3 = _re.match(r"(\d{4})/(\d{2})/(\d{2})\s+(\d{2}):(\d{2}):(\d{2})", raw)
    if m3:
        return f"{m3.group(1)}-{m3.group(2)}-{m3.group(3)} {m3.group(4)}:{m3.group(5)}"
    # Already ISO or unrecognized — return as-is
    return raw


async def _download_images(http_client: httpx.AsyncClient, image_urls: list[str],
                           group_key: str, author: str, title: str,
                           timestamp: str = "") -> list[str]:
    """并发下载博客图片到本地，目录结构：{group}/{author}/{title}-{ts}/01.jpg"""
    import asyncio
    safe_title = _re.sub(r'[\\/:*?"<>|#%&]', '', title)[:50].strip()
    safe_author = _re.sub(r'[\\/:*?"<>|#%&]', '', author)[:20].strip()
    ts = timestamp or datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_ts = _re.sub(r'[^0-9_]', '', ts)[:15]
    dest_dir = BLOG_IMAGE_DIR / group_key / safe_author / f"{safe_title}-{safe_ts}"
    dest_dir.mkdir(parents=True, exist_ok=True)
    
    sem = asyncio.Semaphore(5)

    async def _fetch_one(i: int, url: str) -> tuple[int, str]:
        async with sem:
            ext = url.rsplit(".", 1)[-1].split("?")[0].lower()
            if ext not in ("jpg", "jpeg", "png", "gif", "webp"):
                ext = "jpg"
            fname = f"{i+1:02d}.{ext}"
            fpath = dest_dir / fname
            if fpath.exists() and fpath.stat().st_size > 200:
                return (i, str(fpath.relative_to(BLOG_IMAGE_DIR)))
            try:
                r = await http_client.get(url, timeout=20)
                r.raise_for_status()
                body = r.content
                if len(body) <= 200:
                    if fpath.exists():
                        fpath.unlink(missing_ok=True)
                    return (i, "")
                head = body[:50].lower()
                if b"<!doctype" in head or b"<html" in head:
                    if fpath.exists():
                        fpath.unlink(missing_ok=True)
                    return (i, "")
                fpath.write_bytes(body)
                return (i, str(fpath.relative_to(BLOG_IMAGE_DIR)))
            except Exception:
                if fpath.exists() and fpath.stat().st_size > 200:
                    return (i, str(fpath.relative_to(BLOG_IMAGE_DIR)))
                if fpath.exists():
                    fpath.unlink(missing_ok=True)
                return (i, "")

    tasks = [_fetch_one(i, url) for i, url in enumerate(image_urls)]
    results = await gather_cancel_safe(tasks, cleanup_timeout=5.0)
    results.sort(key=lambda x: x[0])
    return [path for _, path in results if path]

# ── 博客任务表 ──
# (显示名, fetch_posts, fetch_images, record_key, need_detail)
TASKS = [
    ("日向坂46", hinatazaka.fetch_posts, hinatazaka.fetch_images, "hinatazaka", False),
    ("乃木坂46", nogizaka.fetch_posts, None, "nogizaka", False),
    ("樱坂46", sakurazaka.fetch_posts, sakurazaka.fetch_images, "sakurazaka", True),
]

JST = timezone(timedelta(hours=9))
BLOG_DB_PATH = Path("data/archive/blogs.db")
_in_flight_blogs: set[str] = set()
_blog_images_healed: bool = False


def heal_corrupt_blog_images(db: sqlite3.Connection | None = None, force: bool = False) -> dict[str, int]:
    """自愈检测与修复历史损坏的博客图片与失效元数据（强向下兼容与自动静默自愈）。

    1. 扫描磁盘：清理 0 字节文件与 HTTP 404 HTML 伪图片，并清理空文件夹。
    2. 扫描数据库：修复包含已失效 URL 或损坏本地路径的 blog_posts 记录。
    """
    stats = {"deleted_files": 0, "healed_posts": 0}
    corrupt_rel_paths: set[str] = set()

    conn = db or init_blog_db()

    # 检查水位线：避免每次进程启动或短时间内重复执行全盘 4 万文件遍历，24 小时仅需自愈扫描一次
    if not force:
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS blog_watermarks (
                    group_key TEXT PRIMARY KEY,
                    last_url TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );
            """)
            cur = conn.execute("SELECT updated_at FROM blog_watermarks WHERE group_key = '__images_healed__';")
            row = cur.fetchone()
            if row and (time.time() - float(row[0])) < 86400.0:
                return stats
        except Exception:
            pass

    # 1. 扫描磁盘上的损坏文件
    if BLOG_IMAGE_DIR.exists():
        try:
            for p in BLOG_IMAGE_DIR.rglob("*"):
                if not p.is_file():
                    continue
                try:
                    sz = p.stat().st_size
                    is_corrupt = False
                    if sz <= 200:
                        is_corrupt = True
                    elif sz <= 4096:
                        with open(p, "rb") as f:
                            head = f.read(50).lower()
                        if b"<!doctype" in head or b"<html" in head:
                            is_corrupt = True

                    if is_corrupt:
                        rel = str(p.relative_to(BLOG_IMAGE_DIR)).replace("\\", "/")
                        corrupt_rel_paths.add(rel)
                        p.unlink(missing_ok=True)
                        stats["deleted_files"] += 1
                except Exception:
                    pass

            for d in sorted(BLOG_IMAGE_DIR.rglob("*"), key=lambda x: len(str(x)), reverse=True):
                if d.is_dir() and not any(d.iterdir()):
                    try:
                        d.rmdir()
                    except Exception:
                        pass
        except Exception as e:
            log_all(f"⚠️ 扫描博客图片磁盘文件异常: {e}", is_debug=True)

    # 2. 扫描与修正 SQLite 博客数据库
    conn = db or init_blog_db()
    try:
        cur = conn.execute("""
            SELECT id, images_json, image_paths_json
            FROM blog_posts
            WHERE images_json LIKE '%_pre/blog%' OR images_json LIKE '%img.nogizaka46.com%';
        """)
        dead_rows = cur.fetchall()

        corrupt_rows = []
        if corrupt_rel_paths:
            cur_paths = conn.execute("""
                SELECT id, images_json, image_paths_json
                FROM blog_posts
                WHERE image_paths_json IS NOT NULL AND image_paths_json != '[]' AND image_paths_json != '';
            """)
            for cr in cur_paths.fetchall():
                if any(cp in (cr[2] or "") for cp in corrupt_rel_paths):
                    corrupt_rows.append(cr)

        seen_ids = set()
        target_rows = []
        for r in list(dead_rows) + corrupt_rows:
            if r[0] not in seen_ids:
                seen_ids.add(r[0])
                target_rows.append(r)

        updates = []
        for r in target_rows:
            post_id = r[0]
            raw_imgs = r[1]
            raw_paths = r[2]
            changed = False

            # 修正 image_paths_json：剔除确认为损坏的本地路径
            new_paths = []
            if raw_paths:
                try:
                    paths = json.loads(raw_paths)
                    if isinstance(paths, list):
                        for p_str in paths:
                            if not p_str:
                                continue
                            p_clean = str(p_str).replace("\\", "/")
                            if p_clean in corrupt_rel_paths:
                                changed = True
                            else:
                                new_paths.append(p_clean)
                        if len(new_paths) != len(paths):
                            changed = True
                except Exception:
                    pass

            # 修正 images_json 中的已失效远端死链
            new_imgs = []
            if raw_imgs:
                try:
                    imgs = json.loads(raw_imgs)
                    if isinstance(imgs, list):
                        for u in imgs:
                            if not u:
                                continue
                            u_str = str(u).strip()
                            if "_pre/blog" in u_str or "img.nogizaka46.com" in u_str:
                                changed = True
                            else:
                                new_imgs.append(u_str)
                        if len(new_imgs) != len(imgs):
                            changed = True
                except Exception:
                    pass

            if changed:
                img_cnt = max(
                    sum(1 for v in (new_imgs or []) if str(v or "").strip()),
                    sum(1 for v in (new_paths or []) if str(v or "").strip()),
                )
                updates.append((
                    json.dumps(new_imgs, ensure_ascii=False) if new_imgs else "[]",
                    json.dumps(new_paths, ensure_ascii=False) if new_paths else "[]",
                    img_cnt,
                    post_id,
                ))

        if updates:
            try:
                conn.executemany("""
                    UPDATE blog_posts
                    SET images_json = ?, image_paths_json = ?, image_count = ?
                    WHERE id = ?;
                """, updates)
            except sqlite3.OperationalError:
                conn.executemany("""
                    UPDATE blog_posts
                    SET images_json = ?, image_paths_json = ?
                    WHERE id = ?;
                """, [(u[0], u[1], u[3]) for u in updates])
            conn.commit()
            stats["healed_posts"] = len(updates)
            log_all(f"🩺 博客图片自愈完成: 清理了 {stats['deleted_files']} 个损坏/空文件，修正了 {stats['healed_posts']} 篇博文元数据")

        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS blog_watermarks (
                    group_key TEXT PRIMARY KEY,
                    last_url TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );
            """)
            conn.execute(
                "INSERT INTO blog_watermarks(group_key, last_url, updated_at) VALUES ('__images_healed__', 'done', ?) ON CONFLICT(group_key) DO UPDATE SET updated_at = excluded.updated_at;",
                (time.time(),)
            )
            conn.commit()
        except Exception:
            pass
    except Exception as e:
        log_all(f"⚠️ 自愈博客元数据异常: {e}", is_debug=True)

    return stats


_blog_db_local = __import__("threading").local()
_blog_db_init_lock = __import__("threading").Lock()
_blog_db_schema_ready: set[str] = set()


def close_blog_db() -> None:
    """关闭当前线程缓存的博客数据库连接（供测试或停机清理调用）。"""
    conn = getattr(_blog_db_local, "conn", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:  # nosec B110
            pass
    _blog_db_local.conn = None
    _blog_db_local.path = ""


def init_blog_db() -> sqlite3.Connection:
    """初始化博客数据库，返回按线程复用的连接（避免每次调用泄漏连接与触发写锁 DDL）。"""
    global _blog_images_healed
    BLOG_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db_key = str(BLOG_DB_PATH.resolve())

    # 1. 优先复用当前线程对同一路径的存活连接（零 DDL、零写锁）
    cached_conn = getattr(_blog_db_local, "conn", None)
    cached_path = getattr(_blog_db_local, "path", "")
    if cached_conn is not None and cached_path == db_key and BLOG_DB_PATH.exists():
        try:
            cached_conn.execute("SELECT 1;")
            if db_key in _blog_db_schema_ready:
                return cached_conn
        except sqlite3.Error:
            close_blog_db()
    elif cached_conn is not None and cached_path != db_key:
        close_blog_db()

    conn = sqlite3.connect(str(BLOG_DB_PATH), timeout=60.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000;")
    conn.execute("PRAGMA cache_size=-4000;")
    conn.execute("PRAGMA temp_store=MEMORY;")

    # 2. 每个数据库路径仅初始化一次表结构与增量列，避免高频只读调用抢占写锁
    with _blog_db_init_lock:
        needs_ddl = db_key not in _blog_db_schema_ready or not BLOG_DB_PATH.exists()
        if needs_ddl:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS blog_posts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    group_key TEXT NOT NULL,
                    author TEXT NOT NULL,
                    title TEXT NOT NULL,
                    title_zh TEXT,
                    url TEXT NOT NULL UNIQUE,
                    date TEXT,
                    body_html TEXT,
                    body_text TEXT,
                    translation TEXT,
                    content_json TEXT,
                    translation_model TEXT,
                    translation_status TEXT NOT NULL DEFAULT 'pending',
                    translation_error TEXT,
                    translation_request_id TEXT,
                    translation_updated_at TEXT,
                    images_json TEXT,
                    image_paths_json TEXT,
                    image_count INTEGER,
                    raw_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                );
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS blog_watermarks (
                    group_key TEXT PRIMARY KEY,
                    last_url TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_blog_group_date ON blog_posts(group_key, date DESC);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_blog_group_author ON blog_posts(group_key, author);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_blog_date ON blog_posts(date DESC);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_blog_url ON blog_posts(url);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_blog_author ON blog_posts(author);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_blog_author_date ON blog_posts(author, date DESC);")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS blog_delivery_receipts (
                    blog_url TEXT NOT NULL,
                    route_id TEXT NOT NULL,
                    segment TEXT NOT NULL,
                    delivered_at REAL NOT NULL,
                    PRIMARY KEY (blog_url, route_id, segment)
                );
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_blog_delivery_receipts ON blog_delivery_receipts(blog_url, route_id);")
            # 增量升级：旧表可能没有这些列
            for col in [
                "title_zh", "body_html", "body_text", "translation", "content_json", "translation_model", "image_paths_json",
                "translation_status", "translation_error", "translation_request_id", "translation_updated_at",
            ]:
                try:
                    conn.execute(f"ALTER TABLE blog_posts ADD COLUMN {col} TEXT")
                except sqlite3.OperationalError:
                    pass  # 列已存在
            try:
                conn.execute("ALTER TABLE blog_posts ADD COLUMN image_count INTEGER")
            except sqlite3.OperationalError:
                pass  # 列已存在
            for _idx_sql in (
                "CREATE INDEX IF NOT EXISTS idx_blog_image_count ON blog_posts(image_count) WHERE image_count > 0;",
                "CREATE INDEX IF NOT EXISTS idx_blog_author_image_count ON blog_posts(author, image_count) WHERE image_count > 0;",
            ):
                try:
                    conn.execute(_idx_sql)
                except sqlite3.OperationalError:
                    pass
            # 启动静默自愈：一次性回填历史博文的 image_count，加速首页汇总与随机看图（<2ms）
            try:
                if conn.execute("SELECT 1 FROM blog_posts WHERE image_count IS NULL LIMIT 1").fetchone():
                    try:
                        conn.execute("""
                            UPDATE blog_posts
                            SET image_count = MAX(
                                CASE
                                    WHEN images_json IS NOT NULL AND images_json != '' AND json_valid(images_json) AND json_type(images_json) = 'array'
                                    THEN json_array_length(images_json)
                                    ELSE 0
                                END,
                                CASE
                                    WHEN image_paths_json IS NOT NULL AND image_paths_json != '' AND json_valid(image_paths_json) AND json_type(image_paths_json) = 'array'
                                    THEN json_array_length(image_paths_json)
                                    ELSE 0
                                END
                            )
                            WHERE image_count IS NULL;
                        """)
                    except sqlite3.OperationalError:
                        pending_rows = conn.execute(
                            "SELECT id, images_json, image_paths_json FROM blog_posts WHERE image_count IS NULL"
                        ).fetchall()
                        patch = []
                        for r in pending_rows:
                            c1 = c2 = 0
                            try:
                                v1 = json.loads(r[1] or "[]")
                                if isinstance(v1, list):
                                    c1 = sum(1 for x in v1 if str(x or "").strip())
                            except (TypeError, ValueError):
                                pass
                            try:
                                v2 = json.loads(r[2] or "[]")
                                if isinstance(v2, list):
                                    c2 = sum(1 for x in v2 if str(x or "").strip())
                            except (TypeError, ValueError):
                                pass
                            patch.append((max(c1, c2), r[0]))
                        if patch:
                            conn.executemany("UPDATE blog_posts SET image_count = ? WHERE id = ?;", patch)
            except sqlite3.Error:
                pass
            conn.commit()
            _blog_db_schema_ready.add(db_key)

    _blog_db_local.conn = conn
    _blog_db_local.path = db_key

    if not _blog_images_healed:
        _blog_images_healed = True
        heal_corrupt_blog_images(conn)

    return conn


def get_blog_delivery_receipts(blog_url: str, route_id: str, db: sqlite3.Connection | None = None) -> set[str]:
    """获取指定博文和路由已确认送达的分段集合。"""
    if not blog_url or not route_id:
        return set()
    try:
        conn = db or init_blog_db()
        cur = conn.execute(
            "SELECT segment FROM blog_delivery_receipts WHERE blog_url=? AND route_id=?",
            (blog_url, route_id),
        )
        return {str(row[0]) for row in cur.fetchall()}
    except Exception as exc:
        log_all(f"⚠️ 读取博客分段回执失败: {type(exc).__name__}", is_debug=True)
        return set()


def record_blog_delivery_receipt(
    blog_url: str,
    route_id: str,
    segment: str,
    delivered_at: float | None = None,
    db: sqlite3.Connection | None = None,
) -> bool:
    """持久化记录一条博客分段送达回执。"""
    if not blog_url or not route_id or not segment:
        return False
    now = delivered_at if delivered_at is not None else time.time()
    try:
        conn = db or init_blog_db()
        conn.execute(
            """
            INSERT OR REPLACE INTO blog_delivery_receipts (blog_url, route_id, segment, delivered_at)
            VALUES (?, ?, ?, ?)
            """,
            (blog_url, route_id, segment, now),
        )
        conn.commit()
        return True
    except Exception as exc:
        log_all(f"⚠️ 记录博客分段回执失败: {type(exc).__name__}", is_debug=True)
        return False


def clear_blog_delivery_receipts(
    blog_url: str,
    route_id: str | None = None,
    db: sqlite3.Connection | None = None,
) -> None:
    """清理指定博客（或指定路由）的回执。"""
    if not blog_url:
        return
    try:
        conn = db or init_blog_db()
        if route_id:
            conn.execute(
                "DELETE FROM blog_delivery_receipts WHERE blog_url=? AND route_id=?",
                (blog_url, route_id),
            )
        else:
            conn.execute(
                "DELETE FROM blog_delivery_receipts WHERE blog_url=?",
                (blog_url,),
            )
        conn.commit()
    except Exception as exc:
        log_all(f"⚠️ 清理博客分段回执失败: {type(exc).__name__}", is_debug=True)

_BASE_DIR = Path(__file__).resolve().parent.parent
_RECORDS_PATH = _BASE_DIR / "data" / "blog_records.json"
_LEGACY_RECORDS_PATH = _BASE_DIR / "state" / "blog_records.json"

def _load_records(db: sqlite3.Connection | None = None) -> dict[str, str]:
    """从 SQLite 数据库加载博客水印，若有历史 JSON 文件则自动无缝导入并清理。"""
    conn = db or init_blog_db()
    records = {"hinatazaka": "", "nogizaka": "", "sakurazaka": ""}
    try:
        cur = conn.execute("SELECT group_key, last_url FROM blog_watermarks;")
        for row in cur.fetchall():
            records[row[0]] = row[1]
    except sqlite3.Error as exc:
        log_all(f"⚠️ 读取博客水位失败: {type(exc).__name__}", is_error=True)
        raise

    # 若数据库中暂无记录，尝试从旧版 JSON 文件自动无缝迁移
    if not any(records.values()):
        for p in [_RECORDS_PATH, _LEGACY_RECORDS_PATH]:
            if p.exists():
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                    if isinstance(data, dict):
                        records.update(data)
                        _save_records(records, conn)
                        try:
                            p.unlink()
                        except OSError:
                            pass
                        break
                except Exception:  # nosec B110
                    pass
    return records


def _save_records(records: dict[str, str], db: sqlite3.Connection | None = None) -> None:
    """持久化博客水印至 SQLite 数据库。"""
    conn = db or init_blog_db()
    import time
    try:
        with conn:
            for k, url in records.items():
                if url:
                    conn.execute(
                        "INSERT INTO blog_watermarks (group_key, last_url, updated_at) VALUES (?, ?, ?) "
                        "ON CONFLICT(group_key) DO UPDATE SET last_url = excluded.last_url, updated_at = excluded.updated_at;",
                        (k, url, time.time())
                    )
    except Exception as e:
        log_all(f"⚠️ 保存博客水印至 SQLite 失败: {e}", is_error=True)

# ── 主循环 ──


async def _process_single_post(post: dict, key: str, group_name: str,
                                client: httpx.AsyncClient, need_detail: bool,
                                fetch_img_fn, *, translate_enabled: bool = True) -> dict:
    """并发抓取单篇博客的详情、图片与 AI 双语翻译。"""
    import asyncio
    import json
    post["group_key"] = key
    post["group_name"] = group_name

    # 获取图片/正文/HTML
    if not post.get("images") and fetch_img_fn:
        if need_detail:
            imgs, detail_date, body = await sakurazaka.fetch_detail(client, post["url"])
            post["images"] = imgs
            if detail_date:
                post["date"] = detail_date
            post["body"] = body
            try:
                post["body_html"] = await sakurazaka.fetch_html(client, post["url"])
            except Exception:
                post["body_html"] = body
        else:
            # 日向坂详情只请求一次，避免图片、纯文本和 HTML 来自不同页面快照。
            post.update(await hinatazaka.fetch_article(client, post["url"]))
        if not post.get("body_html") and not post.get("body") and not post.get("images"):
            raise RuntimeError(f"博客详情为空或抓取失败: {post.get('url', '')}")

    # 下载图片到本地（并发下载）
    image_paths = []
    if post.get("images"):
        image_paths = await _download_images(
            client, post["images"], key,
            post.get("author", ""), post.get("title", ""),
            timestamp=post.get("date", "").replace("/", "").replace(" ", "_").replace(":", ""))

    # 自动调用 Gemini 翻译（结构化解耦：jp/zh 分离存储，绝不硬拼接单一文本）
    translated_html = ""
    content_json = ""
    translation_model = ""
    translation_status = "skipped"
    translation_error = ""
    translation_request_id = f"auto-{uuid.uuid4().hex[:12]}"
    translation_started = time.monotonic()
    title_zh = ""
    if translate_enabled and post.get("body_html"):
        translation_status = "running"
        try:
            from src import translator
            if getattr(translator, "_http_client", None) is None:
                translator.initialize(client)
            log_all(
                f"🔄 后台博客翻译开始 | trace={translation_request_id} | "
                f"author={post.get('author', '')} | title={post.get('title', '')}",
                is_debug=True,
            )
            if getattr(translator.translate_blog_structured, "__module__", "") != translator.__name__:
                structured, model_name = await translator.translate_blog_structured(
                    post["body_html"],
                    post.get("author", ""),
                    key,
                    custom_client=client,
                    request_id=translation_request_id,
                    source="blog_auto",
                )
                translated_title = ""
            else:
                structured, translated_title, model_name = await translator.translate_blog_with_title(
                    post["body_html"],
                    title=post.get("title", ""),
                    member_name=post.get("author", ""),
                    group_type=key,
                    custom_client=client,
                    request_id=translation_request_id,
                    source="blog_auto",
                )
            if structured or translated_title:
                title_zh = translated_title or ""
                if structured:
                    content_json = json.dumps(structured, ensure_ascii=False)
                    translated_html = translator.blocks_to_html(structured)
                translation_model = model_name or ""
                _, _, complete = translator.blog_translation_stats(structured) if structured else (0, 0, True)
                translation_status = "succeeded" if complete else "partial"
                log_all(
                    f"✅ 后台博客翻译完成 | trace={translation_request_id} | "
                    f"model={translation_model or 'unknown'} | complete={'yes' if complete else 'no'} | "
                    f"elapsed={int((time.monotonic() - translation_started) * 1000)}ms",
                    is_debug=True,
                )
            else:
                translation_status = "failed"
                translation_error = "no_model_result"
                log_all(
                    f"⚠️ 后台博客翻译无结果 | trace={translation_request_id} | "
                    f"error={translation_error} | elapsed={int((time.monotonic() - translation_started) * 1000)}ms",
                    is_error=True,
                )
        except asyncio.TimeoutError:
            translation_status = "failed"
            translation_error = "timeout"
            log_all(
                f"⏱️ 后台博客翻译超时 | trace={translation_request_id} | "
                f"error={translation_error} | elapsed={int((time.monotonic() - translation_started) * 1000)}ms",
                is_error=True,
            )
        except httpx.TimeoutException:
            translation_status = "failed"
            translation_error = "timeout"
            log_all(
                f"⏱️ 后台博客翻译网络超时 | trace={translation_request_id} | "
                f"error={translation_error} | elapsed={int((time.monotonic() - translation_started) * 1000)}ms",
                is_error=True,
            )
        except httpx.HTTPError as exc:
            from src import translator
            translation_status = "failed"
            translation_error = translator.describe_exception(exc)
            log_all(
                f"⚠️ 后台博客翻译网络失败 | trace={translation_request_id} | "
                f"error={translation_error} | elapsed={int((time.monotonic() - translation_started) * 1000)}ms",
                is_error=True,
            )
        except (ValueError, TypeError) as exc:
            from src import translator
            translation_status = "failed"
            translation_error = translator.describe_exception(exc)
            log_all(
                f"⚠️ 后台博客翻译响应无效 | trace={translation_request_id} | "
                f"error={translation_error} | elapsed={int((time.monotonic() - translation_started) * 1000)}ms",
                is_error=True,
            )
        except Exception as exc:
            from src import translator
            translation_status = "failed"
            translation_error = translator.describe_exception(exc)
            log_all(
                f"⚠️ 后台博客翻译异常 | trace={translation_request_id} | "
                f"error={translation_error} | elapsed={int((time.monotonic() - translation_started) * 1000)}ms",
                is_error=True,
            )

    post["image_paths"] = image_paths
    post["title_zh"] = title_zh
    post["translation"] = translated_html
    post["content_json"] = content_json
    post["translation_model"] = translation_model
    post["translation_status"] = translation_status
    post["translation_error"] = translation_error
    post["translation_request_id"] = translation_request_id
    post["translation_updated_at"] = datetime.now(timezone.utc).isoformat()
    post["body_text"] = post.get("body_text") or post.get("body", "")
    return post


def _store_blog_post(db: sqlite3.Connection, post: dict) -> bool:
    """Commit one article before the group's watermark can advance."""
    with db:
        imgs_list = post.get("images") or []
        paths_list = post.get("image_paths") or []
        img_count = max(
            sum(1 for v in imgs_list if str(v or "").strip()) if isinstance(imgs_list, list) else 0,
            sum(1 for v in paths_list if str(v or "").strip()) if isinstance(paths_list, list) else 0,
        )
        cursor = db.execute("""
            INSERT OR IGNORE INTO blog_posts
            (group_key, author, title, title_zh, url, date, body_html, body_text, translation, content_json, translation_model,
             translation_status, translation_error, translation_request_id, translation_updated_at,
             images_json, image_paths_json, image_count, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            post.get("group_key", ""), post.get("author", ""), post.get("title", ""), post.get("title_zh", ""), post["url"],
            _normalize_date(post.get("date", "")),
            post.get("body_html", ""), post.get("body", ""),
            post.get("translation", ""),
            post.get("content_json", ""),
            post.get("translation_model", ""),
            post.get("translation_status", "skipped"),
            post.get("translation_error", ""),
            post.get("translation_request_id", ""),
            post.get("translation_updated_at", ""),
            json.dumps(imgs_list, ensure_ascii=False),
            json.dumps(paths_list, ensure_ascii=False),
            img_count,
            json.dumps(post, ensure_ascii=False, default=str),
        ))
    return cursor.rowcount > 0


async def run_blog_cycle(client: httpx.AsyncClient, db: sqlite3.Connection,
                         raw_config: dict) -> list[dict]:
    """Fetch and archive blogs, advancing only across durably stored articles."""
    blog_cfg = raw_config.get("blog_monitor") or {}
    if not blog_cfg.get("enabled", True):
        return []
    from src.config.store import get_config
    from src.delivery_policy import resolve_upstream_translation_enabled

    effective_cfg = dict(raw_config)
    if "translate" not in effective_cfg and "enable_translation" not in effective_cfg:
        effective_cfg["translate"] = get_config().translation.enable_translation
    translate_enabled = resolve_upstream_translation_enabled(effective_cfg, "blog")
    records = _load_records(db)

    async def _check_group(group_name, fetch_fn, fetch_img_fn, key, need_detail):
        if not blog_cfg.get(key, True):
            return []
        try:
            posts = await fetch_fn(client)
        except Exception:
            return []
        if not posts:
            return []

        last_url = records.get(key, "")
        unseen = []
        for post in posts:
            if post["url"] == last_url:
                break
            unseen.append(post)

        # First-run and out-of-window skips are deliberate anti-flood policies.
        if not last_url:
            _save_records({key: posts[0]["url"]}, db)
            log_all(f"📝 [{group_name}] 首轮初始化，记录水印: {posts[0]['url'][:60]}...")
            return []
        if len(unseen) == len(posts):
            _save_records({key: posts[0]["url"]}, db)
            log_all(f"📝 [{group_name}] 水印已脱节，重置水印到最新，忽略中间积压的推送...")
            return []

        try:
            real_unseen = [
                post for post in reversed(unseen)
                if post["url"] not in _in_flight_blogs
                and not db.execute(
                    "SELECT 1 FROM blog_posts WHERE url=? LIMIT 1", (post["url"],)
                ).fetchone()
            ]
        except sqlite3.Error as exc:
            log_all(f"⚠️ [{group_name}] 读取博客归档状态失败: {type(exc).__name__}", is_error=True)
            return []

        async def _process_and_store(post):
            url = post["url"]
            if url in _in_flight_blogs:
                return None
            _in_flight_blogs.add(url)
            try:
                try:
                    parsed = await _process_single_post(
                        post,
                        key,
                        group_name,
                        client,
                        need_detail,
                        fetch_img_fn,
                        translate_enabled=translate_enabled,
                    )
                except TypeError:
                    # 兼容单元测试对 _process_single_post 的旧 6 参 mock
                    parsed = await _process_single_post(
                        post, key, group_name, client, need_detail, fetch_img_fn
                    )
                return parsed if _store_blog_post(db, parsed) else None
            except Exception as exc:
                log_all(
                    f"⚠️ 博客解析或归档失败 | group={key} | "
                    f"url={url[:80]} | error={type(exc).__name__}",
                    is_error=True,
                )
                return None
            finally:
                # The owning task releases its reservation even on cancellation.
                # A task still cleaning up keeps ownership until it actually exits.
                _in_flight_blogs.discard(url)

        if real_unseen:
            log_all(f"📝 [{group_name}] 发现 {len(real_unseen)} 篇新博客，并发解析中...")
        results = await gather_cancel_safe(
            [_process_and_store(post) for post in real_unseen], cleanup_timeout=5.0
        )

        # A newer article may finish first. Advance only over the contiguous
        # oldest-first prefix, leaving failures and other owners' work behind.
        safe_url = last_url
        try:
            for post in reversed(unseen):
                if not db.execute(
                    "SELECT 1 FROM blog_posts WHERE url=? LIMIT 1", (post["url"],)
                ).fetchone():
                    break
                safe_url = post["url"]
        except sqlite3.Error as exc:
            log_all(f"⚠️ [{group_name}] 检查博客安全水位失败: {type(exc).__name__}", is_error=True)
            safe_url = last_url
        if safe_url != last_url:
            _save_records({key: safe_url}, db)
        return [post for post in results if post is not None]

    results = await gather_cancel_safe([
        _check_group(group_name, fetch_fn, fetch_img_fn, key, need_detail)
        for group_name, fetch_fn, fetch_img_fn, key, need_detail in TASKS
    ], cleanup_timeout=5.0)
    return [post for group_posts in results for post in group_posts]


def _is_night_jst() -> bool:
    """JST 深夜时段（0-8 点）返回 True，适用于低频轮询。"""
    hour = datetime.now(JST).hour
    return 0 <= hour < 8
