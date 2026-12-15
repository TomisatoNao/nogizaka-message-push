# ============================================================
# test_storage_proxy.py — 存储监控与网络代理单元测试
# ============================================================
import json
import os
import unittest
from http.server import HTTPServer
from pathlib import Path
import sys
from threading import Thread
import urllib.request
import urllib.error

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from unittest.mock import patch
from src.utils import format_bytes, get_storage_breakdown
import src.config.config as cfg
from src.webui import _Handler


class TestStorageProxy(unittest.TestCase):

    def test_format_bytes(self):
        self.assertEqual(format_bytes(0), "0 B")
        self.assertEqual(format_bytes(512), "512 B")
        self.assertEqual(format_bytes(1024), "1.0 KB")
        self.assertEqual(format_bytes(1536), "1.5 KB")
        self.assertEqual(format_bytes(1048576), "1.0 MB")
        self.assertEqual(format_bytes(1073741824), "1.0 GB")
        self.assertEqual(format_bytes(1099511627776), "1.0 TB")

    def test_get_storage_breakdown(self):
        st = get_storage_breakdown(force_refresh=True)
        self.assertIn("disk", st)
        self.assertIn("total_bytes", st["disk"])
        self.assertIn("free_bytes", st["disk"])
        self.assertIn("used_percent", st["disk"])

        self.assertIn("app_total", st)
        self.assertIn("bytes", st["app_total"])
        self.assertIn("human", st["app_total"])

        self.assertIn("categories", st)
        for cat in ("message_media", "blog_images", "social_media", "live_recordings", "databases", "logs"):
            self.assertIn(cat, st["categories"])
            self.assertIn("bytes", st["categories"][cat])
            self.assertIn("human", st["categories"][cat])
            self.assertIn("count", st["categories"][cat])

    def test_proxy_config_resolution(self):
        # 确保 PROXY 属性在 config 模块中存在
        self.assertTrue(hasattr(cfg, "PROXY"))
        # 模拟环境变量回退
        orig_proxy = os.environ.get("HTTP_PROXY")
        try:
            os.environ["HTTP_PROXY"] = "http://127.0.0.1:8888"
            c = cfg._load_config()
            self.assertIn("proxy", c)
            self.assertTrue(len(c["proxy"]) > 0)
        finally:
            if orig_proxy is not None:
                os.environ["HTTP_PROXY"] = orig_proxy
            else:
                os.environ.pop("HTTP_PROXY", None)

    def test_webui_storage_and_proxy_endpoints(self):
        server = HTTPServer(("127.0.0.1", 0), _Handler)
        port = server.server_address[1]
        t = Thread(target=server.serve_forever, daemon=True)
        t.start()

        orig_auth = getattr(cfg, "AUTH_ENABLED", False)
        cfg.AUTH_ENABLED = False

        try:
            # 1. 测试 GET /api/system/storage
            url_storage = f"http://127.0.0.1:{port}/api/system/storage"
            req = urllib.request.Request(url_storage)
            with urllib.request.urlopen(req) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(data.get("ok"))
                self.assertIn("storage", data)
                self.assertIn("disk", data["storage"])

            # 2. 测试 POST /api/system/proxy/test（mock 底层网络探测，避免单测访问公网）
            async def _fake_probe_proxy_targets(proxy_url: str) -> dict:
                return {
                    "ok": True,
                    "proxy_used": proxy_url or "直连 (未配置代理)",
                    "results": [
                        {"name": "Sakurazaka", "ok": True, "status": 200, "latency_ms": 12},
                        {"name": "Nogizaka", "ok": True, "status": 200, "latency_ms": 15},
                        {"name": "Telegram", "ok": True, "status": 200, "latency_ms": 18},
                        {"name": "Google", "ok": True, "status": 200, "latency_ms": 20},
                    ],
                }

            url_proxy = f"http://127.0.0.1:{port}/api/system/proxy/test"
            payload = json.dumps({"proxy": ""}).encode("utf-8")
            req = urllib.request.Request(url_proxy, data=payload, headers={"Content-Type": "application/json"})
            with patch(
                "src.webui_modules.system_handlers.probe_proxy_targets_async",
                side_effect=_fake_probe_proxy_targets,
            ):
                with urllib.request.urlopen(req) as resp:
                    self.assertEqual(resp.status, 200)
                    data = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(data.get("ok"))
                    self.assertIn("results", data)
                    self.assertEqual(len(data["results"]), 4)

            # 3. 测试 POST /api/system/storage/clean
            url_clean = f"http://127.0.0.1:{port}/api/system/storage/clean"
            payload_clean = json.dumps({"category": "live_recordings"}).encode("utf-8")
            req = urllib.request.Request(url_clean, data=payload_clean, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(data.get("ok"))
                self.assertIn("msg", data)

        finally:
            cfg.AUTH_ENABLED = orig_auth
            server.shutdown()
            server.server_close()

    def test_storage_breakdown_single_flight_and_cache(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        import src.utils as utils

        scan_count = 0
        scan_lock = threading.Lock()
        first_entered = threading.Event()
        release_scan = threading.Event()

        def _fake_compute():
            nonlocal scan_count
            with scan_lock:
                scan_count += 1
            first_entered.set()
            release_scan.wait(timeout=2.0)
            return {
                "disk": {"total_bytes": 1000, "total_human": "1000 B", "used_bytes": 100, "used_human": "100 B", "free_bytes": 900, "free_human": "900 B", "used_percent": 10.0},
                "app_total": {"bytes": 42, "human": "42 B"},
                "categories": {},
                "updated_at": 123456.0,
            }

        with utils._storage_cond:
            orig_cache = dict(utils._storage_cache)
            orig_mono = utils._storage_cache_mono
            orig_started = utils._storage_last_scan_started_mono
            orig_seq = utils._storage_scan_seq
            orig_scanning = utils._storage_scanning
            utils._storage_cache = {}
            utils._storage_cache_mono = 0.0
            utils._storage_last_scan_started_mono = 0.0
            utils._storage_scanning = False

        try:
            with patch("src.utils._compute_storage_breakdown", side_effect=_fake_compute):
                with ThreadPoolExecutor(max_workers=6) as pool:
                    futures = [pool.submit(get_storage_breakdown, False) for _ in range(6)]
                    self.assertTrue(first_entered.wait(timeout=1.0))
                    release_scan.set()
                    results = [f.result(timeout=3.0) for f in futures]

                self.assertEqual(scan_count, 1)
                self.assertTrue(all(r["app_total"]["bytes"] == 42 for r in results))

                # Within 60s TTL -> 0 extra scans
                cached = get_storage_breakdown(False)
                self.assertEqual(cached["app_total"]["bytes"], 42)
                self.assertEqual(scan_count, 1)

                # force_refresh=True triggers fresh scan
                refreshed = get_storage_breakdown(True)
                self.assertEqual(refreshed["app_total"]["bytes"], 42)
                self.assertEqual(scan_count, 2)
        finally:
            with utils._storage_cond:
                utils._storage_cache = orig_cache
                utils._storage_cache_mono = orig_mono
                utils._storage_last_scan_started_mono = orig_started
                utils._storage_scan_seq = orig_seq
                utils._storage_scanning = orig_scanning
                utils._storage_cond.notify_all()


if __name__ == "__main__":
    unittest.main()
