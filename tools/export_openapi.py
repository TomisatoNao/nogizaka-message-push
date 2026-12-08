"""tools/export_openapi.py — 离线导出 FastAPI OpenAPI 3.1 JSON 契约。

用法：
    python tools/export_openapi.py                         # 输出到 stdout
    python tools/export_openapi.py -o /tmp/openapi.json    # 写入指定路径
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def build_openapi_schema() -> dict:
    from src.webui_modules.asgi_app import create_fastapi_app

    app = create_fastapi_app()
    return app.openapi()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export Sakamichi WebUI OpenAPI schema.")
    parser.add_argument("-o", "--output", default="", help="Optional output file path")
    args = parser.parse_args(argv)

    payload = json.dumps(build_openapi_schema(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload, encoding="utf-8")
    else:
        sys.stdout.write(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
