"""`python -m dclip serve [--fake] [--port N] [--root THƯ_MỤC]`: chạy máy chủ web cục bộ."""

from __future__ import annotations

import argparse
import os
from pathlib import Path


def _root(arg: str | None) -> Path:
    return Path(arg or os.environ.get("DCLIP_ROOT") or Path.cwd()).resolve()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dclip", description="DClip — làm video tổng hợp clip + bình luận.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="Chạy máy chủ web cục bộ (mở bằng trình duyệt).")
    serve.add_argument("--fake", action="store_true", help="Chế độ giả: AI, giọng, mạng và CapCut đều giả.")
    serve.add_argument("--port", type=int, default=None)
    serve.add_argument("--root", default=None, help="Thư mục chứa config.yaml và .env (mặc định: thư mục hiện tại).")
    args = parser.parse_args(argv)

    import uvicorn

    from dclip.config import load_config
    from dclip.log import setup_logging
    from dclip.web import create_app

    cfg = load_config(_root(args.root))
    setup_logging(cfg.data_dir() / "log")
    fakes = None
    if args.fake:
        from dclip.fake import fakes as make_fakes

        fakes = make_fakes(cfg)
    port = args.port or int(cfg.raw.get("port") or 8790)
    print(f"DClip chạy ở http://127.0.0.1:{port}" + ("  (CHẾ ĐỘ GIẢ)" if fakes else ""), flush=True)
    uvicorn.run(create_app(cfg, fakes=fakes), host="127.0.0.1", port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
