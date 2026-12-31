# Tài liệu kiến trúc ProjectPet (`my_pet`)

## 1. Mục tiêu dự án và nguyên tắc

`my_pet` là ứng dụng desktop pet bằng Python 3 sử dụng bộ nhớ SQLite cục bộ, hướng tới mô hình pet được **nuôi và dạy như người**: học khái niệm, học cách đáp lời theo ngữ cảnh, học luật có lý do/mức độ, có ý chí phản biện theo mức độ thấm luật, có chỉ số bẩm sinh, năng lượng học (mệt) và stress cảm xúc.

**Các ràng buộc cứng (kiểm chứng trong code hiện tại):**
- Chỉ dùng thư viện chuẩn Python (`sqlite3`, `tkinter`, `unicodedata`, `re`, `json`, `pathlib`, `argparse`, `traceback`, `random`, `math`, `time`, `logging.handlers`, `hashlib`; và `ctypes` chỉ cho `sensors/`, `core/single_instance.py` (`CreateMutexW`/`CloseHandle`), và fallback `MessageBoxW` trong `main.py`). Ngoại lệ đã duyệt: **`Pillow`** (`PIL.Image`, `PIL.ImageTk`, **import mềm**, chỉ trong `ui/` cho sprite tùy biến; thiếu Pillow thì chạy Pebble thuần stdlib) và công cụ build **`PyInstaller` one-folder** (`slice-5a`, không phải thư viện runtime). Mọi slice khác muốn dùng thư viện ngoài hoặc thread đều phải xin duyệt riêng kèm lý do và đo tải (xem [docs/DECISIONS.md](DECISIONS.md)).
- **Ngân sách RAM `< 500MB` toàn tiến trình** (mức mềm `~350MB`, xem [docs/DECISIONS.md](DECISIONS.md)).
- **Đơn luồng (`single-threaded`):** không tạo thread; mọi lịch cập nhật/ẩn nút UI chạy qua `root.after()` trong [ui/pet_body.py](../ui/pet_body.py) (và bản dự phòng [ui/chat_window.py](../ui/chat_window.py)).
- **SQL thuần chỉ nằm trong `storage/`:** chỉ [storage/db.py](../storage/db.py), [storage/queries.py](../storage/queries.py), [storage/schema.sql](../storage/schema.sql) và `storage/migrations/` chứa SQL.
- **Bảo vệ dữ liệu cục bộ:** [.gitignore](../.gitignore) chặn `storage/mind.db`, `*.db`, `*.db-wal`, `*.db-shm`, `storage/backups/`, `*.bak*`, `storage/error.log`, `design/`, `characters/`.
- **An toàn schema:** nâng version qua `schema_meta` + file `NNN_*.sql`; trước khi migrate DB đã tồn tại (`version >= 1`), `db.init_schema` bắt buộc backup bằng `sqlite3.Connection.backup()`.
- **Nguyên tắc hành vi:** lệnh hệ thống (`thoát`, `sao lưu`) không bao giờ bị chặn kể cả khi pet mệt hay dỗi ([core/engine.py:Engine.handle](../core/engine.py)); pet luôn xưng `"con"`; không dùng LLM và không dùng framework ML trong RAM; ngoại lệ DUY NHẤT là bộ phân loại lớp 1 thuần stdlib (`< ~20MB`), đã duyệt hướng, xem [docs/DECISIONS.md](DECISIONS.md).

## 2. Sơ đồ 4 lớp (`ui/sensors`, `core`, `mind`, `storage`)

```text
+---------------------------------------------------------------+
|  ui / sensors                                                 |
|    main.py -> ui/pet_body.py (character_painter/dialog,       |
|               pet_geometry, pet_canvas, climb_motion,         |
|               bubble_view, skin, settings_store,              |
|               settings_window, context_menu, ui_config)       |
|            -> ui/chat_window.py, debug_panel.py    cli.py     |
|    sensors/{mem_stats, screen_workarea, startup_reg}.py       |
|            (ctypes / winreg, không SQL)                       |
+------------------------------+--------------------------------+
                               | Engine.handle / get_body_state
                               v
+---------------------------------------------------------------+
|  core                                                         |
|    engine.py ---> router.py ---> text_norm.py                 |
|    body_state.py (giao diện)     clock.py (AdjustableClock)   |
+---+--------------------------+--------------------------------+
    |                          |
    v                          |
+---------------------------+  |
|  mind (không chứa SQL)    |  |
|    concepts, language,    |  |
|    rules, will, emotion,  |  |
|    expressions, vitality, |  |
|    diary, personality     |  |
+-------------+-------------+  |
              |                |
              v                v
+---------------------------------------------------------------+
|  storage (toàn bộ SQL & kết nối)                              |
|    db.py (*)   queries.py   schema.sql   migrations/002..012  |
+---------------------------------------------------------------+
(*) Ngoại lệ chiều phụ thuộc: db.init_schema() import lười mind.vitality để seed trait/năng lượng/stress mặc định.
```

| File / Module | Vai trò | Phụ thuộc |
|---|---|---|
| `main.py` | Điểm vào GUI: bật DPI awareness, chọn `--ui body|chat` (mặc định `body`), chặn tua trên `mind.db` thật, tiêm `mem_stats` | `storage.db`, `core.*`, `sensors.*`, `ui.*` |
| `cli.py` | Giao diện dòng lệnh REPL (hỗ trợ `--db`, `--debug`), gọi `record_session_open()`, tiêm `mem_stats.get_process_memory_mb`, giữ `handle_line` | `storage.db`, `core.engine`, `sensors.mem_stats` |
| `ui/ui_config.py` | Tham số giao diện tập trung: màu thiết kế (`#8a8a8a`/`#6b6b6b`/`#b5b5b5`/`#111111`), key `#ff00fe`, kích thước, FPS, TTL, `WALK_*`, `CHARACTER_*` | — |
| `ui/pet_geometry.py` | Tọa độ chuẩn hóa `0..1` cho hình Pebble (thân đá, 3 rãnh, họa tiết 4 thùy, 4 chân, đuôi dày, 2 mắt, mõm) & hàm biến đổi thuần (không `tkinter`, không SQL) | `ui.ui_config` |
| `ui/pet_canvas.py` | Toán học vùng màn hình/bong bóng/tư thế/bước chân (`compute_walk_offsets`, `render_pet_frame`, giữ `draw_pet` 6 tham số) & bộ vẽ đa giác phẳng `tk.Canvas` (không anti-alias) | `core.body_state`, `ui.pet_geometry`, `ui.ui_config` |
| `ui/character_painter.py` | Giao diện `CharacterPainter`, `PebblePainter` (mặc định), `SpritePainter` (Pillow **import mềm** chỉ trong `ui/`, LRU cache `PhotoImage`, chuyển động & overlay chung, validate/import 1 ảnh) | `core.body_state`, `ui.pet_canvas`, `ui.ui_config`, `PIL` (soft) |
| `ui/character_dialog.py` | Hộp thoại `Toplevel` quản lý nhân vật: cảnh báo bản quyền, danh sách gói, upload 1 PNG, bấm lên ảnh đặt `anchor_feet`/`anchor_mouth`, hướng ảnh gốc, nút "Về Pebble mặc định" | `tkinter`, `ui.character_painter`, `ui.ui_config` |
| `ui/climb_motion.py` | Máy trạng thái leo cạnh màn hình, trượt ngã, hạ cánh, thả rơi, `floor_drop` và 10 kiểu `recover` theo cảm xúc (`ClimbState`, thuần toán/không SQL/không Tkinter) | `core.body_state`, `ui.ui_config` |
| `ui/bubble_view.py` | Hàm hình học & hiển thị bong bóng thoại truyện tranh bo góc + đuôi nhọn liền khối, cắt `4` dòng/`160` ký tự, tính vị trí tránh `avoid_rect` (không SQL) | `tkinter`, `ui.ui_config` |
| `ui/skin.py` | Nạp khung tường đá/nút PNG dựng sẵn (`light`/`night`, 5 mức DPI `100–200%`), `theme.json`, `rounded_rect_points`, và `ChatHistoryBuffer` chỉ trên RAM (0 Pillow runtime, 0 SQL) | `core.app_paths`, `ui.ui_config` |
| `ui/settings_store.py` | Đọc/ghi nguyên tử `config.json` cho cửa sổ Cài đặt (`walk_taskbar`, `allow_window_climb`, `playful_climb`, `drop_fall`, `frame_theme`, `pet_size`, `input_borderless`), giữ khóa cũ, validate + fallback ghi log (0 Tkinter, 0 SQL) | `core.app_paths`, `ui.ui_config` |
| `ui/settings_window.py` | Cửa sổ Cài đặt tường đá `light`/`night` (`assets/frames/settings/`), 1 bản duy nhất, công tắc gạt `ON`/`OFF`, trạng thái bị khóa, tự thu ngắn theo `work_area`, thanh cuộn mảnh chỉ hiện khi tràn (0 Pillow, 0 SQL) | `tkinter`, `ui.skin`, `ui.ui_config` |
| `ui/context_menu.py` | Menu chuột phải tự vẽ bo góc kiểu A (`Toplevel` không viền, viền `1 px` màu nhạt, không bóng, hover hổ phách `#f2b03c` cho mọi mục kể cả `Thoát`, `focus_force()` + `grab_set()`, DPI `100–200%`, 0 Pillow, 0 SQL) | `tkinter`, `ui.skin`, `ui.ui_config` |
| `ui/pet_body.py` | Vật thể nổi tự do `-topmost` + `-transparentcolor`, gọi `self.painter.draw(...)`, menu chuột phải 6 mục rút gọn (`Nói chuyện`/`Nhật ký`/`Nhân vật...`/`Cài đặt...`/`Ẩn pet`/`Thoát`), bong bóng `Toplevel`, ô nhập tường đá, nút tròn gọi lại, `root.after()` | `tkinter`, `core.*`, `sensors.{screen_workarea,startup_reg}`, `ui.*` |
| `ui/debug_panel.py` | Cửa sổ debug (`debug=True`): bảng trạng thái, RAM, tua thời gian (`AdjustableClock`), đặt trạng thái mẫu chỉ trong RAM, reset | `tkinter`, `core.*`, `mind.expressions`, `ui.ui_config` |
| `ui/chat_window.py` | Cửa sổ chat dự phòng (`--ui chat`), nút `Nhật ký`, nút ngữ cảnh, `root.after()` cập nhật debug, ghi `storage/error.log` | `tkinter`, `core.engine`, `mind.vitality` (`UI_ENERGY_REFRESH_MS`) |
| `sensors/mem_stats.py` | Đọc `WorkingSetSize` và `PeakWorkingSetSize` qua Windows `ctypes` (`GetProcessMemoryInfo`), an toàn ngoài Windows, không SQL | `ctypes`, `os` |
| `sensors/screen_workarea.py` | Kích hoạt `DPI awareness`, đọc `get_dpi_scale()` và vùng làm việc `SPI_GETWORKAREA` qua Windows `ctypes`, an toàn ngoài Windows, không SQL | `ctypes`, `os` |
| `sensors/startup_reg.py` | Tùy chọn khởi động cùng Windows qua stdlib `winreg` (`HKCU\...\Run`, chỉ bản `.exe`, đường dẫn có ngoặc kép, không `schtasks`, không SQL, không UI) | `winreg` (lazy, Windows), `core.app_paths` |
| `core/app_paths.py` | Tập trung `APP_NAME`/`APP_VERSION`, phân biệt `_MEIPASS` (chỉ đọc) vs `%APPDATA%\Pebble\` (ghi, khi frozen), khóa debug khi frozen trừ `PET_DEV=1`, `safe_write_stdout`/`stderr`, log xoay vòng `RotatingFileHandler` (0 SQL, 0 Tkinter) | `logging.handlers`, `os`, `pathlib`, `sys` |
| `core/single_instance.py` | Khóa 1 phiên theo đường dẫn DB chuẩn hóa (`Local\PebblePet_<hash>` qua `CreateMutexW`/`CloseHandle` 64-bit; fallback lockfile ngoài Windows) | `ctypes` (Windows), `hashlib`, `os`, `tempfile` |
| `core/body_state.py` | Hợp đồng `BodyState` (6 trường + `bubble_text`) và `BodyRenderer` Protocol đẩy ra renderer (0 Tkinter, 0 SQL) | `dataclasses`, `typing` |
| `core/clock.py` | `AdjustableClock` (tua thời gian ảo) và `is_real_db_path()` chuẩn hóa hoa/thường & dấu gạch bảo vệ `mind.db` thật | `storage.db` |
| `core/text_norm.py` | Chuẩn hóa Unicode NFC/bỏ dấu, `has_accents()`, tách câu dạy/hỏi, cắt từ đệm | `re`, `unicodedata` |
| `core/router.py` | Phân loại thuần câu nhập thành `(kind, payload)` theo thứ tự ưu tiên | `core.text_norm` |
| `core/engine.py` | Điều phối lượt chat, TTL 60s, cooldown 600s, getter chỉ-đọc `get_emotion*` & `get_body_state()`, nhãn RAM `last_classification_label` trong `format_debug_status()`, trả `Reply` | `core.*`, `mind.*`, `storage.db` |
| `mind/concepts.py` | Dạy theo `norm_key` (PA-2 trung tính khi 2 nghĩa trái dấu; `override_valence` cho `/khen`/`/chui`), tra cứu 2 tầng `resolve_concept()`, hỏi/quên `is_a` (`ask_what_is_edges`, `forget`, `forget_link`), tính lại `valence` | `core.text_norm`, `mind.vitality`, `storage.queries` |
| `mind/language.py` | Học câu theo `input_norm`/`input_key`, khớp 2 tầng + fuzzy, n-gram, tìm từ lạ 2 tầng | `core.text_norm`, `storage.queries` |
| `mind/rules.py` | Parse/lưu luật, cập nhật `/giu` & `/chieu`, trừ `vital_state` và ghi log | `core.text_norm`, `mind.will`, `storage.queries` |
| `mind/will.py` | Tính độ mạnh luật (`ask_why`/`refuse`/`negotiate`/`obey`) và mẫu câu đáp | `sqlite3` (chỉ type hint) |
| `mind/vitality.py` | Hằng số tập trung (kể cả `EMOTION_*`, `POSITIVE_*`); quản lý & dự phóng chỉ-đọc `peek_*` cho traits/energy/stress/positive | `storage.queries` |
| `mind/emotion.py` | Phân tích từ cảm xúc (2a/2b/2c), hàm thuần `compute_emotion(state, now)` và chọn câu đáp âm/dương | `core.text_norm`, `mind.vitality`, `storage.queries` |
| `mind/expressions.py` | Bảng dữ liệu biểu cảm 6 trường `EMOTION_EXPRESSIONS`, `EMOTION_TAG_OVERLAYS` và `get_expression()` | `mind.vitality` (`EMOTION_MAX_TAGS`) |
| `mind/diary.py` | Nhật ký 13 loại sự kiện (không lưu nội dung chat), gộp sau 30 ngày, chào gặp lại không trách móc, thói quen 7 ngày, `/nhatky` chỉ-đọc | `mind.vitality`, `mind.personality`, `storage.queries` |
| `mind/personality.py` | Tính cách hình thành lớp 0 (`warmth`, `caution`, `curiosity_habit`, `openness`), đồng bộ ngày địa phương không replay, `/tinhcach` | `mind.vitality`, `storage.queries` |
| `storage/db.py` | Đọc `config.json`, mở SQLite + PRAGMA, `backup_db()`, `apply_migration_sql()` nguyên tử, `get_latest_schema_version()` | `sqlite3`, `mind.vitality` (import lười) |
| `storage/queries.py` | Toàn bộ hàm truy vấn SQL cho mọi bảng | `sqlite3` |

## 3. Luồng một tin nhắn từ ô chat tới câu trả lời

1. **Nhập liệu (mặc định `ui/pet_body.py`, dự phòng `--ui chat`: `ui/chat_window.py`):** trên thân pet chính, người dùng mở `input_win` khung tường đá (qua menu chuột phải `"Nói chuyện"` hoặc bấm chuột trái) rồi nhấn Enter/nút `Gửi` → `_dispatch(text)`, hiển thị phản hồi trên `bubble_view.py` + lịch sử RAM (`ChatHistoryBuffer`). Ở bản dự phòng `ui/chat_window.py`, `_on_send` đọc `self.entry`, gọi `_dispatch(text)`. `_dispatch` xóa thanh nút ngữ cảnh cũ, ghi `"Bạn: ..."`, bọc `self.engine.handle(cleaned)` trong `try/except Exception` (lỗi ghi traceback ra `stderr` + `storage/error.log` và không làm sập cửa sổ). (Với CLI, `cli.py:main` đọc `input("> ")` và gọi trực tiếp `engine.handle(line)`.)
2. **Phân loại (`core/router.py:classify`):** dùng `core/text_norm.py` chuẩn hóa NFC, thử lần lượt: lệnh hệ thống (`thoát`, `sao lưu`) → slash command (`/sai`, `/dung`, `/tinhhuong`, `/bao`, `/giu`, `/chieu`, `/luat`, `/nhatky`, `/tinhcach [reset]`, `/quen A là B`, `/quen`, `/chui`, `/khen`) → `dạy nói:` → `nếu ... thì ...` → `con biết A không` → câu hỏi nghĩa (`A là gì/con gì/cái gì/ai/sao`) → `có gì là B?` → `A là B` (chặn câu `?`, vế sau `vì/do/tại`, câu chửi `mày là đứa/thằng ...`) → mặc định `chat`.
3. **Điều phối (`core/engine.py:Engine.handle`):**
   - Nhánh hệ thống / `/nhatky` / `/tinhcach` (chỉ-đọc, trong suốt) / `/tinhcach reset` / hỏi kiến thức / `/quen` / `/luat` / `/tinhhuong` / `/bao` / `/giu` / `/chieu`: không kiểm tra mệt, gọi `mind.diary`, `mind.personality`, `mind.concepts` hoặc `mind.rules` + `mind.will` → trả `Reply(..., kind="info"|"rule_reaction")`. Sau các nhánh trong suốt đầu vào, nếu qua ngày địa phương mới sẽ gọi `_maybe_sync_personality_on_day_change()` (bọc `try/except`). Mọi lệnh ghi sự kiện nhật ký (`_safe_record_diary`) đều bọc `try/except`, đồng thời `record_session_open()` chỉ gọi ở `main.py`/`cli.py`.
   - Nhánh dạy (`teach_meaning`, `teach_phrase`, `teach_rule`): kiểm tra `vitality.is_tired(...)`; nếu không mệt thì gọi `mind.*` → `storage.queries`, thành công mới gọi `vitality.spend_study_energy(...)`.
   - Nhánh `chat`:
     - Nhánh `chat`:
       1) `emotion.analyze_utterance` chấm `(neg_strength, pos_strength)` rồi gọi `apply_insult_event` (tăng stress/hurt và dập mức dương `* 0.25`), `apply_praise_event` (giảm/dịu stress và cộng `vui`/`phan_khich` theo `praise_factor`), hoặc `sync_stress_state`.
       2) `language.reply_for_input` ưu tiên trả câu user đã dạy (`kind="chat_reply"`).
       3) Nếu `primary == "so_set"` trả `STRESS_REPLIES["so_set"]` (`kind="chat_reply"`, kể cả khi vừa bị chửi, vừa khen mà vẫn còn `so_set`, hay chat trung tính).
       4) Nếu `neg > pos` trả `STRESS_REPLIES[primary]` (fallback `"buon"` khi `stress < 20`); nếu `pos > neg` trả `HAPPY_REPLIES`/`LOW_RATIO_PRAISE_REPLIES`.
       5) Nếu `primary == "doi"` trả `SULK_IDLE_REPLIES`; ngược lại nếu `primary != "tui"` và không mệt thì dò `ask_word` (cộng `to_mo` nếu cách lần trước `>= 120s`); cuối cùng trả `kind="chat_unknown"` (dùng `POSITIVE_REPLIES[primary]` nếu đang có cảm xúc dương).
   - Nhánh `/sai` & `/dung`: kiểm tra `last_turn_context` và `CORRECTION_TTL_SECONDS` (60s). `/sai` khi `spoken_text is None` ("Dạy con") kiểm tra mệt **trước** khi xóa context và trừ năng lượng khi thành công; `/sai` khi `spoken_text != None` ("Sai rồi") và `/dung` luôn chạy không trừ năng lượng.
4. **Cập nhật UI (`ui/pet_body.py` / dự phòng `ui/chat_window.py`):** ghi `"Con: ..."`, nếu `reply.exit` thì `close()` đóng kết nối DB; nếu không thì `_show_context_actions(reply)` (trên `chat_window.py`) / nút ngữ cảnh trên bong bóng (`pet_body.py` + `bubble_view.py`) dựng nút theo `reply.kind` (`chat_reply` → `Đúng`/`Sai rồi`, `chat_unknown`/`ask_word` → `Dạy con`, `rule_reaction` → `Giữ luật`/`Chiều`), cập nhật thanh debug và trả focus về ô nhập.

## 4. Schema hiện tại (Version 12)

**Quy ước migration & backup (`storage/db.py`):** `schema.sql` tạo DB ở version 1. Khi `init_schema()` chạy, nếu có file `storage/migrations/NNN_*.sql` với `NNN > version` và là DB file đã tồn tại (`version >= 1`), `backup_db()` sao lưu ra `storage/backups/<tên_db>.bak-v<version_cũ>-<YYYYmmdd-HHMMSS>` trước khi chạy lần lượt qua `apply_migration_sql()` (tắt tạm FK trong transaction `BEGIN IMMEDIATE`, kiểm tra `PRAGMA foreign_key_check`, rollback nếu lỗi và bật lại FK ở `finally`). Migration `009` còn chạy bước backfill Unicode NFC (`_backfill_concepts_norm_key`) để chuẩn hóa chữ hoa tiếng Việt như `Đ -> đ`.

| Bảng | Nguồn | Các cột chính | Ý nghĩa |
|---|---|---|---|
| `schema_meta` | `schema.sql` | `version` | Phiên bản schema hiện tại (`12`) |
| `vital_state` | `schema.sql` | `id=1`, `hunger`, `energy`, `comfort`, `irritation`, `is_sleeping`, `updated_at` | Trạng thái sinh lý gốc `0..1`; hiện chỉ `hunger/energy/irritation` bị `/chieu` tác động (`rules.py`) |
| `concepts` | `schema.sql` + `009` | `id`, `key` (index `idx_concepts_key`), `norm_key` (UNIQUE), `display`, `valence` (`-1..1`), `times_taught`, `created_at`, `updated_at` | Khái niệm/từ tách biệt theo khóa giữ dấu `norm_key`; giữ `key` bỏ dấu cho fallback không mơ hồ |
| `concept_links` | `schema.sql` | `id`, `src_id`, `dst_id` (CASCADE), `relation`, `confidence`, `times_taught`, `created_at` | Liên kết có hướng (`UNIQUE(src_id,dst_id,relation)`, `src_id<>dst_id`) |
| `learned_rules` | `schema.sql` + `004` | `id`, `if_text`, `then_text`, `because_text`, `times_kept`, `times_broken_by_user`, `internalized`, `created_at`, `severity`, `break_streak`, `keep_run`, `if_key`, `then_key` | Luật điều kiện & bộ đếm giữ/phá (`UNIQUE(if_key, then_key)`) |
| `phrase_memory` | `schema.sql` + `002` | `id`, `context_key`, `next_token`, `count`, `inhibited`, `updated_at` | Thống kê n-gram (`UNIQUE(context_key, next_token)`) |
| `phrase_rejected` | `003` | `sentence` (PK) | Câu n-gram từng bị từ chối |
| `outcome_log` | `schema.sql` | `id`, `situation`, `action`, `outcome`, `valence`, `created_at` | Nhật ký kết quả `/giu`, `/chieu` |
| `memories` (+ `memories_fts`) | `schema.sql` | `id`, `source`, `content`, `search_text`, `created_at` (+ FTS5 & 3 trigger `ai/ad/au`) | Ký ức văn bản đánh chỉ mục FTS5 |
| `activity_log` | `schema.sql` | `id`, `kind`, `detail`, `created_at` | Nhật ký hoạt động (`/giu`, `/chieu`) |
| `reply_links` | `005` + `009` | `input_norm`, `input_key`, `sentence` (PK `(input_norm, sentence)`), `score`, `updated_at` | Liên kết câu trả lời user dạy theo khóa giữ dấu `input_norm` + fallback `input_key` |
| `reply_rejected` | `005` + `009` | `input_norm`, `input_key`, `sentence` (PK `(input_norm, sentence)`) | Câu trả lời bị đánh dấu `/sai` riêng cho từng `input_norm` |
| `pet_traits` | `006` | `id=1`, `memory`, `focus`, `stubbornness`, `sensitivity`, `created_at` | 4 chỉ số bẩm sinh random 1 lần trong `[55, 90]` |
| `pet_study_energy` | `006` | `id=1`, `level` (`0..100`), `tired` (`0/1`), `updated_ts` | Năng lượng học & cờ hysteresis mệt |
| `pet_stress` | `007` + `008` | `id=1`, `level` (`0..100`), `updated_ts`, `hurt`, `scar` (`0..80`), `scar_peak`, `soothe_mult`, `soothe_until_ts`, `safe_streak`, `last_care_ts`, `last_scar_day` | Mức stress, tổn thương, sẹo, hiệu ứng dịu và chuỗi chăm sóc độc lập với `vital_state.irritation` |
| `praise_timestamps` | `008` | `id`, `ts` (index `idx_praise_timestamps_ts`) | Mốc thời điểm các lần khen rõ nghĩa để tính giảm lặp khen |
| `pet_positive_emotions` | `010` | `id=1`, `vui`, `to_mo`, `hanh_dien`, `phan_khich` (`0..100`), `updated_ts`, `last_ask_word_ts` (`NULL` = chưa hỏi) | 4 mức cảm xúc dương theo sự kiện & mốc giãn cách `ask_word` |
| `diary_events` | `011` | `id`, `kind`, `ts_utc`, `local_date`, `local_hour` (`0..23`), `num_value` | Sự kiện nhật ký hành vi (không chứa nội dung chat) |
| `diary_daily_summary` | `011` | `local_date`, `kind` (PK kép), `count`, `last_ts_utc` | Tổng hợp theo ngày khi gộp dòng thô quá `30` ngày |
| `pet_personality` | `012` | `id=1`, `warmth` (`65`), `caution` (`0`), `caution_peak` (`0`), `curiosity_habit` (`50`), `last_synced_date`, `updated_ts` | Chỉ số tính cách hình thành trôi chậm theo ngày địa phương (lớp 0) |

**Lịch sử migration:** `002_phrase_unique.sql` → `003_phrase_rejected.sql` → `004_rules_will.sql` → `005_reply_links.sql` → `006_traits_energy.sql` → `007_stress.sql` → `008_hurt_scar_soothe.sql` → `009_accent_aware_keys.sql` → `010_positive_emotions.sql` → `011_diary.sql` → `012_personality.sql`.

## 5. Hệ thống `mind`

- **Concepts & tra cứu 2 tầng (`mind/concepts.py`):** `teach` upsert 2 khái niệm theo `norm_key` (giữ dấu, nên `"ngu"` và `"ngủ"` là 2 dòng riêng; cấm tự trỏ `a_norm == b_norm`) và link `is_a`; nếu `b_key` thuộc `NEGATIVE_VALENCE_KEYS` / `POSITIVE_VALENCE_KEYS` (`mind/vitality.py`) thì đặt `concepts.valence = -1.0` / `+1.0`. `resolve_concept()` (dùng cho `ask_what_is`, `ask_instances`, `forget`) áp dụng quy tắc 2 tầng: (2a) khớp chính xác `norm_key`; (2c) từ gõ **có dấu** mà không khớp thì không bao giờ fallback sang `key`; (2b) từ gõ **không dấu** fallback sang `key` chỉ khi có **duy nhất 1** khái niệm khớp (mơ hồ `>= 2` thì bỏ qua).
- **Rules & hình phạt tăng dần (`mind/rules.py`):** hằng số đặt ở đầu `mind/rules.py`. Luật mới khởi tạo `internalized = 0.2`, `severity` mặc định `1.0` (`nhẹ=0.5`, `vừa=1.0`, `nặng=1.5`); dạy lại giữ bộ đếm và giữ lý do/mức cũ nếu bỏ trống. `/giu` tăng `kept + 1`, `internalized + 0.15`, `keep_run + 1` (đủ `3` giảm `break_streak` đi `1`). `/chieu` tăng `broken + 1`, `break_streak + 1`, `keep_run = 0`, trừ `internalized` theo `BREAK_PENALTIES[min(streak,4)-1] * severity`, đồng thời tăng `vital_state.irritation`, giảm `vital_state.energy` (nếu `B` có nguyên từ `"ngủ"`) và tăng `vital_state.hunger` (nếu `B` có nguyên từ `"ăn"`), ghi `activity_log` + `outcome_log`.
- **Will (`mind/will.py`):** `strength = internalized * kept / (kept + broken)`. Khi `kept + broken == 0` trả `ask_why`; ngược lại `>= 0.6` trả `refuse`, `>= 0.2` trả `negotiate`, `< 0.2` trả `obey` (ngưỡng hardcode trong `decide_action`). Nếu `/bao Y` trùng `B` của luật (sau `strip_trailing_fillers`) thì nghe theo luôn, không tính giữ/phá.
- **Language & hỏi nghĩa từ lạ (`mind/language.py`):** hằng số `IGNORED_WORDS`, `FUZZY_OVERLAP_THRESHOLD`, `_NEGATION_*` đặt trong `mind/language.py`. `make_input_norm` (giữ dấu) và `make_input_key` (bỏ dấu) cắt từ đệm cuối và chuẩn hóa `ko/k/hong/hông`. `reply_for_input` khớp `reply_links` theo 2 tầng (chính xác `input_norm`, fallback `input_key` khi đầu vào không dấu và không mơ hồ; tương tự cho Jaccard `>= 0.6` với `>= 2` từ và cùng cực phủ định). `find_unknown_word` kiểm tra từ đã biết trong `concepts` (`norm_key`/`key`), `reply_links.input_norm`, và `phrase_memory.next_token`/`context_key` theo quy tắc 2 tầng (`Engine.asked_words` lưu khóa giữ dấu và cũng tra 2 tầng với cooldown 600s).
- **Consolidation:** chưa có module hay code nào trong repo.
- **Năng lượng học / mệt (`mind/vitality.py`):** thang `0..100`, hồi `2.0`/phút theo `wall_clock` kể cả khi tắt app; đồng hồ lùi giữ nguyên `level` và đặt lại `updated_ts = now_ts`. Dạy thành công trừ `10.0 * (1 - 0.5 * focus/100)` (tối thiểu `2.0`); dạy lỗi/thất bại không trừ. Hysteresis: `< 20` bật `tired=1`, chỉ thoát khi hồi `>= 50`. Lúc mệt từ chối dạy (gồm `/sai` khi `spoken_text is None`, giữ nguyên `last_turn_context`), chặn `ask_word` + cooldown, nhưng vẫn cho chat, sửa câu đã nói (`/sai` lúc `spoken_text != None`), `/dung` và lệnh hệ thống.
- **Chỉ số bẩm sinh (`mind/vitality.py`, bảng `pet_traits`):** sinh 1 lần `4` chỉ số `[55.0, 90.0]`: `focus` giảm chi phí dạy, `sensitivity` nhân mức tăng stress; `memory` và `stubbornness` mới chỉ lưu.
- **Stress & cảm xúc (`mind/vitality.py`, `mind/emotion.py`, `mind/expressions.py`):** stress `0..100` tự giảm `2.0`/phút (tăng tốc lên `1 + ratio * 2.0 * heal_capacity` trong cửa sổ hiệu ứng dịu; đồng hồ lùi dịch `soothe_until_ts` để giữ phần thời lượng còn lại). `analyze_utterance` tách mệnh đề theo `,.;!?`, lọc phủ định 3 token (bỏ `"đừng"`), loại `"con" + con vật`, nhận `"mày là đứa/thằng ..."`, kiểm cổng câu không dấu 3b.2 (đại từ pet + `the/qua/vay`) TRƯỚC khi chọn khái niệm bằng 2a/2b/2c trên toàn bộ `concepts` (kể cả `valence = 0`), bỏ qua khen mơ hồ (`AMBIGUOUS_PRAISE_PARTICLES`). Chửi tăng `stress` (trần 100) và `hurt` (không trần) theo `15.0 * eff_sensitivity / 50`; `hurt` phai theo hàm mũ (`HURT_DECAY_RATE=0.25`) về sàn `scar`; vượt ngưỡng `60` hoặc giật mình lúc `safe_streak > 0` cộng vào `scar` (đỉnh `scar_peak`, sàn `scar_floor = 0.25 * scar_peak`). Khen rõ nghĩa giảm tức thì nhỏ (`ratio * 5.0 * heal_capacity`), kích hoạt/gia hạn dịu nếu mạnh hơn, đếm lặp trong `(now - 600, now]` (`0.5^(n-1)`), và chữa `scar` khi `(hurt - scar) < 20` với các lần khen cách `>= 120s` (dùng `safe_streak` sau khi tăng) cộng thêm chữa phụ theo ngày sạch địa phương (`1.0`/ngày).
  - **Mô hình cảm xúc thuần (`compute_emotion` + `mind/expressions.py`, Slice 3b.4 → 3b.5):** hàm thuần `compute_emotion(state, now)` nhận state dự phóng chỉ-đọc (`Engine.get_emotion_state()` / `peek_*`, 0 ghi DB, không làm biến đổi `state`), trả `(primary, tags)` theo thứ tự ưu tiên `so_set > doi > tui > buon > phan_khich > hanh_dien > to_mo > vui > binh_thuong` và tối đa `EMOTION_MAX_TAGS = 2` tag phụ (`met` chỉ theo `tired`, `canh_giac`, `dang_nguoi`, `yen_tam`). Cảm xúc dương chỉ làm `primary` khi không rơi vào cảm xúc âm và `(hurt - scar) < HURT_CALM_LEVEL (20)`; khi `tired=True`, `phan_khich` bị chặn làm `primary` và rơi xuống `hanh_dien`/`to_mo`/`vui`. Các mức dương (`vui`, `to_mo`, `hanh_dien`, `phan_khich`) cộng dồn từ sự kiện (có chống cày), dập `* 0.25` khi bị chửi, và phai tuyến tính theo thời gian thực.
  - **Hợp đồng dữ liệu biểu cảm 6 trường cho bộ vẽ `slice 4` (`mind/expressions.py`):** mọi mục trong `EMOTION_EXPRESSIONS` (đủ 9 primary) đều trả về dict chuẩn gồm đủ 6 trường dữ liệu thuần **`expression`, `eyes`, `mouth`, `posture`, `brow`, `aura`** (kèm `primary` và `tags` từ `get_expression()`). Trong đó `brow` và `aura` là 2 trường mới thêm từ `3b.4.1`; `locked_fields` đảm bảo tag đứng trước thắng trên trường trùng (`yen_tam` dùng `aura="warm_calm"` để không đè `mouth`/`posture`). *(Ghi chú lịch sử: "Hiện chưa có bộ vẽ, sẽ dựng ở `slice 4`" — đã thay thế từ `slice-4a`..`4f.7` bởi `PetBodyWindow` / `ui/pet_canvas.py` / `ui/character_painter.py`; nhãn cảm xúc bằng chữ chỉ hiện qua `Engine.format_debug_status()` khi bật cờ `debug`.)*
- **Nhật ký & thói quen (`mind/diary.py`, Slice 3b.3):** ghi 13 loại sự kiện không chứa nội dung chat (`teach_concept`, `teach_rule`, `teach_reply`, `reinforce`, `correct`, `praise_clear`, `praise_ambiguous`, `insult`, `rule_keep`, `rule_break`, `tired_enter`, `tired_refuse`, `app_open`) theo `local_date`/`local_hour` địa phương (`5..11` sáng, `12..17` chiều, `18..22` tối, `23` & `0..4` khuya). `record_session_open()` tính `gap_seconds` trước (fallback `MAX(last_ts_utc)` ở `diary_daily_summary`, kẹp `>= 0` khi đồng hồ lùi), đồng bộ tính cách hình thành trước khi gộp, gộp nguyên tử & lũy đẳng các dòng cũ hơn `30` ngày vào `diary_daily_summary`, rồi phát tối đa 1 câu chào gặp lại/phiên khi `gap >= 86400s` (ấm áp/nũng nhẹ khi `openness >= 0.55` và hôm nay không `insult`, trung tính khi ngược lại, cấm tuyệt đối trách móc). `/nhatky` thuần chỉ-đọc, trong suốt với `last_turn_context` và dùng được cả lúc mệt/`doi`/`so_set`, trả lời hôm nay (3–5 câu) và tối đa 3 nhận xét thói quen 7 ngày.
- **Tính cách hình thành lớp 0 (`mind/personality.py`, Slice 3b.6):** lưu 3 chỉ số liên tục (`warmth=65`, `caution=0`, `caution_peak=0`, `curiosity_habit=50`) + `openness = clamp((warmth - 0.8*caution)/100, 0, 1)`. Chỉ đồng bộ các ngày địa phương đã hoàn tất tới `yesterday` khi `record_session_open()` hoặc lúc qua ngày mới ở lượt chat kế tiếp (`get_diary_day_counts_by_date` dùng `MAX(raw, summary)` chống đếm đôi, chặn 365 ngày); khởi tạo/migrate đặt `last_synced_date = yesterday` không replay nhật ký cũ. Ngày có `insult` tăng `caution`/giảm `warmth` (hỗn hợp nhân `0.5x` cho phần tử tế); ngày sạch tử tế mở lòng dần; ngày vắng hoặc không có sự kiện tử tế chỉ hạ `caution` `0.5`/ngày về sàn `0.15 * caution_peak` (khi ở sàn ngày sạch giảm `caution_peak` `0.5`/ngày), **không phạt khi vắng**; `rule_break` không tác động `caution`/`warmth`. Chỉnh nhẹ `eff_sensitivity`, hệ số khen (`0.75..1.15`), giãn cooldown `ask_word` `2x` khi dè dặt, và lệnh debug `/tinhcach [reset]`.

## 6. Bảng hằng số & Đo RAM nền

Toàn bộ hằng số tuning (tên, giá trị, file, ý nghĩa) được tách riêng tại [docs/CONSTANTS.md](CONSTANTS.md) để giữ tài liệu kiến trúc tổng quan ngắn gọn dưới 400 dòng.

**Đo RAM nền (`slice-3b.5.2`, `sensors/mem_stats.py`):**
- Chỉ số đo là **Windows Working Set** (`WorkingSetSize` và `PeakWorkingSetSize` từ `PROCESS_MEMORY_COUNTERS`). Working set bao gồm cả các DLL dùng chung nên hơi cao hơn bộ nhớ riêng (*private bytes*); chấp nhận vì là cách đo thận trọng.
- Cờ cảnh báo trên `Engine.format_debug_status()` (chỉ khi `debug=True`, không ghi DB): `[VƯỢT CỨNG]` khi `peak >= 500.0 MB`; `[CAO]` khi `rss >= 350.0 MB`; `[ĐỈNH CAO]` khi `peak >= 350.0 MB` mà `rss < 350.0 MB`.

| Mốc đo (`slice-3b.5.2`, Windows 64-bit) | DB | RSS (`WorkingSetSize`) | Đỉnh (`PeakWorkingSetSize`) | So với 350 MB / 500 MB |
|---|---|---|---|---|
| (a) Python vừa chạy (chỉ import `sensors.mem_stats`) | — | `14.5 MB` (`14.49`) | `14.5 MB` (`14.49`) | Đạt (~4.1% / ~2.9%) |
| (b) `ChatWindow` mở, nhàn rỗi | DB tạm mới | `30.5 MB` (`30.53`) | `30.5 MB` (`30.54`) | Đạt (~8.7% / ~6.1%) |
| (b) `ChatWindow` mở, nhàn rỗi | Bản sao `mind.db` thật | `30.6 MB` (`30.63`) | `30.6 MB` (`30.63`) | Đạt (~8.8% / ~6.1%) |
| (c) `ChatWindow` sau 20 lượt chat/dạy/hỏi | DB tạm mới | `31.0 MB` (`31.02`) | `31.0 MB` (`31.03`) | Đạt (~8.9% / ~6.2%) |
| (c) `ChatWindow` sau 20 lượt chat/dạy/hỏi (`3b.5.2`) | Bản sao `mind.db` thật | `31.1 MB` (`31.09`) | `31.1 MB` (`31.10`) | Đạt (~8.9% / ~6.2%) |
| (c') `ChatWindow` mở/nhàn rỗi (`3b.3` sau nhật ký) | DB tạm mới / Bản sao `mind.db` | `31.6` / `31.6 MB` (`31.55` / `31.64`) | `31.6` / `31.6 MB` (`31.55` / `31.65`) | Đạt (~9.0% / ~6.3%) |
| (d') `ChatWindow` sau 20 lượt gồm `/nhatky` (`3b.3`) | DB tạm mới / Bản sao `mind.db` | `31.3` / `31.4 MB` (`31.31` / `31.35`) | `31.3` / `31.4 MB` (`31.32` / `31.36`) | Đạt (~9.0% / ~6.3%) |
| (e') `ChatWindow` mở/nhàn rỗi (`3b.6` lớp 0) | DB tạm mới / Bản sao `mind.db` | `31.6` / `31.8 MB` (`31.60` / `31.83`) | `31.6` / `31.8 MB` (`31.61` / `31.84`) | Đạt (~9.1% / ~6.4%) |
| (f') `ChatWindow` sau 20 lượt gồm `/tinhcach`, `/nhatky` (`3b.6`) | DB tạm mới / Bản sao `mind.db` | `32.3` / `32.4 MB` (`32.30` / `32.44`) | `32.3` / `32.4 MB` (`32.30` / `32.44`) | Đạt (~9.3% / ~6.5%) |
| (g1) `PetBodyWindow` mở & nhàn rỗi (`slice-4a`) | DB tạm mới / Bản sao `mind.db` | `32.1` / `33.3 MB` (`32.14` / `33.27`) | `32.1` / `33.3 MB` (`32.14` / `33.27`) | Đạt (~9.5% / ~6.7%) |
| (g2) `PetBodyWindow` sau 20 lượt + 9 biểu cảm (`slice-4a`) | DB tạm mới / Bản sao `mind.db` | `32.9` / `32.8 MB` (`32.92` / `32.78`) | `32.9` / `32.8 MB` (`32.92` / `32.79`) | Đạt (~9.4% / ~6.6%) |
| (g3) `PetBodyWindow` + `DebugPanel` + preview + tua (`slice-4a`) | DB tạm mới / Bản sao `mind.db` | `32.9` / `33.1 MB` (`32.90` / `33.14`) | `32.9` / `33.1 MB` (`32.91` / `33.15`) | Đạt (~9.5% / ~6.6%) |
| (h) `PetBodyWindow` đi dạo 60 khung (`slice-4a.5`, vẽ thuần ~`4.6 ms` / full ~`14.9 ms`) | DB tạm mới | `34.07 MB` | `34.09 MB` | Đạt (~9.7% / ~6.8%) |
| (i1) `PetBodyWindow` Pebble / 1 sprite / 13 sprite ở **DPI 100% `200×200`** (`slice-4d.1`, cold ~`21.8 ms`, warm ~`0.66 ms` thuần) | DB tạm mới | `36.12` / `41.91` / `45.94 MB` | `36.13` / `41.91` / `45.94 MB` | Đạt (~13.1% / ~9.2%) |
| (i2) `PetBodyWindow` Pebble / 1 sprite / 13 sprite ở **DPI 150% `300×300`** (`slice-4d.1`, cold ~`44.6 ms`, warm ~`2.49 ms` thuần) | DB tạm mới | `36.06` / `46.15` / `55.21 MB` | `36.07` / `46.16` / `55.21 MB` | Đạt (~15.8% / ~11.0%) |

## 7. Quy ước làm việc

- **Chạy ứng dụng & test (trong `my_pet/`):**
  - GUI: `python main.py [--db PATH] [--debug | --no-debug]`
  - CLI: `python cli.py [--db PATH] [--debug | --no-debug]`
  - Test: `python -m unittest discover -s tests -v` (nên đặt `PYTHONUTF8=1` trên Windows PowerShell).
- **Cờ `debug`:** đọc từ `config.json` (mặc định `true`), ghi đè bằng `--debug`/`--no-debug`; tắt sẽ ẩn thanh trạng thái UI/CLI và bỏ số liệu ở câu đáp `/giu`, `/chieu`.
- **Inject clock trong test:** tuyệt đối không `time.sleep()`; inject `_FakeClock` cho `clock` (`time.monotonic`, TTL 60s & cooldown 600s) và `wall_clock` (`time.time`, hồi năng lượng & giảm stress) vào `db.init_schema` và `Engine`.
- **Git & đặt tên slice:** nhóm tính năng theo lát (`slice-1`, `slice-2`, `slice-3a`, `slice-3b`), bản vá nhỏ thêm hậu tố số (`slice-2.1`, `slice-3a.1`..`3a.7`, `slice-3b.2.1`); commit từng slice đạt 100% test và gắn tag trùng tên slice (`git tag slice-...`).

## 8. Trạng thái hiện tại

- **Các slice đã xong theo `git tag`:** `slice-2` (gồm lát 1+2), `slice-2.1`, `slice-3a`, `slice-3a.1`..`3a.7`, `slice-3b.1`, `slice-3b.2`, `slice-3b.2.1`, `slice-3b.2.2`, `slice-3b.2.2.1`, `slice-3b.2.3`, `slice-3b.2.3.1`, `slice-3b.4`, `slice-3b.4.1`, `slice-3b.5`, `slice-3b.5.1`, `slice-3b.5.2`, `slice-3b.3`, `slice-3b.6`, `slice-3b.6.1`, `slice-4a`, `slice-4a.1`, `slice-4a.1.1`, `slice-4a.1.2`, `slice-4a.2`, `slice-4a.3`, `slice-4a.3.0`, `slice-4a.3.1`, `slice-4a.3.2`, `slice-4a.4`, `slice-4a.4.1`, `slice-4a.4.2`, `slice-4a.4.3`, `slice-4a.5`, `slice-4d.1`, `slice-4d.1.1`, `slice-4c.1`, `slice-4c.1.1`, `slice-4c.1.1.1`, `slice-4c.1.2`, `slice-4c.1.3`, `slice-5a.1`, `slice-5a`, `slice-5a.3`, `slice-4c.1.3.1`, `slice-4c.1.3.2`, `slice-4c.1.3.2.1`, `slice-4e.1`, `slice-4e.1.1`, `slice-4e.2`, `slice-4e.1.2`, `slice-4e.1.3`, `slice-4e.2.1`, `slice-4e.2.2`, `slice-5a.4`, `slice-3b.2.4`, `slice-4f.1`, `slice-4f.2`, `slice-4f.3`, `slice-4f.6`, `slice-4f.7`.
- **Module mới bổ sung sau `4a`:** `ui/character_painter.py` (`CharacterPainter`, `PebblePainter`, `SpritePainter`), `ui/character_dialog.py`, `ui/climb_motion.py`, `ui/bubble_view.py`, `ui/skin.py`, `ui/settings_store.py`, `ui/settings_window.py`, `ui/context_menu.py`, `sensors/startup_reg.py`, `core/app_paths.py`, `core/single_instance.py`.
- **Trạng thái phiên bản:** `slice-4f.7` đã commit/tag (`0d19dd4`, `379/379`); chuẩn bị phát hành **`v1.0.0-beta.1`** (`APP_VERSION = "1.0.0-beta.1"`, **`380/380`** test pass, schema version `12`, migration mới nhất: `012_personality.sql`).
- **Thứ tự slice còn lại:** **phát hành v1 beta** (`1.0.0-beta.1`) → `slice-4f.4` (dạy nhanh cơ bản, hoãn sau beta) → `slice-4f.5` (xóa/khôi phục dữ liệu, hoãn sau beta) → `slice-4c.1.4`/`4c.2`/`4c.3` (perch ở đỉnh, cạnh cửa sổ thật cần `sensors/window_edges.py`, cắn treo) → `slice-4b` (chán/cô đơn; không thúc giục, không phạt khi vắng) → trợ lý đợt 1 → lớp 1 (5 bước) → phần sau (đề xuất, chưa duyệt): nhận biết hoàn cảnh → trò nhỏ với pet → xem cùng → khung kỹ năng → thao tác bằng làm mẫu. *(`slice-4d.2` tạm dừng theo yêu cầu; `SPIKE B` hoãn hẳn; `slice-4f.2` còn nợ thử tay khởi động lại Windows.)*

## 9. Lệch / Rủi ro

1. **Chưa có tính năng sắp tới:** chưa có phần `4c.1.4`/`4c.2`/`4c.3` (perch ở đỉnh, cạnh cửa sổ thật `window_edges.py`, cắn treo), `4b` (chán/cô đơn) và phần `consolidation`. `slice-4d.2` (bộ ảnh cảm xúc) đang tạm dừng; `SPIKE B` (Godot) đã hoãn hẳn. Rủi ro `slice-4d.1`: cache-miss xoay góc `150% DPI` có thể lên ~`44.6 ms` (sát khung `60 ms`).
2. **Dữ liệu chồng chéo trong schema:** tồn tại song song `vital_state` (thang `0..1`, bị `/chieu` sửa `energy`, `hunger`, `irritation` trong `mind/rules.py`) với `pet_study_energy` và `pet_stress` (thang `0..100` trong `mind/vitality.py`) — giữ nguyên tách biệt tới `slice 4` *(ghi chú lịch sử — đã qua `4f.7`, hiện vẫn giữ tách biệt)*.
3. **Bảng & trường chưa khai thác:** bảng `memories` / `memories_fts` chỉ được test FTS ở `tests/test_slice1.py`, chưa có luồng sản phẩm nào ghi/đọc; hai chỉ số `memory` và `stubbornness` trong `pet_traits` mới chỉ lưu, chưa tác động hành vi.
4. **Luồng `phrase_memory` bị rẽ nhánh một nửa:** `Engine` vẫn hỗ trợ dạy `dạy nói:` vào `phrase_memory`, nhưng nhánh `chat` không còn gọi `language.generate()` từ Slice 3a.3; hàm `language.correct()` giữ lại chỉ để phục vụ test cũ (`test_slice2.py`), và `language.find_unknown_word()` vẫn đọc `phrase_memory` (`next_token` và `context_key`) làm từ đã biết.
5. ~~**Xung đột khóa khái niệm không dấu (`concepts.key` UNIQUE):**~~ **Đã vá ở `slice-3b.2.3`** (`norm_key`/`input_norm` + tra cứu 2 tầng `2a/2b/2c`); mở rộng chửi không dấu ngoài cổng 3b.2 (vd `"do khon nan"`) để backlog.
6. **Ngoại lệ chiều phụ thuộc `storage/db.py -> mind/vitality.py` (và `text_norm`):** `storage/db.py` / `storage/queries.py` import lười `mind.vitality` (seed traits/energy/stress) và `core.text_norm` (backfill `norm_key` & tương thích ngược `<v9`).
7. **Trùng lặp & phân tán hằng số:** từ đệm, từ phủ định, dấu câu được định nghĩa lặp lại ở nhiều nơi (`_TRAILING_FILLERS` trong `core/text_norm.py`, `_EDGE_PUNCT_RE` lặp ở 3 file, tập phủ định ở `mind/language.py` và `mind/emotion.py`, `IGNORED_WORDS` tự lặp giữa không dấu và có dấu); một phần hằng số nằm ngoài `mind/vitality.py` (như ngưỡng `will.py`, `rules.py`, `engine.py`, `language.py`).
8. **Khoảng trống kiểm thử:** `ui/chat_window.py` và `main.py` chưa có test GUI thực tế (mới test import, không SQL và helper ghi log ở `test_slice3a5.py`/`test_slice3a6.py`); `cli.py` chỉ có `test_slice1.py` kiểm `handle_line`, chưa test hàm `main()`. *(Các test kiểm tra version mới nhất đã chuyển sang `db.get_latest_schema_version()` ở `slice-3b.2.3`.)*
9. **Môi trường git & TODO:** chưa có `TODO`/`FIXME` nào bị bỏ quên trong code; tuy nhiên lệnh `git push` từ sandbox gặp lỗi chứng chỉ Schannel (`SEC_E_UNTRUSTED_ROOT`), cần user tự push ở máy ngoài khi cần đồng bộ remote.

## 10. Câu hỏi còn mở

1. **Đã quyết (Q2):** giữ nguyên `vital_state` đến `slice 4` *(ghi chú lịch sử — đã qua `4f.7`, hiện vẫn giữ tách biệt)*.
2. **Đã quyết (Q4):** giữ nguyên `phrase_memory`.
3. **Đã quyết (Q5 — `slice-3b.5.1`):** câu vừa khen vừa chửi nhắm vào pet được coi là **chửi nhẹ** — nhân `MIXED_INSULT_FACTOR = 0.6` lên stress, hurt và sẹo; phần khen bị vô hiệu hoàn toàn; đáp theo nhánh chửi.
4. **Backlog chửi không dấu mở rộng:** tạm hoãn ở `3b.2.3` (ví dụ `"do khon nan"` xung đột `"do"` = `"vì"`), chờ thiết kế riêng nếu muốn mở rộng sau.
5. **Biểu cảm Pebble đã đạt chưa:** tạm dừng chỉnh để ưu tiên `slice-4c`, chờ người dùng quay lại liệt kê trạng thái cần sửa.
6. **Pebble chỉ là mặc định tạm thời**, chưa phải nhân vật vĩnh viễn.
7. **Nhân vật upload:** chốt dùng bộ ảnh theo cảm xúc (`slice-4d.2`, đang tạm dừng) hay chỉ giữ một ảnh duy nhất.
8. **Đóng gói đa nền tảng:** bạn bè sẽ chạy bản đóng gói Windows (`slice-5a`) hay cần hỗ trợ thêm nền tảng khác.
