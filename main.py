"""Desktop Tkinter entry point for my_pet."""

from __future__ import annotations

import argparse

from core.engine import Engine
from sensors import mem_stats
from storage import db
from ui.chat_window import ChatWindow


def main(argv: list[str] | None = None) -> None:
    """Open SQLite storage, run the Tkinter chat window, and close DB on exit."""
    parser = argparse.ArgumentParser(description="my_pet GUI")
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
    closed = False

    def _close_db() -> None:
        nonlocal closed
        if not closed:
            closed = True
            conn.close()

    try:
        db.init_schema(conn)
        engine = Engine(
            conn,
            debug=debug,
            memory_reader=mem_stats.get_process_memory_mb,
        )
        reunion_greeting = engine.record_session_open()
        window = ChatWindow(
            engine,
            on_close=_close_db,
            initial_greeting=reunion_greeting,
        )
        window.run()
    finally:
        _close_db()


if __name__ == "__main__":
    main()
