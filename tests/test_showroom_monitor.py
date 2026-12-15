"""SHOWROOM live monitoring and lossless recording unit tests."""

from __future__ import annotations

from pathlib import Path

from src.social.fetchers.showroom_fetcher import ShowroomFetcher
from src.social.formatter import build_live_end_message, build_live_start_message, platform_label
from src.social.models import Post
from src.social.showroom_api import (
    ShowroomApi,
    normalize_room_slug,
    select_best_stream_url,
)
from src.social.store import SocialStore


def test_normalize_room_slug_and_select_best_stream():
    assert normalize_room_slug("46_tomisatonao") == "46_tomisatonao"
    assert normalize_room_slug("https://www.showroom-live.com/r/46_tomisatonao?from=top") == "46_tomisatonao"
    assert normalize_room_slug("/r/46_inoue_nagi/") == "46_inoue_nagi"
    assert normalize_room_slug("@46_iokimao") == "46_iokimao"
    assert normalize_room_slug("invalid slug with spaces") == ""

    url = select_best_stream_url(
        [
            {"type": "hls_all", "url": "https://cdn.example/all.m3u8", "quality": 200},
            {"type": "hls", "url": "https://cdn.example/low.m3u8", "quality": 300},
            {"type": "hls", "url": "https://cdn.example/high.m3u8", "quality": 1000, "is_default": True},
            {"type": "audio_only", "url": "https://cdn.example/audio.m3u8", "quality": 9999},
        ]
    )
    assert url == "https://cdn.example/high.m3u8"


def test_showroom_api_parses_live_status_and_stream(monkeypatch):
    api = ShowroomApi(timeout=5)

    def fake_get(url, params=None, **_kwargs):
        class _Resp:
            def __init__(self, code, data):
                self.status_code = code
                self._data = data

            def json(self):
                return self._data

        if "room/status" in url:
            return _Resp(
                200,
                {
                    "is_live": True,
                    "room_id": 500123,
                    "room_name": "冨里奈央 Room",
                    "live_id": 998877,
                    "started_at": 1797200000,
                    "image_s": "https://static.showroom-live.com/thumb.jpg",
                },
            )
        return _Resp(
            200,
            {
                "streaming_url_list": [
                    {"type": "hls", "url": "https://hls.showroom.test/live.m3u8", "quality": 1000}
                ]
            },
        )

    monkeypatch.setattr(api._session, "get", fake_get)
    state = api.probe_live("https://www.showroom-live.com/r/46_tomisatonao")
    assert state["is_live"] is True
    assert state["room_slug"] == "46_tomisatonao"
    assert state["room_id"] == "500123"
    assert state["live_id"] == "998877"
    assert api.fetch_stream_url("500123") == "https://hls.showroom.test/live.m3u8"


def test_showroom_fetcher_detects_live_starts_recorder_and_dedups(monkeypatch, tmp_path: Path):
    store = SocialStore(str(tmp_path / "social.db"))
    started_recorders: list[object] = []

    class _FakeRecorder:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self._alive = True

        def start(self):
            started_recorders.append(self)

        def is_alive(self):
            return self._alive

        def stop(self, reason=""):
            self._alive = False

    monkeypatch.setattr("src.social.fetchers.showroom_fetcher.LiveRecorder", _FakeRecorder)

    cfg = {
        "platforms": {
            "showroom": {
                "enabled": True,
                "accounts": ["https://www.showroom-live.com/r/46_tomisatonao"],
                "record_enabled": True,
                "output_dir": str(tmp_path / "rec"),
            }
        },
        "monitor": [
            {"name": "冨里 奈央", "social": {"showroom": "46_tomisatonao"}},
            {"name": "井上 和", "social": {"live": "46_inouenagi"}},
        ],
    }
    fetcher = ShowroomFetcher(cfg, store=store)
    assert fetcher.accounts == ["46_tomisatonao", "46_inouenagi"]
    assert fetcher.member_name("46_tomisatonao") == "冨里 奈央"
    assert fetcher.member_name("46_inouenagi") == "井上 和"

    monkeypatch.setattr(
        fetcher._api,
        "probe_live",
        lambda slug: {
            "is_live": slug == "46_tomisatonao",
            "room_slug": slug,
            "room_id": "500123",
            "room_name": "冨里奈央（乃木坂46）",
            "live_id": "998877",
            "started_at": 1797200000.0,
            "image_url": "https://img.test/cover.jpg",
            "live_url": f"https://www.showroom-live.com/r/{slug}",
        },
    )
    monkeypatch.setattr(fetcher._api, "fetch_stream_url", lambda _rid: "https://hls.test/stream.m3u8")

    try:
        posts = fetcher.fetch()
        assert len(posts) == 1
        post = posts[0]
        assert post.platform == "showroom"
        assert post.extra["member_name"] == "冨里 奈央"
        assert "SHOWROOM 开播提醒" in post.text
        assert "已开启自动录制" in post.text
        assert len(started_recorders) == 1
        assert started_recorders[0].kwargs["initial_stream_url"] == "https://hls.test/stream.m3u8"

        # Simulate confirmed delivery of live_start
        fetcher.mark_synced([post])
        # Second poll while recording must NOT emit duplicate alert or start second recorder
        assert fetcher.fetch() == []
        assert len(started_recorders) == 1
    finally:
        store.close()


def test_showroom_formatter_labels():
    start_msg = build_live_start_message(
        author="冨里 奈央",
        start_time="2026-12-14 01:00:00 JST",
        live_url="https://www.showroom-live.com/r/46_tomisatonao",
        platform="SHOWROOM",
        recording=False,
    )
    assert "SHOWROOM 开播提醒" in start_msg
    assert "直播进行中" in start_msg

    end_msg = build_live_end_message(
        author="冨里 奈央",
        start_time="01:00",
        end_time="02:00",
        duration="1h 00m 00s",
        size="512.0 MB",
        save_path="recordings/showroom/46_tomisatonao",
        part_count=2,
        platform="SHOWROOM",
    )
    assert "SHOWROOM 直播录制完成" in end_msg
    assert platform_label(Post(platform="showroom", post_id="1", author="a")) == "📺 SHOWROOM"


def test_live_recorder_ffmpeg_passes_proxy_and_platform_referer(monkeypatch, tmp_path):
    import subprocess
    from unittest.mock import MagicMock

    from src.social.live_recorder import LiveRecorder

    captured: list[tuple[list[str], dict[str, str] | None]] = []

    class FakeProc:
        returncode = 0

        def poll(self):
            return 0

        def communicate(self):
            return (b"", b"")

    def fake_popen(cmd, **kwargs):
        captured.append((list(cmd), kwargs.get("env")))
        return FakeProc()

    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    dl = MagicMock()
    dl.ffmpeg_path.return_value = "ffmpeg"
    dl.proxy = "http://127.0.0.1:7890"
    store = MagicMock()

    sr_recorder = LiveRecorder(
        platform="showroom",
        account="46_endosakura",
        display_name="遠藤さくら",
        room_id="199902",
        live_url="https://www.showroom-live.com/r/46_endosakura",
        title="showroom live",
        config={"proxy": "http://127.0.0.1:7890"},
        platform_cfg={"output_dir": str(tmp_path / "sr")},
        downloader=dl,
        store=store,
        session_key="sr_1",
        session={"output_dir": str(tmp_path / "sr_sess"), "started_at": 1700000000},
    )
    sr_recorder._run_ffmpeg("https://cdn.example.com/live.m3u8", 0, "mp4")

    sr_cmd, sr_env = captured[-1]
    hdr_idx = sr_cmd.index("-headers")
    assert "https://www.showroom-live.com/" in sr_cmd[hdr_idx + 1]
    assert "tiktok.com" not in sr_cmd[hdr_idx + 1]
    assert sr_env is not None
    assert sr_env["http_proxy"] == "http://127.0.0.1:7890"
    assert sr_env["https_proxy"] == "http://127.0.0.1:7890"
    assert sr_env["HTTP_PROXY"] == "http://127.0.0.1:7890"
    assert sr_env["HTTPS_PROXY"] == "http://127.0.0.1:7890"

    dl.proxy = ""
    tt_recorder = LiveRecorder(
        platform="tiktok_live",
        account="demo",
        display_name="Demo",
        room_id="1",
        live_url="https://www.tiktok.com/@demo/live",
        title="tt live",
        config={},
        platform_cfg={"output_dir": str(tmp_path / "tt")},
        downloader=dl,
        store=store,
        session_key="tt_1",
        session={"output_dir": str(tmp_path / "tt_sess"), "started_at": 1700000000},
    )
    tt_recorder._run_ffmpeg("https://cdn.example.com/tt.flv", 0, "mp4")
    tt_cmd, tt_env = captured[-1]
    tt_hdr_idx = tt_cmd.index("-headers")
    assert "https://www.tiktok.com/" in tt_cmd[tt_hdr_idx + 1]
    assert tt_env is None
