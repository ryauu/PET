"""Desktop Tkinter entry point for my_pet."""

from __future__ import annotations

import argparse

from core import clock as clock_mod
from core.engine import Engine
from sensors import mem_stats, screen_workarea
from storage import db
from ui.chat_window import ChatWindow
from ui.pet_body import PetBodyWindow


def main(argv: list[str] | None = None) -> None:
    """Open SQLite storage, run the pet body or chat fallback UI, and close DB on exit."""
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
    parser.add_argument(
        "--ui",
        choices=("body", "chat"),
        default="body",
        help="Giao diện khởi chạy: body (mặc định) hoặc chat (cửa sổ chat dự phòng)",
    )
    args = parser.parse_args(argv)
    debug = db.get_debug_flag() if args.debug is None else args.debug
    is_real_db = clock_mod.is_real_db_path(args.db)
    wall_clock = clock_mod.AdjustableClock(allow_warp=(not is_real_db))

    if args.ui == "body":
        screen_workarea.enable_dpi_awareness()

    conn = db.connect(args.db)
    closed = False

    def _close_db() -> None:
        nonlocal closed
        if not closed:
            closed = True
            conn.close()

    try:
        db.init_schema(conn, wall_clock=wall_clock)
        engine = Engine(
            conn,
            debug=debug,
            wall_clock=wall_clock,
            memory_reader=mem_stats.get_process_memory_mb,
        )
        reunion_greeting = engine.record_session_open()
        if args.ui == "body":
            window = PetBodyWindow(
                engine,
                clock=wall_clock,
                is_real_db=is_real_db,
                on_close=_close_db,
                initial_greeting=reunion_greeting,
            )
        else:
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
