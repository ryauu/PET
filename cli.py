"""Thin interactive CLI for my_pet."""

from __future__ import annotations

import argparse
import sys

from core.engine import Engine
from storage import db


def _configure_utf8_stdio() -> None:
    """Ensure UTF-8 console encoding on Windows when supported."""
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def handle_line(conn, line: str) -> tuple[str, bool]:
    """Compatibility helper for single-line dispatch."""
    reply = Engine(conn).handle(line)
    return reply.text, reply.exit


def _format_debug_status(engine: Engine) -> str:
    level = engine.get_study_energy()
    tired_suffix = " (đang mệt)" if engine.is_tired() else ""
    st = engine.get_stress_state()
    stress = float(st["level"])
    hurt = float(st["hurt"])
    scar = float(st["scar"])
    tier = engine.get_stress_tier()
    tier_labels = {"buon": " (buồn)", "tui": " (tủi)", "doi": " (dỗi)"}
    stress_suffix = tier_labels.get(tier, "")
    return (
        f"[năng lượng: {level:.1f}/100{tired_suffix} | "
        f"stress: {stress:.1f}/100{stress_suffix} | "
        f"hurt: {hurt:.1f} | scar: {scar:.1f}]"
    )


def main(argv: list[str] | None = None) -> None:
    """Run the interactive REPL."""
    _configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="my_pet CLI")
    parser.add_argument(
        "--db",
        default=None,
        help="Đường dẫn tới file SQLite DB (mặc định đọc từ config.json)",
    )
    parser.add_argument(
        "--debug",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Bật/tắt chế độ hiển thị số liệu debug (mặc định đọc từ config.json)",
    )
    args = parser.parse_args(argv)
    debug = db.get_debug_flag() if args.debug is None else args.debug

    conn = db.connect(args.db)
    try:
        db.init_schema(conn)
        engine = Engine(conn, debug=debug)
        print("my_pet sẵn sàng. Nhập 'thoát' để dừng.")
        if engine.debug:
            print(_format_debug_status(engine))
        while True:
            try:
                line = input("> ")
            except (EOFError, KeyboardInterrupt):
                print("\nTạm biệt!")
                break

            reply = engine.handle(line)
            if reply.text:
                print(reply.text)
            if engine.debug and not reply.exit:
                print(_format_debug_status(engine))
            if reply.exit:
                break
    finally:
        conn.close()


if __name__ == "__main__":
    main()
