# 测试编写与 CI 边界规范 (Testing Guidelines)

本规范适用于所有新增或修改的后端（`tests/`）、浏览器回归与前端（`frontend/`）测试。仓库中的自动化守卫测试 [`tests/test_testing_guidelines_contract.py`](../tests/test_testing_guidelines_contract.py) 会在每次 PR 的高速单测中自动校验核心红线。

---

## 1. 测试分层与 Marker 边界

本仓库通过 `pytest.ini` 启用 `--strict-markers`，将 Python 测试严格划分为两层：

| 层级 | Marker | 运行环境 | 适用场景 |
|------|--------|----------|----------|
| **默认单测 / 集成测试** | 无（`not browser`） | CI `test` Job（Python 3.10 + 3.12 矩阵，**不安装** Playwright 浏览器与 CJK 字体，启用 `pytest-xdist -n auto` 并行） | 纯逻辑单测、SQLite/文件系统测试、FastAPI `TestClient`、本地 `ThreadingHTTPServer` 契约测试、mock 后的路由与调度测试 |
| **浏览器 / 视觉 / 渲染测试** | `@pytest.mark.browser` | CI `browser-tests` Job（仅 Python 3.12，带 `~/.cache/ms-playwright` 缓存与 CJK 字体） | 任何依赖真实 Headless Chromium 的 DOM/交互测试、视觉截图回归、博客/社媒卡片真实渲染测试 |

**硬性规则：**
- **纯浏览器文件**（文件内全部用例都启动 Chromium）：在文件顶部声明模块级 `pytestmark = pytest.mark.browser`。
- **混合文件**（同时含纯单测和少量浏览器用例）：仅在真正依赖 Chromium 的测试函数上加 `@pytest.mark.browser`，让其余纯单测留在高速并行单测层。
- **Vue 3 V2 前端测试**放在 `frontend/src/**/__tests__/*.spec.ts`，由 `npm run test`（Vitest + happy-dom）独立门禁执行，不依赖 Playwright。

---

## 2. Playwright 浏览器复用红线（严禁每用例冷启动）

- **禁止**在任何 `tests/test_*.py` 中直接调用 `sync_playwright()` 或 `chromium.launch(...)`。
- **必须**注入 [`tests/conftest.py`](../tests/conftest.py) 提供的模块级共享 fixture `chromium_browser`：

```python
import pytest

pytestmark = pytest.mark.browser


def test_example_ui_behavior(admin_static_server, chromium_browser):
    context = chromium_browser.new_context(
        viewport={"width": 1280, "height": 800},
        color_scheme="dark",
    )
    try:
        page = context.new_page()
        ...
    finally:
        context.close()
```

- 每个用例必须通过 `chromium_browser.new_context(...)` 隔离 cookie / `localStorage` / 视口 / 主题，并在 `finally`（或 `with contextlib.closing(...)`）中关闭 `context`。
- **禁止**在用例中调用 `chromium_browser.close()`——共享浏览器由 `conftest.py` 在模块结束时统一销毁（同时清理 `sync_playwright()` 内部事件循环，避免与 `@pytest.mark.asyncio` 冲突）。

---

## 3. 禁止单测真实外网与长休眠

- **禁止真实外网请求**：任何会触发外部 HTTP/DNS 探测的路径（如 `system_handlers.probe_proxy_targets_async`、`fetch_members_payload_async`、第三方平台 API）在单测中**必须** mock 掉，严禁依赖公网连通性。
- **禁止多秒真实 `sleep`**：涉及限流间隔（如 `cfg.GEMINI_MIN_INTERVAL`）或指数退避重试的逻辑，在测试中应通过 `monkeypatch` 将间隔置 `0` 或替换 `asyncio.sleep` / 虚拟时钟，不要让单测在墙钟时间里白白等待数秒。
- **超时/取消类测试**：超时阈值应设为毫秒级（如 `0.01s`~`0.05s`），配合 `asyncio.Event` 确定性同步，不要依赖 `sleep(1)` 猜时序。

---

## 4. 并行安全（`pytest-xdist -n auto`）

CI 中非浏览器测试默认多进程并行执行，所有单测必须满足进程间隔离：
- **文件与数据库**：一律使用 pytest 内置 `tmp_path` fixture，禁止写入仓库根目录的 `data/`、`logs/` 或修改真实 `config/config.json`。
- **本地监听端口**：测试用 `ThreadingHTTPServer` / `HTTPServer` / `uvicorn` 一律绑定 `("127.0.0.1", 0)` 动态端口，禁止硬编码 `46046` / `46047` 等固定端口。
- **全局状态**：修改 `src.config.config` 或模块级单例（如 `_auth_conn`、缓存字典、冷却表）必须通过 `monkeypatch` 或 `try/finally` 完整还原。

---

## 5. Pytest 断言规范与 CI 门禁纪律

- **必须使用真实 `assert` / `pytest.raises`**：禁止编写只打印 `✗` 或累加全局计数器 `failed += 1` 却不抛 `AssertionError` 的自定义 `check()` 辅助函数（否则在 `pytest` 下会静默假通过）。
- **禁止在 `.github/workflows/ci.yml` 中新增单文件脚本步骤**：不要添加 `python tests/test_xxx.py` 或单独的 `pytest tests/test_xxx.py` step，所有测试统一由 `pytest -m "not browser"` 或 `pytest -m browser` 自动发现并只执行一次。
- **新增测试文件命名**：统一命名为 `tests/test_<module_or_feature>.py`，无需再写 `if __name__ == "__main__": main()` 兼容入口。

---

## 6. 常用本地验证命令

```bash
# 1. 日常开发高速单测（无需 Playwright，支持并行）
pytest -m "not browser" -n auto

# 2. 浏览器交互与视觉回归测试
pytest -m browser
# （安装 pytest-xdist 时可按模块并行加速：pytest -m browser -n 2 --dist loadfile）
# （Linux / 跨平台比对 Windows 基线时可加 ADMIN_VISUAL_MAX_RATIO=0.60）

# 3. 仅验证测试规范守卫契约
pytest tests/test_testing_guidelines_contract.py

# 4. 静态检查
ruff check .
pyright
python -m compileall -q src config tools tests main.py

# 5. Vue 3 V2 前端检查
cd frontend && npm run typecheck && npm run test && npm run build
```
