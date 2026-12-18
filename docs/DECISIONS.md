# Quyết định thiết kế

## Hướng sản phẩm
- Pet là một đứa trẻ được nuôi/dạy; cảm xúc ĐA DẠNG (dương và âm).
- Cảm xúc hiển thị bằng BIỂU CẢM CỦA HÌNH PET (slice 4), không phải chữ trên UI. Nhãn chữ chỉ hiện khi bật cờ debug.
- Chán/cô đơn (lâu không tương tác): bỏ khỏi slice 3b, để slice 4.
- Muốn có: nhật ký tính cách/thói quen (3b.3), pet ốm + thuốc (junk file cho ăn từ desktop), giải trí chung có thể gây nghiện (chưa xếp slice).
- **Mục tiêu sản phẩm (ĐÃ CHỐT):** bạn đồng hành/trợ lý ảo được nuôi như con, có thể tương tác; mở rộng dần nhiều chức năng đồng hành.
- **NGÂN SÁCH RAM (ĐÃ CHỐT):** toàn bộ tiến trình pet `< 500MB` (mức cứng); mức mềm `~350MB` (vượt thì xem lại slice vừa thêm). Mỗi slice có thành phần mới phải nêu ước lượng và số đo RAM trong PLAN/báo cáo.
- **Ràng buộc công nghệ (ĐÃ CHỐT):** các ràng buộc ở [docs/ARCHITECTURE.md](file:///c:/Users/duy/OneDrive/Desktop/PET/my_pet/docs/ARCHITECTURE.md) §1 (chỉ thư viện chuẩn, đơn luồng, không ML trong RAM) VẪN GIỮ. Slice nào cần thư viện ngoài (vd `psutil`, `pywin32`, `scikit-learn`, `onnxruntime`) hoặc thread phải xin duyệt riêng và nêu rõ lý do/đo tải. Lớp 1 ưu tiên bản thuần Python stdlib (TF-IDF n-gram ký tự + hồi quy logistic tự viết).
- **Lớp 1 (bộ phân loại hiểu câu — ĐÃ DUYỆT hướng):** thuần Python stdlib, hồi quy logistic + n-gram ký tự băm đặc trưng, chỉ lưu trọng số, không lưu câu, đặt sau giao diện `Understanding` (có bản giả cho test), chạy qua cờ `config.json`. Kết hợp bất đối xứng với luật hiện có (luật thắng khi bắt được; model chỉ bổ sung bắt chửi với ngưỡng cao; không dùng model để giảm stress/khen; có cả khen và chửi thì chửi thắng nếu người dùng chốt Q5). Ngân sách lớp 1 `< ~20MB`.
- **Lộ trình lớp 1 (ĐÃ CHỐT):** (1) giao diện + tập câu mẫu, (2) huấn luyện và so sánh luật vs model ngoại tuyến (cổng quyết định), (3) chạy bóng chỉ đếm bất đồng, (4) bật thật qua cờ, (5) học từ sửa sai của người dùng với nút đặt lại trọng số.
- **ĐÃ BỎ:** pet tự chơi game ngoài (Roblox/Anime Adventures), vì cần nhận diện hình ảnh, nặng máy và rủi ro vi phạm điều khoản.
- **ĐÃ CHỐT hướng giải trí (chưa xếp slice):** (a) xem phim/video cùng: nhận biết hoàn cảnh bằng tên tiến trình/cửa sổ qua API Windows thông thường (không hook, không chụp màn hình), phản ứng theo độ lớn âm thanh, phụ đề `.srt` tùy chọn; chỉ ánh xạ sang LOẠI hoạt động rồi bỏ tên cửa sổ, nhật ký chỉ ghi loại sự kiện và thời lượng; (b) trò nhỏ với pet trong app (oẳn tù tì, ca-rô, đoán số, nối từ...), tốn năng lượng, học thói quen bằng thống kê; (c) xem người dùng chơi game ngoài: chỉ biết tên tiến trình và thời lượng. Có cờ tắt. Không thiết kế cơ chế gây nghiện: năng lượng là giới hạn thật, pet không thúc giục, không phạt khi vắng.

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

## Ý tưởng, chưa xếp slice (CHƯA duyệt)
- **Tính cách hình thành từ cách đối xử (khen/chửi/dạy/giữ luật/nhịp giờ giấc):** chỉ số hình thành trôi chậm (ngày/tuần) chồng lên chỉ số bẩm sinh, chỉ chỉnh các hệ số có sẵn, có trần/sàn, có hồi phục (cùng triết lý với sẹo), cho xem và đặt lại ở debug. Chỉ lưu số, loại sự kiện, thời điểm.
- **Học "phong cách nói" của người dùng:** cần xử lý nội dung chat, mâu thuẫn nguyên tắc không lưu chat; chỉ làm khi người dùng duyệt riêng.
- **Thao tác hệ thống kiểu "con trỏ thứ hai":** pet học kỹ năng bằng cách XEM người dùng làm mẫu; chỉ làm khi được yêu cầu; mỗi kỹ năng tốn năng lượng và có thành thạo; cắt bước thừa (bỏ chuyển động chuột, luật loại bước hủy/hoàn tác, so khớp 2-3 lần làm mẫu để tìm lõi và tham số, hỏi lại người dùng bằng `/dung` `/sai`); ghi sự kiện ngữ nghĩa qua UI Automation/COM, không ghi tọa độ; KHÔNG ghi chữ người dùng gõ; chỉ ghi khi bật chế độ dạy; danh sách ứng dụng cho phép; không hành động phá hủy ở giai đoạn đầu; xác nhận trước khi chạy kỹ năng mới; phím dừng khẩn; con trỏ ảo. Cần slice ĐO THỬ trước (ghi một buổi thao tác Word, xem bao nhiêu sự kiện hữu ích). Cần xin ngoại lệ thư viện ngoài khi tới lượt.
- **Công cụ debug cho slice 4 (chỉ khi bật cờ debug):** tua thời gian (`+10 phút`/`+6 giờ`/`+1 ngày`) dùng đồng hồ inject, bảng trạng thái, nút đặt trạng thái mẫu, nút đặt lại, dòng RAM tiến trình.

## Thứ tự slice còn lại (ĐỀ XUẤT, chưa duyệt)
Đã xong đến `3b.5` (cảm xúc dương dựa trên sự kiện: `vui`, `to_mo`, `hanh_dien`, `phan_khich`, schema v10, 162/162 test). Đề xuất còn lại (chưa duyệt): `3b.5.1` → `3b.5.2` (đo RAM) → `3b.3` → tính cách hình thành (lớp 0) → lớp 1 (5 bước) → `slice 4` (kèm công cụ debug) → nhận biết hoàn cảnh → trò nhỏ với pet → xem cùng → khung kỹ năng → thao tác bằng làm mẫu.

## Quy ước làm việc với người dùng
- Trước khi code mỗi slice: đọc code, chạy test, gửi PLAN và CHỜ người dùng duyệt. Không tự đổi hằng số khi chưa được duyệt.
- Xong thì commit + tag theo tên slice, KHÔNG push (người dùng push từ terminal của họ vì lỗi TLS ở môi trường agent).
- Hằng số để MỘT chỗ (`mind/vitality.py`); test inject clock, không sleep thật; chỉ lưu số/thời điểm, không lưu nội dung chat.
