"""按归档博客 ID 生成单张、可下载的长图；不接受客户端 HTML/图片路径。"""

from __future__ import annotations

import asyncio
import base64
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
import hashlib
from html.parser import HTMLParser
from io import BytesIO
import json
from pathlib import Path
import tempfile
import threading
import time
import uuid
from urllib.parse import urljoin, urlsplit

import httpx
from PIL import Image, UnidentifiedImageError

from src.async_utils import gather_cancel_safe
from src.blog_card_renderer import _generate_html, is_playwright_available

CARD_DIR = Path("data/cache/blog_cards/downloads")
IMAGE_ROOT = Path("data/blog_images")
TEMPLATE_VERSION = "download-v2"
MODES = frozenset({"ja-zh", "ja-only", "zh-only"})
STYLES = frozenset({"classic", "editorial", "editorial-dark"})
MAX_IMAGE_BYTES = 16 * 1024 * 1024
MAX_TOTAL_IMAGE_BYTES = 64 * 1024 * 1024
MAX_IMAGE_PIXELS = 30_000_000
MAX_CARD_PIXELS = 30_000_000
MAX_CARD_HEIGHT = 30_000
MAX_IMAGES = 60
MAX_CONTENT_CHARS = 2_000_000
JOB_TTL_SECONDS = 3600
MAX_IMAGE_REDIRECTS = 3

_IMAGE_BASES = {
    "nogizaka": "https://www.nogizaka46.com/",
    "sakurazaka": "https://sakurazaka46.com/",
    "hinatazaka": "https://www.hinatazaka46.com/",
}
_IMAGE_DOMAINS = {
    "nogizaka": "nogizaka46.com",
    "sakurazaka": "sakurazaka46.com",
    "hinatazaka": "hinatazaka46.com",
}


class CardExportError(Exception):
    """可向用户展示的导出失败原因。"""


class _JapaneseBlocks(HTMLParser):
    """把历史正文 HTML 化成纯文本段落和图片占位，绝不执行原始 HTML。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks: list[dict] = []
        self.text: list[str] = []
        self.skip_depth = 0

    def _flush(self):
        value = "".join(self.text).strip()
        if value:
            self.blocks.append({"type": "text", "jp": value, "zh": ""})
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "iframe", "svg", "object"}:
            self.skip_depth += 1
        if self.skip_depth:
            return
        if tag == "img":
            self._flush()
            self.blocks.append({"type": "img"})
        elif tag in {"p", "div", "section", "article", "li", "br", "hr"}:
            self._flush()

    def handle_endtag(self, tag):
        if tag in {"script", "style", "iframe", "svg", "object"} and self.skip_depth:
            self.skip_depth -= 1
            return
        if not self.skip_depth and tag in {"p", "div", "section", "article", "li"}:
            self._flush()

    def handle_data(self, data):
        if not self.skip_depth:
            self.text.append(data)

    def finish(self):
        self._flush()
        return self.blocks


def _json_list(value):
    if isinstance(value, list):
        return value
    try:
        parsed = json.loads(value or "[]")
        return parsed if isinstance(parsed, list) else []
    except (ValueError, TypeError):
        return []


def _blocks(post: dict, mode: str) -> tuple[list[dict], str]:
    from src.blog_content import normalize_blog_content

    norm_content = normalize_blog_content(post, mode=mode)
    blocks = []
    for b in norm_content.blocks:
        if b.get("type") == "img":
            blocks.append({"type": "img"})
        else:
            blocks.append({
                "type": "text",
                "jp": str(b.get("jp") or ""),
                "zh": str(b.get("zh") or ""),
            })
    return blocks, norm_content.actual_mode


def _local_image(path_value: str) -> Path | None:
    root = IMAGE_ROOT.resolve()
    candidate = Path(path_value)
    # 旧档案可能存绝对路径；也必须落在归档图片目录内。
    path = (candidate if candidate.is_absolute() else root / candidate).resolve()
    if not path.is_relative_to(root):
        raise CardExportError("博客图片归档不完整：本地图片路径无效")
    if not path.is_file():
        return None
    if path.stat().st_size > MAX_IMAGE_BYTES:
        raise CardExportError("博客中有图片过大，无法安全生成卡片")
    return path


def _remote_image_url(group_key: str, value: str) -> str:
    """只允许从对应坂道官方媒体域名补取归档中缺失的图片。"""
    base = _IMAGE_BASES.get(str(group_key or "").lower())
    if not base or not isinstance(value, str) or not value.strip() or len(value) > 2048:
        raise CardExportError("博客图片归档不完整：远程图片来源无法安全校验")
    try:
        url = urljoin(base, value.strip())
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower().rstrip(".")
        port = parsed.port
    except ValueError as exc:
        raise CardExportError("博客图片归档不完整：远程图片来源无法安全校验") from exc

    domain = _IMAGE_DOMAINS[str(group_key).lower()]
    official_host = host == domain or host.endswith(f".{domain}")
    # 日向坂历史文章中仍有两张图片使用 CMS 自有域名；仅接受其官方图片目录。
    hinata_cms_host = (
        str(group_key).lower() == "hinatazaka"
        and host == "smccms.jp"
        and parsed.path.startswith("/files/14/diary/official/member/")
    )
    if (
        parsed.scheme != "https"
        or port not in (None, 443)
        or parsed.username is not None
        or parsed.password is not None
        or not (official_host or hinata_cms_host)
    ):
        raise CardExportError("博客图片归档不完整：远程图片来源无法安全校验")
    return parsed._replace(fragment="").geturl()


async def _download_one_image(
    client: httpx.AsyncClient,
    url: str,
    destination: Path,
    group_key: str,
    semaphore: asyncio.Semaphore,
    byte_state: dict[str, int],
    byte_lock: asyncio.Lock,
) -> Path:
    async with semaphore:
        current_url = url
        for redirect_count in range(MAX_IMAGE_REDIRECTS + 1):
            temp_path = destination.with_suffix(".part")
            try:
                async with client.stream(
                    "GET",
                    current_url,
                    headers={"Referer": _IMAGE_BASES[group_key]},
                    timeout=httpx.Timeout(20.0, connect=5.0),
                    follow_redirects=False,
                ) as response:
                    if response.is_redirect:
                        location = response.headers.get("location")
                        if not location or redirect_count >= MAX_IMAGE_REDIRECTS:
                            raise CardExportError("博客图片归档不完整：官方图片源重定向异常")
                        current_url = _remote_image_url(group_key, urljoin(current_url, location))
                        continue
                    if response.status_code >= 300:
                        raise CardExportError("博客图片归档不完整：官方图片源暂时无法访问")
                    content_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
                    if not (content_type.startswith("image/") or content_type == "application/octet-stream"):
                        raise CardExportError("博客图片归档不完整：官方图片源未返回图片")
                    content_length = response.headers.get("content-length")
                    if content_length and int(content_length) > MAX_IMAGE_BYTES:
                        raise CardExportError("博客中有图片过大，无法安全生成卡片")

                    received = 0
                    with temp_path.open("wb") as output:
                        async for chunk in response.aiter_bytes(64 * 1024):
                            received += len(chunk)
                            if received > MAX_IMAGE_BYTES:
                                raise CardExportError("博客中有图片过大，无法安全生成卡片")
                            async with byte_lock:
                                if byte_state["total"] + len(chunk) > MAX_TOTAL_IMAGE_BYTES:
                                    raise CardExportError("博客图片总量过大，无法安全生成卡片")
                                byte_state["total"] += len(chunk)
                            output.write(chunk)
                    if received < 1:
                        raise CardExportError("博客图片归档不完整：官方图片源返回了空文件")
                    temp_path.replace(destination)
                    return destination
            except CardExportError:
                raise
            except (httpx.HTTPError, OSError, ValueError) as exc:
                raise CardExportError("博客图片暂时无法从官方图片源恢复，请稍后重试") from exc
            finally:
                temp_path.unlink(missing_ok=True)
    raise CardExportError("博客图片归档不完整：官方图片源重定向异常")


async def _download_remote_images(
    urls: list[str], directory: Path, group_key: str, *, client: httpx.AsyncClient | None = None,
) -> list[Path]:
    """把缺失图片临时下载到卡片任务目录，不修改博客归档数据库。"""
    normalized = [_remote_image_url(group_key, url) for url in urls]
    directory.mkdir(parents=True, exist_ok=True)
    semaphore = asyncio.Semaphore(4)
    byte_state = {"total": 0}
    byte_lock = asyncio.Lock()

    async def download(active_client: httpx.AsyncClient) -> list[Path]:
        return await gather_cancel_safe([
            _download_one_image(
                active_client, url, directory / f"{index:03d}.img", group_key,
                semaphore, byte_state, byte_lock,
            )
            for index, url in enumerate(normalized)
        ])

    if client is not None:
        return await download(client)
    limits = httpx.Limits(max_connections=4, max_keepalive_connections=4)
    async with httpx.AsyncClient(follow_redirects=False, limits=limits) as active_client:
        return await download(active_client)


def _image_data(path: Path) -> str:
    try:
        with Image.open(path) as source:
            if source.width * source.height > MAX_IMAGE_PIXELS:
                raise CardExportError("博客中有图片像素过大，无法安全生成卡片")
            source.thumbnail((900, 1800))
            output = BytesIO()
            source.convert("RGB").save(output, "JPEG", quality=86)
            return "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode("ascii")
    except (UnidentifiedImageError, OSError) as exc:
        raise CardExportError("博客图片文件损坏，无法生成完整卡片") from exc


def prepare_card(post: dict, mode: str, style: str = "classic") -> tuple[dict, list[Path | str], str]:
    if mode not in MODES:
        raise CardExportError("不支持的卡片语言模式")
    if style not in STYLES:
        raise CardExportError("不支持的卡片视觉风格")
    for field in ("content_json", "body_html", "body_text"):
        if len(str(post.get(field) or "")) > MAX_CONTENT_CHARS:
            raise CardExportError("博客正文过长，无法完整生成单张图片")
    paths_raw = _json_list(post.get("image_paths_json"))
    urls = _json_list(post.get("images_json"))
    count = max(len(paths_raw), len(urls))
    if count > MAX_IMAGES:
        raise CardExportError("博客图片过多，无法安全生成单张卡片")
    paths: list[Path | str] = []
    if urls:
        # 只有 URL 与本地路径完整一一对应时才使用归档文件；旧记录缺图或
        # 部分下载失败时，改从经过域名校验的官方媒体源重取整组图片，避免错位。
        if len(paths_raw) == len(urls):
            local_paths = [_local_image(str(value)) for value in paths_raw]
            if all(path is not None for path in local_paths):
                paths = [path for path in local_paths if path is not None]
        if not paths:
            paths = [_remote_image_url(post.get("group_key"), value) for value in urls]
    elif paths_raw:
        local_paths = [_local_image(str(value)) for value in paths_raw]
        if any(path is None for path in local_paths):
            raise CardExportError("博客图片归档不完整：缺少可恢复的图片文件")
        paths = [path for path in local_paths if path is not None]
    blocks, actual_mode = _blocks(post, mode)
    if not blocks:
        raise CardExportError("博客正文为空，无法生成卡片")
    if len(blocks) > 3000:
        raise CardExportError("博客段落过多，无法安全生成单张图片")
    if sum(block.get("type") == "img" for block in blocks) > len(paths):
        raise CardExportError("博客正文中的图片尚未完整归档")
    try:
        from src.webui_modules.theme_handlers import get_blog_card_footer
        footer_text = get_blog_card_footer()
    except Exception:
        footer_text = ""
    safe_post = {
        "group_key": post.get("group_key") or "",
        "author": post.get("author") or "",
        "title": post.get("title") or "",
        "title_zh": post.get("title_zh") or "",
        "date": post.get("date") or "",
        "translation_model": post.get("translation_model") or "",
        "footer_text": footer_text,
        "author_avatar_b64": "",  # 导出只用服务端受控头像查询
        "content_json": json.dumps(blocks, ensure_ascii=False),
    }
    fingerprint = {
        "version": TEMPLATE_VERSION,
        "id": post.get("id"),
        "mode": actual_mode,
        "style": style,
        "post": safe_post,
        "images": [
            ("url", source) if isinstance(source, str)
            else ("path", str(source), source.stat().st_size, source.stat().st_mtime_ns)
            for source in paths
        ],
    }
    key = hashlib.sha256(json.dumps(fingerprint, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return safe_post, paths, f"{key}:{actual_mode}"


async def _render(
    safe_post: dict, paths: list[Path], mode: str, destination: Path, style: str = "classic",
) -> None:
    from playwright.async_api import async_playwright

    image_data = [_image_data(path) for path in paths]
    html = _generate_html(safe_post, image_data, mode=mode, export=True, style=style)
    destination.parent.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            args=["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"]
        )
        try:
            page = await browser.new_page(viewport={"width": 900, "height": 1000}, device_scale_factor=1)
            await page.route("**/*", lambda route: route.abort())
            await page.set_content(html, wait_until="load", timeout=30_000)
            await page.locator("#cardContainer img").evaluate_all(
                "imgs => Promise.all(imgs.map(img => img.decode().catch(() => null)))"
            )
            dimensions = await page.locator("#cardContainer").evaluate(
                "el => { const r = el.getBoundingClientRect(); return { width: Math.ceil(r.width), height: Math.ceil(Math.max(r.height, el.scrollHeight)) }; }"
            )
            width, height = int(dimensions["width"]), int(dimensions["height"])
            if width < 1 or height < 1 or height > MAX_CARD_HEIGHT or width * height > MAX_CARD_PIXELS:
                raise CardExportError("内容过长，无法完整生成单张图片")
            chunk = await page.locator("#cardContainer").screenshot(
                type="png", animations="disabled", timeout=60_000,
            )
            with Image.open(BytesIO(chunk)) as screenshot:
                if abs(screenshot.width - width) > 2 or abs(screenshot.height - height) > 4:
                    raise CardExportError("卡片高度不完整，已取消下载，请重试")
                result = screenshot.convert("RGB")
            tmp = destination.with_suffix(".tmp.jpg")
            try:
                result.save(tmp, "JPEG", quality=86, optimize=True)
                tmp.replace(destination)
            finally:
                tmp.unlink(missing_ok=True)
        finally:
            await browser.close()


async def _render_with_remote_images(
    safe_post: dict, sources: list[Path | str], mode: str, destination: Path, temp_dir: Path,
    style: str = "classic",
) -> None:
    group_key = str(safe_post.get("group_key") or "").lower()
    remote_urls = [source for source in sources if isinstance(source, str)]
    if not remote_urls:
        await _render(
            safe_post, [source for source in sources if isinstance(source, Path)], mode, destination, style=style,
        )
        return

    remote_paths = await _download_remote_images(remote_urls, temp_dir, group_key)
    path_iter = iter(remote_paths)
    resolved = [next(path_iter) if isinstance(source, str) else source for source in sources]
    await _render(
        safe_post, [path for path in resolved if isinstance(path, Path)], mode, destination, style=style,
    )


_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="blog-card-download")
_lock = threading.Lock()
_jobs: dict[str, dict] = {}
_key_jobs: dict[str, str] = {}
_recent_requests: dict[str, deque[float]] = defaultdict(deque)
_last_cache_cleanup = 0.0


def _clean_cache(now: float) -> None:
    global _last_cache_cleanup
    if now - _last_cache_cleanup < 3600:
        return
    _last_cache_cleanup = now
    if not CARD_DIR.is_dir():
        return
    active = {job["key"] for job in _jobs.values() if job["status"] in {"queued", "rendering"}}
    files = []
    for path in CARD_DIR.glob("*.jpg"):
        try:
            st = path.stat()
            if path.stem not in active:
                files.append((path, st.st_mtime, st.st_size))
        except OSError:
            continue
    total = sum(size for _, _, size in files)
    for path, modified, size in sorted(files, key=lambda row: row[1]):
        if time.time() - modified > 14 * 86400 or total > 512 * 1024 * 1024:
            try:
                path.unlink()
                total -= size
            except OSError:
                pass


def _clean_jobs(now: float) -> None:
    for job_id, job in list(_jobs.items()):
        if job["status"] in {"ready", "failed"} and now - job["updated"] > JOB_TTL_SECONDS:
            _jobs.pop(job_id, None)
            if _key_jobs.get(job["key"]) == job_id:
                _key_jobs.pop(job["key"], None)


def submit(post: dict, mode: str, client_id: str, style: str = "classic") -> tuple[dict, int]:
    safe_post, paths, fingerprint = prepare_card(post, mode, style=style)
    key, actual_mode = fingerprint.split(":", 1)
    destination = CARD_DIR / f"{key}.jpg"
    if destination.is_file() and destination.stat().st_size > 0:
        return {"ok": True, "status": "ready", "job_id": key}, 200
    if not is_playwright_available():
        raise CardExportError("服务器尚未安装卡片渲染组件")
    now = time.monotonic()
    with _lock:
        _clean_jobs(now)
        _clean_cache(now)
        existing_id = _key_jobs.get(key)
        if existing_id and _jobs[existing_id]["status"] in {"queued", "rendering"}:
            return {"ok": True, "status": _jobs[existing_id]["status"], "job_id": existing_id}, 202
        history = _recent_requests[client_id]
        while history and now - history[0] > 600:
            history.popleft()
        if len(history) >= 4:
            raise CardExportError("生成请求过于频繁，请十分钟后重试")
        pending = sum(j["status"] in {"queued", "rendering"} for j in _jobs.values())
        if pending >= 4:
            raise CardExportError("卡片生成任务较多，请稍后重试")
        history.append(now)
        job_id = uuid.uuid4().hex
        _jobs[job_id] = {"status": "queued", "key": key, "updated": now, "error": ""}
        _key_jobs[key] = job_id
        _executor.submit(_run_job, job_id, safe_post, paths, actual_mode, destination, style)
    return {"ok": True, "status": "queued", "job_id": job_id}, 202


def _run_job(
    job_id: str, post: dict, paths: list[Path | str], mode: str, destination: Path, style: str = "classic",
) -> None:
    with _lock:
        _jobs[job_id]["status"] = "rendering"
    try:
        CARD_DIR.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="blog-card-", dir=CARD_DIR) as temp_dir:
            asyncio.run(asyncio.wait_for(
                _render_with_remote_images(post, paths, mode, destination, Path(temp_dir), style=style),
                timeout=90,
            ))
        status, error = "ready", ""
    except CardExportError as exc:
        status, error = "failed", str(exc)
    except (Exception, asyncio.TimeoutError):
        status, error = "failed", "卡片生成失败或超时，请稍后重试"
    with _lock:
        _jobs[job_id].update(status=status, error=error, updated=time.monotonic())


def status(job_id: str) -> dict | None:
    if len(job_id) != 32 or any(c not in "0123456789abcdef" for c in job_id):
        return None
    with _lock:
        job = _jobs.get(job_id)
        if not job:
            return None
        return {"ok": True, "status": job["status"], "error": job["error"], "job_id": job_id}


def ready_file(job_id: str) -> Path | None:
    info = status(job_id)
    if info and info["status"] == "ready":
        with _lock:
            key = _jobs[job_id]["key"]
        path = CARD_DIR / f"{key}.jpg"
        return path if path.is_file() else None
    # 缓存命中返回内容哈希，不在内存 job 列表中。
    if len(job_id) == 64 and all(c in "0123456789abcdef" for c in job_id):
        path = CARD_DIR / f"{job_id}.jpg"
        return path if path.is_file() else None
    return None
