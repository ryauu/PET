# Bảng hằng số cấu hình ProjectPet (`my_pet`)

Tài liệu liệt kê toàn bộ các hằng số điều chỉnh và tham số mặc định có trong code tại thời điểm `v1.0.0-beta.1` (sau `slice-4f.7`; gồm các hằng số lõi `mind/vitality.py`, hằng số `WALK_*` tại `slice-4a.5`, `CHARACTER_*` tại `slice-4d.1`, `CLIMB_*`/`FLOOR_*`/`DROP_*` tại `slice-4c.1`–`slice-4c.1.3`, `SETTINGS_*`/`PET_SIZE_*`/`MENU_*` tại `slice-4f.1`–`slice-4f.7` trong `ui/ui_config.py`, `380/380` test).

## 1. Chỉ số bẩm sinh, năng lượng học, cảm xúc và stress (`mind/vitality.py`)

| Hằng số | Giá trị | Ý nghĩa |
|---|---|---|
| `TRAIT_MIN` | `55.0` | Ngưỡng dưới khi random 4 chỉ số bẩm sinh |
| `TRAIT_MAX` | `90.0` | Ngưỡng trên khi random 4 chỉ số bẩm sinh |
| `ENERGY_MIN` | `0.0` | Sàn năng lượng học |
| `ENERGY_MAX` | `100.0` | Trần năng lượng học |
| `ENERGY_INITIAL` | `100.0` | Năng lượng học khởi tạo |
| `TEACH_BASE_COST` | `10.0` | Chi phí năng lượng gốc mỗi lượt dạy thành công |
| `FOCUS_COST_REDUCTION` | `0.5` | Hệ số giảm chi phí tối đa theo `focus / 100` |
| `TEACH_MIN_COST` | `2.0` | Chi phí tối thiểu mỗi lượt dạy |
| `ENERGY_REGEN_PER_MINUTE` | `2.0` | Tốc độ tự hồi năng lượng mỗi phút |
| `ENERGY_REGEN_PER_SEC` | `2.0 / 60.0` | Tốc độ tự hồi năng lượng mỗi giây |
| `TIRED_ENTER_THRESHOLD` | `20.0` | Ngưỡng năng lượng vào trạng thái mệt (`< 20`) |
| `TIRED_EXIT_THRESHOLD` | `50.0` | Ngưỡng năng lượng thoát trạng thái mệt (`>= 50`) |
| `UI_ENERGY_REFRESH_MS` | `5000` | Chu kỳ `root.after()` cập nhật nhãn trạng thái UI (ms) |
| `TIRED_REPLY_TEXT` | `"Con mệt rồi, cho con nghỉ một chút rồi dạy tiếp nha."` | Câu từ chối khi bị mệt |
| `VALENCE_NEGATIVE` | `-1.0` | Giá trị `concepts.valence` khi dạy là từ xúc phạm |
| `VALENCE_POSITIVE` | `1.0` | Giá trị `concepts.valence` khi dạy là từ khen |
| `NEGATIVE_VALENCE_KEYS` | `{"xuc pham", "tu xuc pham", "loi xuc pham", "tu chui", "loi chui", "chui the", "noi xau", "tu xau", "bat lich su", "tuc tiu", "thieu van hoa"}` | Nhãn B (khóa bỏ dấu) kích hoạt valence âm khi dạy `"A là B"` |
| `POSITIVE_VALENCE_KEYS` | `{"khen", "tu khen", "loi khen", "khen ngoi", "tu khen ngoi", "khen thuong", "tu tot", "loi tot", "yeu thuong", "tich cuc"}` | Nhãn B (khóa bỏ dấu) kích hoạt valence dương khi dạy `"A là B"` |
| `STRESS_MIN` | `0.0` | Sàn stress |
| `STRESS_MAX` | `100.0` | Trần stress |
| `STRESS_INITIAL` | `0.0` | Stress khởi tạo |
| `STRESS_BASE_INCREASE` | `15.0` | Độ tăng stress gốc cho 1 lần bị chửi (chưa nhân `sensitivity/50`) |
| `STRESS_SENSITIVITY_BASE` | `50.0` | Mẫu số chuẩn hóa chỉ số `sensitivity` |
| `STRESS_DECAY_PER_MINUTE` | `2.0` | Tốc độ tự giảm stress mỗi phút |
| `STRESS_DECAY_PER_SEC` | `2.0 / 60.0` | Tốc độ tự giảm stress mỗi giây |
| `PRAISE_INSTANT_MAX` | `5.0` | Giảm stress tức thì tối đa khi khen (`ratio * 5.0 * heal_capacity`) |
| `PRAISE_SOOTHE_GAIN` | `2.0` | Hệ số cộng thêm cho tốc độ hồi dịu (`1 + ratio * 2.0 * heal_capacity`) |
| `PRAISE_SOOTHE_MAX_SEC` | `600.0` | Thời lượng hiệu ứng dịu tối đa (giây, nhân `ratio`) |
| `PRAISE_BASE_STRENGTH` | `20.0` | Sức khen gốc mỗi lần khen rõ nghĩa |
| `PRAISE_REPEAT_DECAY` | `0.5` | Hệ số suy giảm khi khen lặp (`0.5 ** (n - 1)`) |
| `PRAISE_REPEAT_WINDOW_SEC` | `600.0` | Cửa sổ đếm số lần khen lặp (giây) |
| `PRAISE_RELIEF_CAP` | `100.0` | Trần phần trăm sức khen (`PRAISE_RELIEF_CAP / 100.0`) |
| `PRAISE_HIGH_RATIO_THRESHOLD` | `0.6` | Ngưỡng `ratio >= 0.6` để đáp vui thay vì còn giận |
| `HURT_DECAY_RATE` | `0.25` | Tốc độ phai `hurt` về sàn `scar` mỗi phút |
| `SCAR_MAX` | `80.0` | Trần tối đa của sẹo (`scar`) |
| `SCAR_FLOOR_RATIO` | `0.25` | Tỉ lệ sàn sẹo (`scar_floor = scar_peak * 0.25`) |
| `HURT_SCAR_THRESHOLD` | `60.0` | Ngưỡng `hurt` khi bị chửi vượt lên sẽ cộng `SCAR_GAIN` |
| `SCAR_GAIN` | `5.0` | Mức tăng sẹo gốc khi vượt ngưỡng `60` |
| `SCAR_STARTLE_GAIN` | `1.5` | Mức tăng sẹo gốc khi bị chửi lúc `safe_streak > 0` |
| `CARE_MIN_GAP_SEC` | `120.0` | Khoảng cách tối thiểu giữa 2 lần khen chất lượng |
| `CARE_HEAL_BASE` | `0.4` | Lượng chữa sẹo cơ bản mỗi lần khen chất lượng |
| `CARE_STREAK_SCALE` | `5.0` | Mẫu số nhân chuỗi chăm sóc `1 + safe_streak / 5.0` |
| `HURT_CALM_LEVEL` | `20.0` | Ngưỡng `(hurt - scar) < 20` để được chữa sẹo |
| `CARE_STREAK_EXPIRE_SEC` | `21600.0` | Hạn chuỗi chăm sóc (6 giờ không khen chất lượng) |
| `SCAR_HEAL_PER_DAY` | `1.0` | Lượng lành sẹo phụ mỗi ngày địa phương trọn vẹn không bị chửi |
| `SCAR_SENSITIVITY_DIV` | `100.0` | Mẫu số tăng nhạy cảm theo sẹo `1 + scar / 100` |
| `SENSITIVITY_CAP` | `150.0` | Trần `eff_sensitivity` |
| `HEAL_CAPACITY_FLOOR` | `0.1` | Sàn `heal_capacity = max(0.1, 1 - scar / SCAR_MAX)` |
| `STRESS_SAD_THRESHOLD` | `20.0` | Mốc stress vào mức `buon` (`20 <= stress < 50`) |
| `STRESS_HURT_THRESHOLD` | `50.0` | Mốc stress vào mức `tui` (`50 <= stress < 80`) |
| `STRESS_SULK_THRESHOLD` | `80.0` | Mốc stress vào mức `doi` (`stress >= 80`) |
| `STRESS_REPLIES` | 3 mẫu/mức (`buon`, `tui`, `doi`, `so_set`) | Câu phản hồi mặc định theo 3 mức stress + trạng thái `so_set` |
| `EMOTION_MAX_TAGS` | `2` | Số tag phụ tối đa gộp lên biểu cảm chính (`met`, `canh_giac`, `dang_nguoi`, `yen_tam`) |
| `EMOTION_SCAR_FEAR_THRESHOLD` | `40.0` | Ngưỡng `scar` tối thiểu để có thể vào trạng thái `so_set` |
| `EMOTION_FEAR_STRESS_THRESHOLD` | `50.0` | Ngưỡng `stress` kết hợp `scar` kích hoạt `so_set` |
| `EMOTION_FEAR_EXCESS_HURT_THRESHOLD` | `20.0` | Ngưỡng `(hurt - scar)` kết hợp `scar` kích hoạt `so_set` |
| `EMOTION_SCAR_TAG_THRESHOLD` | `20.0` | Ngưỡng `scar` gắn tag phụ `"canh_giac"` khi chưa đạt `safe_streak` |
| `EMOTION_SAFE_STREAK_CALM` | `3` | Chuỗi khen liên tiếp cần để tắt `"canh_giac"` / bật `"yen_tam"` |
| `POSITIVE_MIN` / `POSITIVE_MAX` | `0.0` / `100.0` | Sàn và trần các mức cảm xúc dương (`vui`, `to_mo`, `hanh_dien`, `phan_khich`) |
| `POSITIVE_ACTIVE_THRESHOLD` | `20.0` | Ngưỡng kích hoạt primary `vui`, `to_mo`, `hanh_dien` |
| `POSITIVE_EXCITED_THRESHOLD` | `45.0` | Ngưỡng kích hoạt primary `phan_khich` (tích lũy nhiều sự kiện, bị chặn khi `tired`) |
| `POSITIVE_VUI_DECAY_PER_MIN` | `1.5` | Tốc độ phai tuyến tính `vui` (điểm/phút) |
| `POSITIVE_TO_MO_DECAY_PER_MIN` | `2.5` | Tốc độ phai tuyến tính `to_mo` (điểm/phút) |
| `POSITIVE_HANH_DIEN_DECAY_PER_MIN` | `1.2` | Tốc độ phai tuyến tính `hanh_dien` (điểm/phút) |
| `POSITIVE_PHAN_KHICH_DECAY_PER_MIN` | `4.0` | Tốc độ phai tuyến tính `phan_khich` (điểm/phút) |
| `POSITIVE_VUI_PRAISE_GAIN` | `35.0` | Mức cộng `vui` khi khen rõ nghĩa (nhân `(praise_strength/PRAISE_BASE_STRENGTH) * ratio`) |
| `POSITIVE_VUI_REINFORCE_GAIN` | `20.0` | Mức cộng `vui` khi xác nhận đúng (`/dung`) |
| `POSITIVE_VUI_TEACH_GAIN` | `12.0` | Mức cộng `vui` khi dạy câu/đáp án mới thành công |
| `POSITIVE_TO_MO_ASK_WORD_GAIN` | `25.0` | Mức cộng `to_mo` khi hỏi từ lạ (`ask_word`) |
| `POSITIVE_TO_MO_NEW_CONCEPT_GAIN` | `22.0` | Mức cộng `to_mo` khi tạo khái niệm mới (không phải từ xúc phạm) |
| `POSITIVE_TO_MO_TEACH_RULE_GAIN` | `15.0` | Mức cộng `to_mo` khi dạy luật mới |
| `POSITIVE_TO_MO_ASK_GAP_SEC` | `120.0` | Khoảng cách tối thiểu (giây) giữa 2 lần cộng `to_mo` từ `ask_word` |
| `POSITIVE_HANH_DIEN_RULE_KEEP_GAIN` | `30.0` | Mức cộng `hanh_dien` khi giữ luật (`/giu`) |
| `POSITIVE_HANH_DIEN_REINFORCE_GAIN` | `22.0` | Mức cộng `hanh_dien` khi xác nhận đúng (`/dung`) |
| `POSITIVE_HANH_DIEN_KNOWLEDGE_GAIN` | `20.0` | Mức cộng `hanh_dien` khi trả lời được câu hỏi kiến thức |
| `POSITIVE_HANH_DIEN_KNOWLEDGE_GAP_SEC` | `600.0` | Cooldown (giây, `clock`) cộng `hanh_dien` dùng chung cho 3 hook hỏi kiến thức trên cùng khái niệm |
| `KNOWLEDGE_PRAISED_MAX_ENTRIES` | `256` | Trần cứng số khóa lưu trong RAM `Engine.knowledge_praised` |
| `POSITIVE_PHAN_KHICH_PRAISE_GAIN` | `22.0` | Mức cộng `phan_khich` khi khen rõ nghĩa (`ratio >= 0.6`, nhân giảm lặp & `ratio`) |
| `POSITIVE_PHAN_KHICH_MILESTONE_GAIN` | `18.0` | Mức cộng `phan_khich` khi `/giu`, `/dung`, dạy luật/khái niệm/câu mới |
| `POSITIVE_INSULT_DAMPING` | `0.25` | Hệ số dập 4 mức cảm xúc dương khi bị chửi |
| `MIXED_INSULT_FACTOR` | `0.6` | Hệ số chửi nhẹ cho câu vừa khen vừa chửi (nhân lên stress, hurt và sẹo) |
| `POSITIVE_REPLIES` | 4 cảm xúc × 3 mẫu câu | Câu thay chữ `chat_unknown` khi đang ở trạng thái dương (giữ `kind="chat_unknown"`) |
| `HAPPY_REPLIES` | 3 mẫu câu vui | Câu phản hồi mặc định khi nhận lời khen rõ nghĩa (`ratio >= 0.6`) |
| `LOW_RATIO_PRAISE_REPLIES` | 3 mẫu câu còn giận | Câu phản hồi khi nhận khen rõ nghĩa nhưng `ratio < 0.6` |
| `SULK_IDLE_REPLIES` | 2 mẫu câu dỗi | Câu phản hồi khi đang `doi` nhận chat trung tính chưa dạy |
| `AMBIGUOUS_PRAISE_PARTICLES` | `{"quá", "thật", "ghê", "thế", "vậy", "dữ"}` | Trợ từ sau từ khen khiến lời khen bị coi là mơ hồ/trung lập |
| `AMBIGUOUS_PRAISE_PARTICLE_KEYS` | `{"qua", "that", "ghe", "the", "vay", "du"}` | Bản không dấu của `AMBIGUOUS_PRAISE_PARTICLES` |
| `RAM_SOFT_LIMIT_MB` | `350.0` | Ngưỡng mềm RAM working set (MB) gắn cờ `[CAO]` / `[ĐỈNH CAO]` ở dòng debug |
| `RAM_HARD_LIMIT_MB` | `500.0` | Ngưỡng cứng RAM working set (MB) gắn cờ `[VƯỢT CỨNG]` khi `peak >= 500.0` |
| `DIARY_RAW_RETENTION_DAYS` | `30` | Số ngày giữ dòng sự kiện thô `diary_events` trước khi gộp vào `diary_daily_summary` |
| `DIARY_HABIT_WINDOW_DAYS` | `7` | Cửa sổ ngày gần nhất để rút ra nhận xét thói quen (`<= DIARY_RAW_RETENTION_DAYS`) |
| `DIARY_MIN_EVENTS_FOR_HABITS` | `5` | Tổng sự kiện tương tác tối thiểu trong 7 ngày để rút ra thói quen |
| `DIARY_MIN_DAYS_FOR_HABITS` | `2` | Số ngày có hoạt động tối thiểu trong 7 ngày để rút ra thói quen |
| `DIARY_MAX_HABITS` | `3` | Số nhận xét thói quen tối đa hiển thị trong `/nhatky` |
| `DIARY_HABIT_MIN_COUNT` | `3` | Số lần tối thiểu của một khung giờ/hành vi để nêu thành thói quen |
| `DIARY_MORNING_HOURS` | `(5, 11)` | Biên giờ đóng buổi `"sáng"` (`5..11`) |
| `DIARY_AFTERNOON_HOURS` | `(12, 17)` | Biên giờ đóng buổi `"chiều"` (`12..17`) |
| `DIARY_EVENING_HOURS` | `(18, 22)` | Biên giờ đóng buổi `"tối"` (`18..22`) |
| `DIARY_NIGHT_HOURS` | `(23, 4)` | Biên giờ đóng buổi `"khuya"` (`23` hoặc `0..4`) |
| `DIARY_REUNION_MIN_GAP_SEC` | `86400.0` | Thời gian vắng tối thiểu (giây) để chào gặp lại lúc mở phiên |
| `DIARY_EVENT_KINDS` | `frozenset` 13 loại | `teach_concept`, `teach_rule`, `teach_reply`, `reinforce`, `correct`, `praise_clear`, `praise_ambiguous`, `insult`, `rule_keep`, `rule_break`, `tired_enter`, `tired_refuse`, `app_open` |
| `DIARY_REUNION_*`, `DIARY_INTRO_*`, `DIARY_EMPTY_*` | 3/2/2 mẫu × 2 giọng | Các mẫu câu chào gặp lại & nhật ký giọng ấm áp/trung tính (tuyệt đối không trách móc) |
| `PERSONALITY_MIN` / `PERSONALITY_MAX` | `0.0` / `100.0` | Sàn/trần chuẩn của 3 chỉ số hình thành (`warmth`, `caution`, `curiosity_habit`) |
| `PERSONALITY_WARMTH_INIT` / `PERSONALITY_WARMTH_FLOOR` | `65.0` / `10.0` | Độ ấm áp ban đầu (`openness=0.65`) và sàn tối thiểu khi bị mắng dài ngày |
| `PERSONALITY_CAUTION_INIT` / `PERSONALITY_CAUTION_FLOOR_RATIO` | `0.0` / `0.15` | Mức dè dặt ban đầu và tỉ lệ sàn `caution_floor = caution_peak * 0.15` |
| `PERSONALITY_CURIOSITY_INIT` / `PERSONALITY_CURIOSITY_FLOOR` | `50.0` / `20.0` | Mức tò mò quen ban đầu và sàn tối thiểu |
| `PERSONALITY_OPENNESS_CAUTION_WEIGHT` | `0.8` | Trọng số trừ của `caution` trong `openness = clamp((warmth - 0.8*caution)/100, 0, 1)` |
| `PERSONALITY_MAX_DAILY_WARMTH_GAIN` / `DROP` | `4.0` / `6.0` | Trần tăng/giảm `warmth` mỗi ngày địa phương |
| `PERSONALITY_MAX_DAILY_CAUTION_GAIN` / `HEAL` | `6.0` / `3.0` | Trần tăng/hạ `caution` mỗi ngày địa phương |
| `PERSONALITY_MAX_DAILY_CURIOSITY_DELTA` | `3.0` | Trần tăng và trần giảm `curiosity_habit` mỗi ngày địa phương |
| `PERSONALITY_MAX_SYNC_DAYS` | `365` | Chặn trên số ngày duyệt mỗi lần đồng bộ |
| `PERSONALITY_INSULT_CAUTION_STEP` / `WARMTH_STEP` | `3.0` / `3.0` | Độ tăng `caution` và giảm `warmth` mỗi lượt `insult` trong ngày (bị trần ngày) |
| `PERSONALITY_PRAISE_WARMTH_STEP` / `TEACH_` / `REINFORCE_` / `CORRECT_` / `RULE_KEEP_` | `1.2` / `0.8` / `0.6` / `0.4` / `0.6` | Trọng số đóng góp vào `kind_raw` trên từng loại sự kiện tử tế |
| `PERSONALITY_CARE_CAUTION_HEAL_BASE` / `SCALE` | `1.5` / `0.5` | Công thức hồi `caution`: `min(3.0, 1.5 + 0.5 * kind_raw)` ở ngày sạch tử tế |
| `PERSONALITY_CAUTION_PASSIVE_HEAL` / `PEAK_HEAL_PER_DAY` | `0.5` / `0.5` | Hồi `caution` ở ngày vắng/không tử tế; giảm chậm `caution_peak` khi ở sàn trên ngày sạch |
| `PERSONALITY_MIXED_DAY_KIND_FACTOR` | `0.5` | Hệ số nhân lên `kind_raw` & phần tò mò tích cực ở ngày có cả `insult` |
| `PERSONALITY_CURIOSITY_TEACH_STEP` / `REINFORCE_` / `INSULT_DROP` / `TIRED_REFUSE_DROP` | `1.0` / `0.5` / `1.5` / `1.0` | Bước tăng/giảm `curiosity_habit` trong ngày |
| `PERSONALITY_WARM_THRESHOLD` / `NEUTRAL_THRESHOLD` | `0.55` / `0.30` | Ngưỡng `openness` phân 3 vùng: ấm áp (`>= 0.55`), bình thường (`0.30..0.55`), dè dặt (`< 0.30`) |
| `PERSONALITY_SENSITIVITY_DIV` | `200.0` | Mẫu số khuếch đại nhạy cảm từ `caution` trong `compute_eff_sensitivity` |
| `PERSONALITY_PRAISE_GAIN_MIN` / `MAX` | `0.75` / `1.15` | Khoảng nhân độ tăng `vui`/`phan_khich` khi khen theo `openness` |
| `PERSONALITY_ASK_WORD_MIN_CURIOSITY` / `ASK_COOLDOWN_MULT` | `30.0` / `2.0` | Ngưỡng tò mò dè dặt & hệ số nhân giãn cooldown `ask_word` |

## 2. Luật, ý chí và phản ứng (`mind/rules.py`, `mind/will.py`)

| Hằng số / Ngưỡng | Giá trị | File | Ý nghĩa |
|---|---|---|---|
| `SEVERITY_MAP` | `{"nhe": 0.5, "vua": 1.0, "nang": 1.5}` | `mind/rules.py` | Ánh xạ mức độ luật |
| `INITIAL_INTERNALIZED` | `0.2` | `mind/rules.py` | Độ thấm luật ban đầu khi dạy mới |
| `KEEP_DELTA` | `0.15` | `mind/rules.py` | Độ tăng `internalized` mỗi lần `/giu` |
| `KEEP_RUN_FOR_HEAL` | `3` | `mind/rules.py` | Số lần `/giu` liên tiếp để giảm `break_streak` đi 1 |
| `BREAK_PENALTIES` | `(0.05, 0.2, 0.35, 0.5)` | `mind/rules.py` | Phạt cơ sở theo `min(break_streak, 4) - 1`, nhân `severity` |
| Ngưỡng `decide_action` | `refuse >= 0.6`, `negotiate >= 0.2`, còn lại `obey` | `mind/will.py` | Quyết định từ `strength = internalized * kept/(kept+broken)`; tổng 0 → `ask_why` |

## 3. Ngôn ngữ, phân tích cảm xúc và điều phối (`core/`, `mind/`)

| Hằng số / Tham số | Giá trị | File | Ý nghĩa |
|---|---|---|---|
| `CORRECTION_TTL_SECONDS` | `60.0` | `core/engine.py` | Hạn hiệu lực (giây, `clock`) cho `/sai`, `/dung`, `/giu`, `/chieu` và ẩn nút UI |
| `ASK_WORD_COOLDOWN_SECONDS` | `600.0` | `core/engine.py` | Thời gian chờ (10 phút) trước khi hỏi lại 1 từ lạ chưa được dạy |
| `FUZZY_OVERLAP_THRESHOLD` | `0.6` | `mind/language.py` | Ngưỡng Jaccard tối thiểu khớp câu gần đúng (yêu cầu `>= 2` từ) |
| `BOS`, `EOS` | `"<s>"`, `"</s>"` | `mind/language.py` | Token đầu và cuối câu cho n-gram |
| `IGNORED_WORDS` | `frozenset` 147 từ chức năng/đại từ/từ đệm | `mind/language.py` | Bỏ qua khi dò từ lạ trong `find_unknown_word` |
| `_NEGATION_ALIASES`, `_NEGATION_KEYS` | `{"ko","k","hong","hông"}` → `"khong"`; `{"khong","chua","chang"}` | `mind/language.py` | Chuẩn hóa khóa input & chặn khớp gần đúng trái phủ định |
| `generate` limits | `max_tokens=15`, `max_steps=200`, context `1..3` | `mind/language.py` | Giới hạn sinh câu n-gram quay lui (hiện không gọi trong `Engine`) |
| Cửa sổ phủ định & từ loại | 3 token cùng mệnh đề (không `"đừng"`); `_ANIMAL_NOUNS_ACC`; `_ACCENTLESS_REQUIRED_SUFFIXES = {"the","qua","vay"}` | `mind/emotion.py` | Lọc phủ định, loại từ con vật, chủ ngữ không phải pet và fallback không dấu |
| `_CAUSAL_HEAD_WORDS`, `_PET_SUBJECT_PRONOUNS`, `_PERSON_CLASSIFIER_HEADS` | `{"vì","do","tại"}`; `{"mày","con","bạn","cậu","em","nhóc","bé"}`; `{"đứa","thằng","đồ","kẻ","tên","người"}` | `core/router.py` | Ngăn dạy nhầm câu nguyên nhân hoặc câu chửi `"A là B"` |
| `_TRAILING_FILLERS` | `{"đi", "thôi", "nha", "nhé", "nào", "ạ"}` | `core/text_norm.py` | Từ đệm cắt ở cuối trong `/bao`, `make_input_key`, `parse_ask_know` |

## 4. Lưu trữ và cấu hình (`storage/`, `config.json`)

| Tham số | Giá trị | File | Ý nghĩa |
|---|---|---|---|
| `db_path`, `debug`, `frame_theme`, `character_pack`, `walk_taskbar`, `allow_window_climb`, `playful_climb`, `drop_fall`, `pet_size`, `input_borderless` | `"storage/mind.db"`, `true`, `"light"`, `"pebble"`, `true`, `true`, `true`, `true`, `"medium"`, `true` | `config.json` | Đường dẫn DB, cờ debug và toàn bộ tùy chọn giao diện/hành vi (thiếu khóa dùng mặc định; giá trị sai fallback + ghi log) |
| SQLite PRAGMAs | `WAL`, `foreign_keys=ON`, `synchronous=NORMAL`, `cache_size=-4000` | `storage/db.py` | Cấu hình kết nối mỗi lần `db.connect()` |
| `ALLOWED_RELATIONS`, `max_depth`, `confidence` step | `('is_a','causes','opposite_of','part_of')`, `5`, `+0.1` (trần `1.0`) | `storage/queries.py` | Quan hệ đồ thị khái niệm, độ sâu CTE tối đa, tăng độ tin cậy |

## 5. Tham số UI (`ui/ui_config.py`)

| Hằng số / Tham số | Giá trị | Ý nghĩa |
|---|---|---|
| `PET_WINDOW_TITLE` | `"Pebble"` | Tiêu đề cửa sổ mặc định (đổi từ `"my_pet"` ở `slice-5a.3`) |
| `TRANSPARENT_KEY` | `"#ff00fe"` | Màu nền trong suốt `-transparentcolor` (không dùng trong bảng màu vẽ) |
| `COLOR_BODY_MAIN` / `DARK` / `LIGHT` / `OUTLINE` | `"#8a8a8a"` / `"#6b6b6b"` / `"#b5b5b5"` / `"#111111"` | Bảng màu thân xám, bóng, họa tiết 4 thùy & 4 chân xám sáng, viền đậm |
| `COLOR_EYE_WHITE` / `PUPIL` / `TEAR` / `AURA_WARM` / `SPARKLE` | `"#ffffff"` / `"#111111"` / `"#5fa8d3"` / `"#f7d774"` / `"#ffe066"` | Màu mắt, nước mắt, hào quang `yen_tam` và tia sáng `excited` |
| `COLOR_BUBBLE_*`, `COLOR_RESTORE_*` | `"#fffdf7"` / `"#333333"` / `"#111111"`, `"#6b6b6b"` / `"#111111"` / `"#ffffff"` | Màu nền/viền/chữ bong bóng và nút tròn nổi gọi lại pet |
| `PET_BASE_SIZE` / `PET_SCALE` / `MIN` / `MAX` | `200` / `1.0` / `0.5` / `2.0` | Kích thước gốc hình Pebble ở 100% DPI và hệ số phóng đại người dùng |
| `PET_PADDING_RATIO` / `PET_OUTLINE_BASE_WIDTH` | `0.08` / `4` | Lề dự phòng xung quanh hình Pebble và độ dày viền gốc (tỉ lệ theo scale) |
| `PET_CANVAS_WIDTH` / `HEIGHT` / `OUTLINE_WIDTH` / `DRAG_THRESHOLD` | `200` / `200` / `4` / `4` | Kích thước canvas chuẩn (= `PET_BASE_SIZE * PET_SCALE`), độ dày viền và ngưỡng kéo chuột |
| `IDLE_FRAME_MS` / `ACTIVE_FRAME_MS` | `350` / `60` | Chu kỳ tick `root.after()` khi đứng yên (~3 FPS) và khi đi dạo/hoạt động (~16 FPS) |
| `WALK_STEP_PX`, `WALK_PAUSE_*`, `WALK_MOVE_*`, `BLINK_EVERY_TICKS` | `3`, `10..26`, `18..45`, `12` | Bước di chuyển, thời gian nghỉ/đi và chu kỳ chớp mắt |
| `WALK_FRAMES_PER_PHASE` | `2` | Số khung `ACTIVE_FRAME_MS` cho mỗi pha bước chân (4 pha × 2 = chu kỳ 8 khung = `480 ms`) |
| `WALK_LEG_LIFT_V` / `WALK_LEG_PLANT_V` | `0.024` / `0.004` | Độ nhấc lên / ấn xuống của chân theo đơn vị chuẩn hóa (~`4.0 px` / `0.7 px` ở `200 px`) |
| `WALK_LEG_STRIDE_U` / `PLANT_U` / `TRANSITION_U` | `0.014` / `0.012` / `0.006` | Biên độ đưa chân tới / trụ lùi / chuyển tiếp theo trục ngang (~`2.4` / `2.0` / `1.0 px`) |
| `WALK_BODY_BOB_PX` / `WALK_TAIL_SWAY_V` | `1.5` / `0.018` | Biên độ nhún thân ngược pha (`±1.5 px`) và lắc đuôi khi đi dạo (~`±3.0 px`) |
| `BUBBLE_TTL_MS`, `BUBBLE_MAX_WIDTH`, `BUBBLE_GAP_PX` | `8000`, `260`, `8` | Thời gian ẩn bong bóng info cũ (giữ tương thích), chiều rộng xuống dòng và khoảng hở |
| `BUBBLE_OUTLINE_COLOR` / `BORDER_WIDTH` | `"#111111"` / `3` | Viền đen dày phẳng kiểu truyện tranh cho bong bóng `4e.1` |
| `BUBBLE_CORNER_RADIUS` / `CORNER_STEPS` | `14` / `4` | Bán kính và số đoạn thẳng bo góc đa giác bong bóng |
| `BUBBLE_TAIL_WIDTH` / `TAIL_HEIGHT` | `16` / `12` | Độ rộng gốc và chiều cao đuôi nhọn liền khối chỉ về Pebble |
| `BUBBLE_PAD_X` / `PAD_Y` / `MIN_WIDTH` | `14` / `12` / `128` | Lề trong bong bóng (`PAD_Y=12` tránh cắt dấu mũ/dấu hỏi trên chữ in hoa tiếng Việt) và bề rộng tối thiểu |
| `BUBBLE_FONT_FAMILY` / `FONT_BASE_PX` / `PILL_FONT_BASE_PX` | `"Segoe UI"` / `12` / `11` | Font và cỡ chữ theo pixel gốc (dùng cỡ âm nhân `_dpi_scale` để tránh nhân đôi DPI) |
| `BUBBLE_BASE_MS` / `MS_PER_CHAR` / `MIN_MS` / `MAX_MS` | `3500` / `55` / `4000` / `12000` | Công thức thời lượng bong bóng thường: `clamp(3500 + 55*len, 4000, 12000)` ms |
| `BUBBLE_ACTION_HOLD_MS` | `30000` | Thời gian giữ bong bóng có nút ngữ cảnh (30 s trước khi mờ; lệnh gõ `/dung`, `/sai`, `/giu`, `/chieu` vẫn theo `CORRECTION_TTL_SECONDS = 60.0`) |
| `BUBBLE_FADE_DURATION_MS` / `FADE_STEP_MS` | `1000` / `60` | Thời lượng mờ dần cuối (`1 s`) qua `-alpha` và bước hẹn giờ (`60 ms`) |
| `BUBBLE_LEAVE_DEBOUNCE_MS` | `30` | Trễ kiểm tra con trỏ thật khi `<Leave>` để tránh nhấp nháy lúc di sang nút `×` / nút viên |
| `BUBBLE_MAX_LINES` / `MAX_CHARS` / `APPROX_CHARS_PER_LINE` | `4` / `160` / `34` | Giới hạn cắt chữ `"…"` (`approx` chỉ dùng fallback khi test không có `tkinter.font.Font`) |
| `BUBBLE_CLOSE_BTN_SIZE` / `CLOSE_BG` / `CLOSE_HOVER_BG` / `CLOSE_FG` | `18` / `"#efe7d2"` / `"#e2c4b8"` / `"#111111"` | Kích thước và màu nút `×` góc trên phải (hiện khi hover, luôn nằm trên nền kem) |
| `BUBBLE_PILL_BG` / `HOVER_BG` / `FG` / `BORDER` / `GAP` | `"#f3ebd7"` / `"#e6d8b5"` / `"#111111"` / `"#111111"` / `6` | Màu và khoảng cách giữa các nút ngữ cảnh dạng viên nhỏ |
| `INPUT_BORDERLESS_DEFAULT` | `True` | Mặc định bỏ thanh tiêu đề Windows cho `input_win` (`config.json` `"input_borderless": false` để quay về `-toolwindow`) |
| `INPUT_FOCUS_OUT_DELAY_MS` | `60` | Trễ kiểm tra focus khi `<FocusOut>` để không thu nhầm khi bấm nút nội bộ / bong bóng |
| `INPUT_FRAME_BASE_INSET_PX` | `28` | Lề khung PNG `8 + 20 px` ở `100% DPI` (nhân theo mức DPI đã chọn: `28/35/42/49/56`) |
| `INPUT_FRAME_DPI_BUCKETS` | `(100, 125, 150, 175, 200)` | 5 bộ ảnh PNG dựng sẵn; tỉ lệ lẻ làm tròn **lên**, trên `200%` kẹp tại `200` |
| `INPUT_FONT_BASE_PX` / `INPUT_SMALL_FONT_BASE_PX` | `12` / `11` | Cỡ chữ ô nhập / lịch sử theo pixel gốc (nhân `eff_scale`, trần `2.0`) |
| `CHAT_HISTORY_MAX_ITEMS` | `50` | Số dòng lịch sử chat tối đa giữ **chỉ trên RAM** (không ghi DB/đĩa) |
| `FRAME_THEME_DEFAULT` / `FRAME_THEMES` | `"light"` / `("light", "night")` | Theme khung tường đá mặc định và danh sách theme hợp lệ (`assets/frames/wall/<theme>/`) |
| `FRAME_ACCENT_DEFAULT` / `INPUT_BUTTON_SHADOW_BASE_PX` | `"#f2b03c"` / `2` | Màu nhấn hổ phách mặc định (`Gửi`, `Lưu`, bong bóng người dùng) và độ cao phần bóng dưới của nút PNG ở `100% DPI` |
| `CHAT_BUBBLE_MAX_WIDTH_RATIO` / `CHAT_BUBBLE_GAP_Y_PX` | `0.78` / `4` | Bề rộng tối đa mỗi bong bóng chat lịch sử và khoảng cách dọc giữa 2 tin (nhân DPI) |
| `INPUT_PLACEHOLDER_TEXT` | `"Nhắn cho Pebble..."` | Chữ mờ gợi ý trong ô nhập `entry` (không đi vào `entry.get()`) |
| `SCROLLBAR_ZONE_WIDTH_PX` / `THUMB_IDLE_PX` / `THUMB_HOVER_PX` / `MIN_THUMB_PX` | `12` / `4` / `7` / `24` | Thanh cuộn mảnh trên Canvas (nhân theo DPI): vùng rê chuột, bề rộng thumb nghỉ/rê, chiều cao tối thiểu |
| `SCROLLBAR_ARROW_HEIGHT_PX` / `ARROW_INITIAL_DELAY_MS` / `ARROW_REPEAT_MS` | `12` / `280` / `60` | Chiều cao mũi tên ▲/▼ khi rê chuột (nhân DPI) và nhịp giữ cuộn liên tục |
| `INPUT_POPUP_WIDTH` / `HEIGHT` | `340` / `76` | Kích thước mặc định khung nhập liệu nổi |
| `RESTORE_DOT_SIZE` / `MARGIN` / `WORK_AREA_MARGIN` | `38` / `16` / `4` | Kích thước và lề nút tròn nổi khi ẩn pet; lề vùng làm việc |
| `DEBUG_TIME_STEP_SHORT/MEDIUM/LONG_SEC` | `600.0` / `21600.0` / `86400.0` | Các bước tua thời gian `+10 phút`, `+6 giờ`, `+1 ngày` trong `DebugPanel` |
| `CHARACTER_DIR_NAME` / `DEFAULT_ID` | `"characters"` / `"pebble"` | Thư mục lưu gói nhân vật tùy biến (trong `.gitignore`) và mã nhân vật mặc định |
| `CHARACTER_MAX_FILE_MB` / `MAX_SRC_DIM` / `MAX_PIXELS` | `5.0` / `2048` / `4_194_304` | Giới hạn dung lượng, độ phân giải gốc và trần pixel chống bom giải nén khi upload |
| `CHARACTER_MAX_IMPORT_DIM` / `ALPHA_THRESHOLD` | `400` / `128` | Cạnh dài tối đa sau khi chuẩn hóa (đủ 200% DPI) và ngưỡng ép alpha cứng cho `-transparentcolor` |
| `CHARACTER_CACHE_SIZE` / `ANGLE_STEP_DEG` / `SQUISH_STEP` | `32` / `1.0` / `0.02` | Trần LRU cache `ImageTk.PhotoImage` và bước lượng tử góc xoay/co giãn |
| `CHARACTER_WALK_HOP_PX` / `LAND_SQUISH` / `AIR_SQUISH` | `6.0` / `0.94` / `1.04` | Nhảy bước lên, co khi chạm đất và giãn nhẹ khi bật nhảy cho sprite phẳng |
| `CHARACTER_SHADOW_COLOR` | `"#444444"` | Màu elip bóng dưới `anchor_feet` khi sprite đi dạo |
| `CHARACTER_DEFAULT_ANCHOR_FEET` / `ANCHOR_MOUTH` | `(0.50, 0.96)` / `(0.50, 0.45)` | Điểm neo chân/miệng mặc định khi upload nhanh 1 ảnh (có thể bấm lên ảnh để chỉnh lại) |
| `CLIMB_STEP_UP_PX` / `CLIMB_STEP_DOWN_PX` | `2` / `3` | Bước leo lên / đi xuống mỗi khung `ACTIVE_FRAME_MS` (px) |
| `CLIMB_FALL_ACCEL_PX` / `CLIMB_FALL_MAX_SPEED_PX` | `2.0` / `12.0` | Gia tốc rơi và vận tốc rơi tối đa khi rời tường (px/khung) |
| `CLIMB_COOLDOWN_BASE_SEC` / `JITTER` | `60.0` / `0.2` | Mốc nền cooldown leo tường (`48.0..72.0 s`, thay `180/300 s` cũ ở `4c.1`) |
| `CLIMB_COOLDOWN_EMOTION_FACTORS` | `phan_khich 0.5, vui/hanh_dien 0.7, to_mo 0.8, binh_thuong 1.0` | Hệ số chia tốc độ đếm cooldown theo `state.primary` (nhỏ hơn = nhanh hơn) |
| `CLIMB_DURATION_MIN_SEC` / `MAX_SEC` | `8.0` / `15.0` | Thời lượng mỗi đợt leo tường (giây) |
| `CLIMB_ANGLE_STEP_DEG` | `2.0` | Bước lượng tử góc xoay cache `prebuild_rotation_cache()` (`23` góc: `-20..+20` + `±90°`) |
| `CLIMB_FALL_BASE_RATE_PER_SEC` / `TIME_SLOPE` | `0.015` / `0.08` | Tỉ lệ trượt nền mỗi giây và hệ số tăng theo thời gian bám tường |
| `CLIMB_FALL_MIN_ELAPSED_SEC` / `MIN_HEIGHT_PX` | `2.5` / `80` | Cận an toàn: không xét trượt khi mới leo `< 2.5 s` hoặc cách sàn `< 80 px` |
| `CLIMB_FALL_EMOTION_FACTORS` | `phan_khich 3.3, vui/to_mo/hanh_dien 1.0, binh_thuong 0.25` | Hệ số rủi ro trượt (xác suất 10 s leo: `38.28%`, `13.61%`, `3.59%`, bị chặn `0.00%`) |
| `CLIMB_LAND_DURATION_SEC` | `0.30` | Thời lượng cú hạ cánh squash + bụi (giây, `5` khung `60 ms`) |
| `CLIMB_RECOVER_DURATION_SEC` / `CLIMB_RECOVER_SIT_DURATION_SEC` | `1.4` / `2.0` | Thời lượng phản ứng sau té (`laugh_bounce`/`look_up`/`brush_off` vs `sit_quiet`) |
| `CLIMB_SLIP_TILT_DEG` | `18.0` | Biên độ chao đảo thân khi rơi vì trượt (`±18°`, bước `2°`) |
| `COLOR_DUST_FILL` / `OUTLINE` / `COLOR_MOTION_LINE` | `"#b5b5b5"` / `"#6b6b6b"` / `"#444444"` | Màu cụm bụi hạ cánh và vạch chuyển động khi trượt |
| `CLIMB_DEBUG_SLIP_AFTER_SEC` / `CLIMB_DEBUG_SLIP_HEIGHT_PAD_PX` | `0.85` / `120` | Thời gian leo trước khi tự trượt của nút `"Thử té"` (giây) và phần đệm độ cao trên `CLIMB_FALL_MIN_HEIGHT_PX` (px) |
| `FLOOR_POLL_INTERVAL_SEC` / `FLOOR_CONFIRM_POLLS` | `0.5` / `2` | Chu kỳ poll sàn (giây) và số lần poll liên tiếp ổn định trước khi đổi sàn (chống nhấp nháy Alt+Tab) |
| `FLOOR_SNAP_TOLERANCE_PX` / `FLOOR_DROP_MIN_PX` | `8` / `20` | Dung sai nhận diện pet đang đứng trên sàn cũ (px) và độ hạ sàn tối thiểu để kích hoạt rơi (px) |
| `FLOOR_FULLSCREEN_TOLERANCE_PX` / `FLOOR_DEBUG_OFFSET_PX` | `2` / `48` | Dung sai nhận diện cửa sổ foreground phủ kín `rcMonitor` (px) và độ hạ sàn giả lập khi taskbar đã tự ẩn |
| `DROP_FALL_MIN_HEIGHT_PX` / `DROP_DEBUG_HEIGHT_PX` | `40` / `220` | Độ cao tối thiểu khi thả để tính là té (px; `< 40 px` đặt êm) và độ cao nút `"Thử thả rơi"` |
| `DROP_FALL_ACCEL_PX` / `DROP_FALL_MAX_SPEED_PX` | `4.5` / `48.0` | Gia tốc và vận tốc tối đa cho thả rơi (px/khung `60 ms`, tách riêng khỏi `CLIMB_FALL_*`; `200 px` = `9` khung / `0.54 s`, `520 px` = `16` khung / `0.96 s`) |
| `DROP_GENTLE_SPEED_PX` | `10` | Tốc độ hạ êm xuống sàn khi tắt `drop_fall` (px/khung, không ngã, Q1) |
| `DROP_LAND_DURATION_SEC` | `0.12` | Thời lượng pha `land` riêng cho `drop`/`floor_drop` (giây, `2` khung `60 ms`); Pebble vừa nén + bụi vừa nghiêng ease-in về hướng `facing` (`slip`/`blocked` giữ `CLIMB_LAND_DURATION_SEC = 0.30`) |
| `DROP_DOWN_RATIO` / `DROP_GETUP_RATIO` | `0.28` / `0.27` | Tỉ lệ tiểu pha `down` (`28%`), `get_up` (`27%`), phần còn lại `react` (`45%`) |
| `DROP_RECOVER_DURATIONS` | Tích cực/trung tính `2.0`, `doi` `2.6`, `buon`/`tui` `2.8`, `so_set` `3.0`, `met` `3.2` | Tổng thời lượng `recover` (giây) cho `slip`/`drop`/`floor_drop` (giữ nguyên `CLIMB_RECOVER_*` cũ cho nhánh `blocked`) |
| `WALK_TASKBAR_DEFAULT` | `True` | Mặc định bật tự đi dạo trên thanh taskbar (`config.json`: `"walk_taskbar"`) |
| `SETTINGS_WINDOW_TITLE` | `"Cài đặt"` | Tiêu đề cửa sổ Cài đặt (`slice-4f.1`) |
| `SETTINGS_SWITCH_WIDTH_PX` / `HEIGHT_PX` | `44` / `22` | Kích thước công tắc gạt phẳng `ON`/`OFF` ở `100% DPI` |
| `SETTINGS_ROW_HEIGHT_PX` / `ROW_SUB_HEIGHT_PX` | `34` / `42` | Chiều cao mỗi dòng Cài đặt (không/có dòng mô tả phụ) ở `100% DPI` |
| `SETTINGS_MIN_WINDOW_HEIGHT_PX` | `240` | Chiều cao tối thiểu cửa sổ Cài đặt khi thu ngắn theo `work_area` ở `100% DPI` |
| `PET_SIZE_SCALES` | `{"tiny": 0.5, "small": 0.6, "medium": 0.75, "large": 1.0}` | Hệ số kích thước pet theo 4 mức (`slice-4f.6`, áp dụng live) |
| `PET_SIZE_ORDER` | `("tiny", "small", "medium", "large")` | Thứ tự nút hiển thị trong Cài đặt (`Tí hon \| Nhỏ \| Vừa \| Lớn`) |
| `PET_SIZE_LABELS` | `Tí hon`, `Nhỏ`, `Vừa`, `Lớn` | Nhãn tiếng Việt không kèm số cho 4 mức kích thước |
| `PET_SIZE_DEFAULT` | `"medium"` | Mặc định `Vừa (0.75)` khi khởi tạo hoặc giá trị `config.json` không hợp lệ |
| `MENU_MIN_WIDTH_PX` | `168` | Bề rộng tối thiểu của menu chuột phải tự vẽ (`slice-4f.7`, `100% DPI`) |
| `MENU_ROW_HEIGHT_PX` / `SEPARATOR_HEIGHT_PX` | `28` / `11` | Chiều cao mỗi dòng mục lệnh / vạch phân cách trong menu (`100% DPI`) |
| `MENU_PAD_X_PX` / `MENU_PAD_Y_PX` | `8` / `7` | Lề ngang / dọc bên trong khung bo góc menu (`100% DPI`) |
| `MENU_CORNER_RADIUS_PX` | `10` | Bán kính bo góc khung menu chuột phải kiểu A (`100% DPI`) |
| `MENU_FONT_BASE_PX` / `VERSION_FONT_BASE_PX` | `13` / `11` | Cỡ chữ (px âm) của mục lệnh và dòng phiên bản ở `100% DPI` |
| `MENU_FOCUS_OUT_DELAY_MS` / `FOCUS_POLL_MS` | `20` / `120` | Độ trễ kiểm `FocusOut` và chu kỳ theo dõi mất focus để đóng menu khi bấm ra ngoài app |

## 6. Đóng gói & vòng đời ứng dụng (`core/app_paths.py`, `slice-5a.1`)

| Hằng số | Giá trị | Ý nghĩa |
|---|---|---|
| `APP_NAME` | `"Pebble"` | Tên ứng dụng hiển thị và tên thư mục dữ liệu `%APPDATA%\Pebble\` |
| `APP_VERSION` | `"1.0.0-beta.1"` | Số phiên bản hiển thị trong menu chuột phải và tên file nén `Pebble-1.0.0-beta.1-win.zip` |
| `DEV_OVERRIDE_ENV` | `"PET_DEV"` | Biến môi trường mở lại `debug` khi chạy bản frozen (`PET_DEV=1`, mặc định tắt) |
| `LOG_FILENAME` | `"pebble.log"` | Tên file log lỗi xoay vòng trong `%APPDATA%\Pebble\logs\` (hoặc `storage/logs/` khi dev) |
| `LOG_MAX_BYTES` | `1_048_576` (`1 MiB`) | Kích thước tối đa mỗi file log trước khi xoay vòng |
| `LOG_BACKUP_COUNT` | `3` | Số file log xoay vòng lưu lại tối đa |
