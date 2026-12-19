"""Desktop Tkinter entry point for my_pet / Pebble."""

from __future__ import annotations

import argparse
import contextlib
import io
import os
import sys
import traceback
from pathlib import Path

from core import app_paths, clock as clock_mod, single_instance
from core.engine import Engine
from sensors import mem_stats, screen_workarea
from storage import db
from ui.chat_window import ChatWindow
from ui.pet_body import PetBodyWindow


def _show_native_dialog(title: str, message: str, *, is_error: bool = False) -> None:
    """Display a concise modal dialog via Tkinter, falling back to Win32 MessageBoxW."""
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        try:
            root.withdraw()
            if is_error:
                messagebox.showerror(title, message, parent=root)
            else:
                messagebox.showinfo(title, message, parent=root)
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass
        return
    except Exception:
        pass

    if os.name == "nt":
        try:
            import ctypes
            import ctypes.wintypes as wintypes

            user32 = ctypes.windll.user32
            user32.MessageBoxW.argtypes = [
                ctypes.c_void_p,
                wintypes.LPCWSTR,
                wintypes.LPCWSTR,
                wintypes.UINT,
            ]
            user32.MessageBoxW.restype = ctypes.c_int
            icon = 0x10 if is_error else 0x40  # MB_ICONERROR / MB_ICONINFORMATION
            user32.MessageBoxW(None, message, title, icon)
            return
        except Exception:
            pass

    app_paths.safe_write_stderr(f"[{title}] {message}\n")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=f"{app_paths.APP_NAME} GUI")
    parser.add_argument(
        "--db",
        default=None,
        help="Đường dẫn tới file SQLite DB (mặc định đọc từ config.json)",
    )
    parser.add_argument(
        "--debug",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Bật/tắt chế độ hiển thị số liệu debug (bị khóa trên bản phát hành)",
    )
    parser.add_argument(
        "--ui",
        choices=("body", "chat"),
        default="body",
        help="Giao diện khởi chạy: body (mặc định) hoặc chat (cửa sổ chat dự phòng)",
    )
    return parser


def _parse_args_safe(argv: list[str] | None) -> argparse.Namespace | None:
    """Parse CLI args safely even when sys.stdout/sys.stderr are None (--windowed builds)."""
    parser = _build_parser()
    out_buf = io.StringIO() if sys.stdout is None else None
    err_buf = io.StringIO() if sys.stderr is None else None

    out_ctx = contextlib.redirect_stdout(out_buf) if out_buf is not None else contextlib.nullcontext()
    err_ctx = contextlib.redirect_stderr(err_buf) if err_buf is not None else contextlib.nullcontext()
    try:
        with out_ctx, err_ctx:
            return parser.parse_args(argv)
    except SystemExit as exc:
        if exc.code not in (None, 0):
            err_text = err_buf.getvalue() if err_buf is not None else ""
            if err_text:
                try:
                    app_paths.append_rotating_log(err_text)
                except OSError:
                    pass
            return None
        raise


def _resolve_lock_target(db_arg: str | None) -> Path | None:
    if db_arg is None:
        return db.get_db_path()
    raw = str(db_arg).strip()
    if raw == ":memory:":
        return None
    if not raw:
        return db.get_db_path()
    path_obj = Path(raw)
    if not path_obj.is_absolute():
        path_obj = app_paths.get_data_dir() / path_obj
    return path_obj.resolve()


def main(argv: list[str] | None = None) -> None:
    """Open SQLite storage, run the pet body or chat fallback UI, and close DB on exit."""
    args = _parse_args_safe(argv)
    if args is None:
        return

    debug = app_paths.resolve_debug_mode(args.debug, db.get_debug_flag())
    is_real_db = clock_mod.is_real_db_path(args.db)
    wall_clock = clock_mod.AdjustableClock(allow_warp=(not is_real_db) and debug)

    if args.ui == "body":
        screen_workarea.enable_dpi_awareness()

    lock_target = _resolve_lock_target(args.db)
    instance_lock = (
        single_instance.SingleInstanceLock(lock_target)
        if lock_target is not None
        else None
    )
    if instance_lock is not None and not instance_lock.acquire():
        _show_native_dialog(
            app_paths.APP_NAME,
            single_instance.ALREADY_RUNNING_MESSAGE,
            is_error=False,
        )
        return

    prev_excepthook = sys.excepthook

    def _global_excepthook(exc_type, exc_val, exc_tb) -> None:
        tb_text = "".join(traceback.format_exception(exc_type, exc_val, exc_tb))
        app_paths.safe_write_stderr(tb_text)
        written_path = app_paths.get_log_file_path()
        try:
            written_path = app_paths.append_rotating_log(tb_text)
        except OSError:
            pass
        _show_native_dialog(
            f"{app_paths.APP_NAME} - Lỗi",
            f"{app_paths.APP_NAME} gặp lỗi ngoài ý muốn.\nĐã ghi log tại: {written_path}",
            is_error=True,
        )

    sys.excepthook = _global_excepthook

    conn = None
    closed = False

    def _close_db() -> None:
        nonlocal closed
        if not closed and conn is not None:
            closed = True
            conn.close()

    try:
        conn = db.connect(args.db)
        try:
            db.init_schema(conn, wall_clock=wall_clock)
        except db.SchemaDowngradeError as exc:
            try:
                app_paths.append_rotating_log(str(exc))
            except OSError:
                pass
            _show_native_dialog(
                f"{app_paths.APP_NAME} - Không thể mở dữ liệu",
                str(exc),
                is_error=True,
            )
            return
        except db.MissingFts5Error as exc:
            try:
                app_paths.append_rotating_log(str(exc))
            except OSError:
                pass
            _show_native_dialog(
                f"{app_paths.APP_NAME} - Thiếu thành phần SQLite",
                str(exc),
                is_error=True,
            )
            return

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
        sys.excepthook = prev_excepthook
        _close_db()
        if instance_lock is not None:
            instance_lock.release()


if __name__ == "__main__":
    main()
