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


def main(argv: list[str] | None = None) -> None:
    """Run the interactive REPL."""
    _configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="my_pet CLI")
    parser.add_argument(
        "--db",
        default=None,
        help="Đường dẫn tới file SQLite DB (mặc định đọc từ config.json)",
    )
    args = parser.parse_args(argv)

    conn = db.connect(args.db)
    try:
        db.init_schema(conn)
        engine = Engine(conn)
        print("my_pet sẵn sàng. Nhập 'thoát' để dừng.")
        while True:
            try:
                line = input("> ")
            except (EOFError, KeyboardInterrupt):
                print("\nTạm biệt!")
                break

            reply = engine.handle(line)
            if reply.text:
                print(reply.text)
            if reply.exit:
                break
    finally:
        conn.close()


if __name__ == "__main__":
    main()
