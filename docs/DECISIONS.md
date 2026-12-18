# Quyết định thiết kế

## Hướng sản phẩm
- Pet là một đứa trẻ được nuôi/dạy; cảm xúc ĐA DẠNG (dương và âm).
- Cảm xúc hiển thị bằng BIỂU CẢM CỦA HÌNH PET (slice 4), không phải chữ trên UI. Nhãn chữ chỉ hiện khi bật cờ debug.
- Chán/cô đơn (lâu không tương tác): bỏ khỏi slice 3b, để slice 4.
- Muốn có: nhật ký tính cách/thói quen (3b.3), pet ốm + thuốc (junk file cho ăn từ desktop), giải trí chung có thể gây nghiện (chưa xếp slice). Ý phụ chưa chốt: dạy pet chơi Anime Adventures (Roblox).

## Stress, khen và chửi
- "mày giỏi quá" và khen + trợ từ nhấn (quá/thật/ghê/thế/vậy/dữ) thường là mỉa: TRUNG LẬP, không đổi stress. Chỉ khen rõ nghĩa mới giảm stress. Lý do: chặn trò chửi rồi khen mỉa để xóa stress.
- Khen không xóa stress tức thì: giảm ngay một chút + "hiệu ứng dịu" kéo dài; mạnh hay yếu tùy khen so với tổn thương (hurt) gần đây; khen lặp giảm dần.
- Hurt không phai đều: phai theo tỉ lệ về sàn = scar (vết sẹo). Sẹo có SÀN lành (scar_floor = 25% đỉnh sẹo), lành chậm bằng chăm sóc (khen đều, cách nhau >= 120s, khi phần đau trên sàn thấp) và rất chậm theo ngày. Chửi khi đang có chuỗi khen thì giật mình: tăng sẹo nhẹ, reset chuỗi. Sẹo làm pet nhạy cảm hơn (eff_sensitivity) và giảm khả năng tự lành. Hằng số xem `CONSTANTS.md` (đã triển khai ở 3b.2.2).
- Câu vừa khen vừa chửi nhắm vào pet: ĐỀ XUẤT chửi thắng, khen trong cùng câu bị bỏ qua (CHƯA triển khai, chờ người dùng chốt).
- Chửi không dấu mở rộng (vd `"do khon nan"`): ĐỂ BACKLOG, chưa làm ở `3b.2.3` (giữ nguyên quy tắc không dấu 3b.2 vì `"do"` không dấu đụng với `"do"` nghĩa `"vì"`).
- Nợ kỹ thuật `storage/queries.py` (ĐỂ BACKLOG): xóa `_table_has_column` và nhánh tương thích bảng `< v9` (`upsert_concept`, `get_concept_by_norm_key`) khi các fixture test migrate cũ (`test_slice2`, `test_slice3b1`, `test_slice3b2`, `test_slice3b22`) chuyển sang chèn/truy vấn bằng SQL thuần đúng schema thời điểm đó.
- **Thay đổi hành vi ở `3b.4` so với `3b.2` (chỉ khi `scar >= 40`):** thứ tự ưu tiên biểu cảm là `so_set > doi > tui > buon > binh_thuong`. Khi `primary == "so_set"` (`scar >= 40.0` và `stress >= 50.0` hoặc `hurt - scar >= 20.0`), pet luôn đáp bằng giọng sợ sệt (`STRESS_REPLIES["so_set"]`) ngay cả lúc `stress >= 80` hay chat trung tính — **không** dùng `SULK_IDLE_REPLIES`, **không** từ chối nói chuyện, và vẫn chặn `ask_word`. Nếu `scar < 40` và `stress >= 80` thì giữ nguyên hành vi `doi` như `3b.2`.
- **Thay đổi overlay biểu cảm ở `3b.4.1`:** thêm `brow` và `aura="none"` làm trường mặc định cho mọi biểu cảm gốc; sửa `"canh_giac"` thành `{"brow": "wary", "posture": "tense"}` và dùng `locked_fields` trong `get_expression()` để tag đứng trước thắng trên trường trùng (khi đi cùng `"met"` thì `"met"` giữ `eyes`/`posture`, `"canh_giac"` giữ `brow="wary"`). Chuyển `"yen_tam"` thành `{"aura": "warm_calm"}` nên `binh_thuong + yen_tam` không còn đặt `mouth="soft_smile"` / `posture="relaxed"`, giúp tránh đè lên biểu cảm chính ở các slice sau.
- **Thay đổi hành vi ở `3b.5` (`so_set` + khen):** khi pet nhận lời khen rõ nghĩa nhưng sau đó `primary` **vẫn còn `so_set`**, pet tiếp tục đáp bằng giọng sợ sệt `STRESS_REPLIES["so_set"]` (thay vì `LOW_RATIO_PRAISE_REPLIES`/`HAPPY_REPLIES` như ở `3b.4`); chỉ khi lời khen kéo pet thoát khỏi `so_set` mới dùng câu đáp khen.
- **Vòng lặp `/dung` ở `3b.5` (CHẤP NHẬN):** lặp `/dung` nhiều lần có thể bật `phan_khich`; không thêm cơ chế chặn riêng vì chỉ ảnh hưởng biểu cảm và `phan_khich` phai nhanh `4.0`/phút.

## Thứ tự slice còn lại
Đã xong đến `3b.5` (cảm xúc dương dựa trên sự kiện: `vui`, `to_mo`, `hanh_dien`, `phan_khich`, schema v10, 162/162 test). Còn lại: `3b.3` (nhật ký, lưu loại sự kiện + thời điểm UTC kèm ngày địa phương, không lưu nội dung chat) → `slice 4` (thân xác desktop).

## Quy ước làm việc với người dùng
- Trước khi code mỗi slice: đọc code, chạy test, gửi PLAN và CHỜ người dùng duyệt. Không tự đổi hằng số khi chưa được duyệt.
- Xong thì commit + tag theo tên slice, KHÔNG push (người dùng push từ terminal của họ vì lỗi TLS ở môi trường agent).
- Hằng số để MỘT chỗ (`mind/vitality.py`); test inject clock, không sleep thật; chỉ lưu số/thời điểm, không lưu nội dung chat.
