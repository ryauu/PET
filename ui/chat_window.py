"""Minimal single-threaded Tkinter chat window for my_pet (no SQL)."""

from __future__ import annotations

import datetime
import sys
import time
import tkinter as tk
import traceback
from collections.abc import Callable
from pathlib import Path
from tkinter import messagebox, scrolledtext

from core import app_paths
from core.engine import CORRECTION_TTL_SECONDS, Engine, Reply
from mind.vitality import UI_ENERGY_REFRESH_MS

DEFAULT_ERROR_LOG = Path(__file__).resolve().parent.parent / "storage" / "error.log"


def log_error_traceback(tb_text: str, log_path: Path = DEFAULT_ERROR_LOG) -> Path:
    """Append a timestamped traceback to a rotating UTF-8 log file."""
    return app_paths.append_rotating_log(tb_text, log_path)


class ChatWindow:
    """Minimal Tkinter chat interface driven strictly by Engine.handle and Reply.kind."""

    def __init__(
        self,
        engine: Engine,
        on_close: Callable[[], None] | None = None,
        error_log_path: Path | str | None = None,
        initial_greeting: str | None = None,
    ) -> None:
        self.engine = engine
        self.on_close = on_close
        self.error_log_path = (
            Path(error_log_path) if error_log_path is not None else app_paths.get_log_file_path()
        )
        self._last_tk_err_dialog_mono: float = -999.0
        self._closed = False
        self._timer_id: str | None = None
        self._energy_timer_id: str | None = None
        self._teach_mode: str = "sai_wrong"
        self._teach_word: str | None = None

        self.root = tk.Tk()
        self.root.report_callback_exception = self._on_tk_callback_exception
        self.root.title(app_paths.APP_NAME)
        self.root.geometry("620x480")
        self.root.minsize(460, 360)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self.energy_label: tk.Label | None = None
        if self.engine.debug:
            self.energy_label = tk.Label(
                self.root,
                text="",
                anchor="w",
                font=("Segoe UI", 9),
                padx=8,
            )
            self.energy_label.pack(fill=tk.X, padx=8, pady=(6, 0))

        # Chat history area
        self.history = scrolledtext.ScrolledText(
            self.root,
            wrap=tk.WORD,
            state=tk.DISABLED,
            font=("Segoe UI", 10),
            padx=8,
            pady=8,
        )
        self.history.pack(fill=tk.BOTH, expand=True, padx=8, pady=(8, 4))

        # Contextual action bar (hidden unless reply.kind provides actions)
        self.context_frame = tk.Frame(self.root)

        # Inline teach/correct input bar (hidden until "Sai rồi" or "Dạy con" is clicked)
        self.teach_frame = tk.Frame(self.root)
        self.teach_label = tk.Label(self.teach_frame, text="Câu đúng:")
        self.teach_label.pack(side=tk.LEFT, padx=(0, 6))
        self.teach_entry = tk.Entry(self.teach_frame, font=("Segoe UI", 10))
        self.teach_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.teach_entry.bind("<Return>", self._on_teach_submit)
        self.teach_entry.bind("<Escape>", lambda _e: self._cancel_teach_box())
        tk.Button(
            self.teach_frame,
            text="Lưu",
            command=self._on_teach_submit,
            width=7,
        ).pack(side=tk.LEFT, padx=(6, 0))
        tk.Button(
            self.teach_frame,
            text="Hủy",
            command=self._cancel_teach_box,
            width=6,
        ).pack(side=tk.LEFT, padx=(4, 0))

        # Main message input bar
        self.input_frame = tk.Frame(self.root)
        self.input_frame.pack(fill=tk.X, padx=8, pady=(4, 8))

        self.entry = tk.Entry(self.input_frame, font=("Segoe UI", 10))
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.entry.bind("<Return>", self._on_send)

        self.send_button = tk.Button(
            self.input_frame,
            text="Gửi",
            command=self._on_send,
            width=8,
        )
        self.send_button.pack(side=tk.LEFT, padx=(6, 0))

        self.diary_button = tk.Button(
            self.input_frame,
            text="Nhật ký",
            command=lambda: self._dispatch("/nhatky", display_text="[Nhật ký]"),
            width=8,
        )
        self.diary_button.pack(side=tk.LEFT, padx=(4, 0))

        if initial_greeting:
            self._append_line(f"Con: {initial_greeting}")
        else:
            self._append_line("Con: Con chào bạn! Nhập tin nhắn hoặc 'thoát' để dừng.")
        self._refresh_energy_label()
        self._schedule_energy_refresh()
        self.entry.focus_set()

    def _refresh_energy_label(self) -> None:
        if self._closed or self.energy_label is None:
            return
        status_text = self.engine.format_debug_status()
        try:
            self.energy_label.configure(text=status_text)
        except tk.TclError:
            pass

    def _on_energy_tick(self) -> None:
        self._energy_timer_id = None
        if self._closed:
            return
        self._refresh_energy_label()
        self._schedule_energy_refresh()

    def _schedule_energy_refresh(self) -> None:
        if self._closed or self.energy_label is None:
            return
        self._energy_timer_id = self.root.after(UI_ENERGY_REFRESH_MS, self._on_energy_tick)

    def _append_line(self, line: str) -> None:
        self.history.configure(state=tk.NORMAL)
        self.history.insert(tk.END, line + "\n")
        self.history.see(tk.END)
        self.history.configure(state=tk.DISABLED)

    def _cancel_timer(self) -> None:
        if self._timer_id is not None:
            try:
                self.root.after_cancel(self._timer_id)
            except tk.TclError:
                pass
            self._timer_id = None

    def _hide_teach_box(self) -> None:
        self._teach_mode = "sai_wrong"
        self._teach_word = None
        self.teach_entry.delete(0, tk.END)
        self.teach_frame.pack_forget()

    def _cancel_teach_box(self) -> None:
        self._hide_teach_box()
        self._restore_focus()

    def _restore_focus(self) -> None:
        if self._closed:
            return
        if self.teach_frame.winfo_ismapped():
            self.teach_entry.focus_set()
        else:
            self.entry.focus_set()

    def _clear_context_actions(self) -> None:
        self._cancel_timer()
        self._hide_teach_box()
        for child in self.context_frame.winfo_children():
            child.destroy()
        self.context_frame.pack_forget()

    def _show_teach_box(
        self,
        label_text: str = "Câu đúng:",
        mode: str = "sai_wrong",
        word: str | None = None,
    ) -> None:
        self._teach_mode = mode
        self._teach_word = word
        self.teach_label.configure(text=label_text)
        if not self.teach_frame.winfo_ismapped():
            self.teach_frame.pack(fill=tk.X, padx=8, pady=(0, 4), before=self.input_frame)
        self.teach_entry.delete(0, tk.END)
        self.teach_entry.focus_set()

    def _show_context_actions(self, reply: Reply) -> None:
        self._clear_context_actions()

        if reply.kind == "chat_reply" and reply.data != "confirmed":
            tk.Button(
                self.context_frame,
                text="Đúng",
                command=lambda: self._dispatch("/dung", display_text="[Đúng]"),
            ).pack(side=tk.LEFT, padx=(0, 6))
            tk.Button(
                self.context_frame,
                text="Sai rồi",
                command=lambda: self._show_teach_box("Câu đúng:", mode="sai_wrong"),
            ).pack(side=tk.LEFT)
        elif reply.kind == "chat_unknown":
            tk.Button(
                self.context_frame,
                text="Dạy con",
                command=lambda: self._show_teach_box("Dạy con:", mode="teach_reply"),
            ).pack(side=tk.LEFT)
        elif reply.kind == "ask_word" and reply.data:
            word = reply.data
            tk.Button(
                self.context_frame,
                text="Dạy nghĩa",
                command=lambda w=word: self._show_teach_box(f"“{w}” nghĩa là gì:", mode="word", word=w),
            ).pack(side=tk.LEFT, padx=(0, 6))
            tk.Button(
                self.context_frame,
                text="Là lời khen",
                command=lambda w=word: self._dispatch(f"/khen {w}", display_text=f"[Là lời khen] {w}"),
            ).pack(side=tk.LEFT, padx=(0, 6))
            tk.Button(
                self.context_frame,
                text="Là lời chửi",
                command=lambda w=word: self._dispatch(f"/chui {w}", display_text=f"[Là lời chửi] {w}"),
            ).pack(side=tk.LEFT)
        elif reply.kind == "rule_reaction":
            tk.Button(
                self.context_frame,
                text="Giữ luật",
                command=lambda: self._dispatch("/giu", display_text="[Giữ luật]"),
            ).pack(side=tk.LEFT, padx=(0, 6))
            tk.Button(
                self.context_frame,
                text="Chiều",
                command=lambda: self._dispatch("/chieu", display_text="[Chiều]"),
            ).pack(side=tk.LEFT)
        else:
            return

        self.context_frame.pack(fill=tk.X, padx=8, pady=(0, 4), before=self.input_frame)
        delay_ms = int(CORRECTION_TTL_SECONDS * 1000)
        self._timer_id = self.root.after(delay_ms, self._clear_context_actions)

    def _on_tk_callback_exception(self, exc_type, exc_val, exc_tb) -> None:
        tb_text = "".join(traceback.format_exception(exc_type, exc_val, exc_tb))
        app_paths.safe_write_stderr(tb_text)
        written_path = self.error_log_path
        try:
            written_path = log_error_traceback(tb_text, self.error_log_path)
        except OSError:
            pass
        now_mono = time.monotonic()
        if (now_mono - getattr(self, "_last_tk_err_dialog_mono", -999.0)) >= 60.0:
            self._last_tk_err_dialog_mono = now_mono
            try:
                messagebox.showerror(
                    f"{app_paths.APP_NAME} - Lỗi",
                    f"{app_paths.APP_NAME} gặp lỗi ngoài ý muốn.\nĐã ghi log tại: {written_path}",
                )
            except Exception:
                pass

    def _dispatch(self, command: str, display_text: str | None = None) -> None:
        cleaned = command.strip()
        if not cleaned:
            self._restore_focus()
            return

        shown = display_text.strip() if display_text is not None else cleaned
        self._clear_context_actions()
        self._append_line(f"Bạn: {shown}")

        try:
            reply = self.engine.handle(cleaned)
        except Exception:
            tb_text = traceback.format_exc()
            app_paths.safe_write_stderr(tb_text)
            try:
                log_error_traceback(tb_text, self.error_log_path)
            except OSError:
                pass
            self._append_line("Con: (lỗi nội bộ, xem log)")
            self._restore_focus()
            return

        if reply.text:
            self._append_line(f"Con: {reply.text}")

        if reply.exit:
            self.close()
            return

        self._show_context_actions(reply)
        self._refresh_energy_label()
        self._restore_focus()

    def _on_send(self, _event: tk.Event[tk.Misc] | None = None) -> None:
        text = self.entry.get()
        self.entry.delete(0, tk.END)
        self._dispatch(text)

    def _on_teach_submit(self, _event: tk.Event[tk.Misc] | None = None) -> None:
        content = self.teach_entry.get().strip()
        if not content:
            return
        mode = self._teach_mode
        word = self._teach_word
        if mode == "word" and word:
            self._dispatch(f"{word} là {content}", display_text=f"[Dạy con] {word} là {content}")
        elif mode == "teach_reply":
            self._dispatch(f"/sai {content}", display_text=f"[Dạy con] {content}")
        else:
            self._dispatch(f"/sai {content}", display_text=f"[Sai rồi] {content}")

    def _cancel_energy_timer(self) -> None:
        if self._energy_timer_id is not None:
            try:
                self.root.after_cancel(self._energy_timer_id)
            except tk.TclError:
                pass
            self._energy_timer_id = None

    def close(self) -> None:
        """Close the window and invoke on_close callback once."""
        if self._closed:
            return
        self._closed = True
        self._cancel_timer()
        self._cancel_energy_timer()
        if self.on_close is not None:
            self.on_close()
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def run(self) -> None:
        """Enter the Tkinter main event loop."""
        self.root.mainloop()
