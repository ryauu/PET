# my_pet

`my_pet` là pet desktop có bộ não tự học dựa trên SQLite.

- **Trạng thái hiện tại:** `slice-3b.2.2.1` (131/131 test pass, schema v8)
- **Chạy GUI:** `python main.py` (tùy chọn `--db <đường_dẫn>`, `--debug` / `--no-debug`)
- **Chạy CLI:** `python cli.py` (tùy chọn `--db <đường_dẫn>`, `--debug` / `--no-debug`)
- **Chạy kiểm thử:** `python -m unittest discover -s tests -v`
- **Tài liệu thiết kế:**
  - [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — kiến trúc, luồng xử lý, schema, trạng thái và rủi ro
  - [docs/CONSTANTS.md](docs/CONSTANTS.md) — bảng toàn bộ hằng số trong code
  - [docs/DECISIONS.md](docs/DECISIONS.md) — các quyết định thiết kế và thứ tự slice
- **Lưu ý:** `storage/mind.db`, `*.db`, `storage/backups/`, và `storage/error.log` là dữ liệu cục bộ, không đưa lên git (đã chặn trong `.gitignore`).
