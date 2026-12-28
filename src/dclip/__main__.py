"""`python -m dclip app|serve [--fake] [--port N] [--root THƯ_MỤC]`.

`app`: mở DClip trong cửa sổ riêng (đóng cửa sổ là tắt). `serve`: chỉ chạy máy chủ web, mở bằng trình duyệt.
`shortcut`: tạo lối tắt DClip trên Desktop và Start Menu. `setup`: chuẩn bị máy mới (Cai-dat.cmd gọi).
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def _root(arg: str | None) -> Path:
    return Path(arg or os.environ.get("DCLIP_ROOT") or Path.cwd()).resolve()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dclip", description="DClip — làm video tổng hợp clip + bình luận.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    app = sub.add_parser("app", help="Mở DClip trong cửa sổ riêng.")
    app.add_argument("--fake", action="store_true", help="Chế độ giả: AI, giọng, mạng và CapCut đều giả.")
    app.add_argument("--port", type=int, default=None)
    app.add_argument("--root", default=None, help="Thư mục chứa config.yaml và .env (mặc định: thư mục hiện tại).")
    shortcut = sub.add_parser("shortcut", help="Tạo lối tắt DClip trên Desktop và Start Menu.")
    shortcut.add_argument("--root", default=None)
    setup = sub.add_parser("setup", help="Chuẩn bị máy mới: skill, thư mục dữ liệu, kênh trống.")
    setup.add_argument("--root", default=None)
    setup.add_argument("--data", default=None, help="Thư mục dữ liệu (mặc định: ổ cứng nhiều chỗ trống nhất).")
    serve = sub.add_parser("serve", help="Chạy máy chủ web cục bộ (mở bằng trình duyệt).")
    serve.add_argument("--fake", action="store_true", help="Chế độ giả: AI, giọng, mạng và CapCut đều giả.")
    serve.add_argument("--port", type=int, default=None)
    serve.add_argument("--root", default=None, help="Thư mục chứa config.yaml và .env (mặc định: thư mục hiện tại).")
    args = parser.parse_args(argv)
    from dclip.tools import use_bundled

    use_bundled()
    if hasattr(sys.stdout, "reconfigure"):  # cửa sổ lệnh cp1252 không in được tiếng Việt
        sys.stdout.reconfigure(errors="replace")
    if args.cmd == "setup":
        from dclip import newpc
        from dclip.config import load_config

        root = _root(args.root)
        lines = newpc.prepare(root, data=Path(args.data) if args.data else None)
        print("\n".join(lines + newpc.report(load_config(root))))
        return 0
    if args.cmd in ("app", "shortcut"):
        from dclip import desktop

        root = _root(args.root)
        if args.cmd == "shortcut":
            icon = desktop.create_shortcuts(root)
            print(f"Đã tạo lối tắt DClip trên Desktop và Start Menu (biểu tượng {icon.name}).")
            return 0
        from dclip.config import load_config

        try:
            port = args.port or int(load_config(root).raw.get("port") or 8790)
            return desktop.run_app(root, port=port, fake=args.fake)
        except Exception:  # chạy bằng pythonw không có cửa sổ lệnh: ghi lỗi ra file và báo bằng hộp thoại
            import traceback

            path = desktop.log_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as f:
                f.write(traceback.format_exc() + "\n")
            desktop.message_box(f"DClip gặp lỗi khi mở. Chi tiết ghi trong {path}")
            return 1

    import uvicorn

    from dclip.config import load_config
    from dclip.log import setup_logging
    from dclip.web import create_app

    cfg = load_config(_root(args.root))
    if args.fake:
        from dclip.fake import own_data

        cfg = own_data(cfg)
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
