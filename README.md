# ⚡ LifeAnalytics — Native macOS Menu Bar App (`LifeAnalytics.app`) & RescueTime AI Platform

> **Understand Your Life Through Data — Native Swift/SwiftUI macOS Menu Bar Agent (22-Browser Extension-Free Tracking) · 2s Real-Time Sync (Zero 5-Minute Lag!) · 2-Level FocusTime Shield · OpenAI `gpt-4o-mini` Smart Context**

[![CI Status](https://img.shields.io/badge/CI-6%2F6%20Pytest%20Suites%20Passing-10B981)](./.github/workflows/ci.yml)
[![macOS Native](https://img.shields.io/badge/macOS%20App-Swift%20%2B%20SwiftUI%20Menu%20Bar-0EA5E9)](./macos_app/Sources/main.swift)
[![REA Analysis](https://img.shields.io/badge/Architecture-Clean--Room%20REA%20Verified-F59E0B)](./docs/REA_RESCUETIME_ANALYSIS.md)
[![AI Engine](https://img.shields.io/badge/OpenAI-gpt--4o--mini%20Smart%20Context-8B5CF6)](./ml_engine/openai_service.py)

📖 **Tài liệu Đặc tả Kiến trúc Tổng thể (16 Chương):** 👉 **[`LIFE_ANALYTICS_MASTER_DOCUMENT.md`](./LIFE_ANALYTICS_MASTER_DOCUMENT.md)**
🔬 **Báo cáo Phân tích Kiến trúc `RescueTime.app` (REA) & Clean-Room Reconstruction:** 👉 **[`docs/REA_RESCUETIME_ANALYSIS.md`](./docs/REA_RESCUETIME_ANALYSIS.md)**

---

## 1. So Sánh Kiến Trúc `RescueTime.app` vs. `LifeAnalytics.app` (Clean-Room v4.0)

| Tiêu chí Kỹ thuật | `RescueTime.app` (`v3.4.2.6`) | ⚡ `LifeAnalytics.app` (Clean-Room v4.0) |
| :--- | :--- | :--- |
| **Giao diện Menu Bar macOS** | `LSUIElement=1` + `NSPopover` nhúng `WKWebView` | **Native Swift + SwiftUI `NSPopover` (`macos_app/`)** — siêu nhẹ, hiển thị trực tiếp `🔴 MM:SS` trên Menu Bar! |
| **Độ trễ cập nhật số liệu** | Khoá cứng React Query `staleTime: 300*1e3` (**trễ 5 phút**, hiện `0m`) | **Cập nhật thời gian thực mỗi 2.0 giây** (`POST /api/v1/live/heartbeat` Continuous Merger + `@st.fragment(run_every=2)`). |
| **Theo dõi URL Trình duyệt** | 22 trình duyệt WebKit & Chromium qua AppleEvents + WS cho Firefox | **Tái kiến thiết Clean-Room đủ 22 Bundle IDs** (`AEDeterminePermissionToAutomateTarget` + `AXTitle` smart fallback + **Nút 1-Click Cấp Quyền Tự Động** ngay trên Menu Bar & Web UI!). |
| **Khiên Chặn FocusTime** | 2 cấp độ (`personal=1`, `personal_comm=2`) — tính năng trả phí | **Miễn phí 100% cả 2 cấp độ**: Level 1 chặn MXH (`-2`), Level 2 chặn cả Chat/Tin nhắn (`-1 & -2`) bằng AppleScript & `NSWindow` Shield (không cần Extension)! |
| **Chỉ số Daily Review & AI** | `Distraction shifts/hr`, `Comm shifts/hr`, `Goal Pace` | Đầy đủ bộ chỉ số Daily Review **+** **Cố vấn OpenAI `gpt-4o-mini`** hiểu ngữ cảnh học thuật vs giải trí (lọc sạch PII). |

---

## 2. Kiến Trúc Hệ Thống 5 Tầng (Native macOS + Live API + OpenAI + Neon DB + Web UI)

```mermaid
flowchart LR
    subgraph NativeAndWeb["1. Bộ Thu Thập Thời Gian Thực (2.0s)"]
        APP["Native macOS LifeAnalytics.app (SwiftUI + 22 Browsers + CoreAudio)"]
        CLI["Cross-Platform CLI Agent (desktop_agent/)"]
    end

    subgraph LiveBackend["2. FastAPI Continuous Heartbeat Merger"]
        PRIV["PII & Vault Blacklist (privacy.py)"]
        HB["POST /api/v1/live/heartbeat (Zero 300s Lag)"]
        FT["2-Level FocusTime (/api/v1/focustime/*)"]
    end

    subgraph Intelligence["3. RescueTime 5-Level & OpenAI Coach"]
        PULSE["Productivity Pulse 0-100 & Shifts/hr"]
        OAI["OpenAI gpt-4o-mini Smart Context"]
    end

    subgraph Storage["4. PostgreSQL 16 (12 Bảng)"]
        DB["Local / Supabase / Neon SQL (schema.sql)"]
    end

    subgraph UI["5. Menu Bar Popover & Live Web UI"]
        POP["SwiftUI Menu Bar Popover (360x500)"]
        WEB["Streamlit Live 2s Dashboard (port 8501)"]
    end

    APP --> PRIV
    CLI --> PRIV
    PRIV --> HB --> PULSE --> OAI --> DB
    HB <--> FT
    DB --> POP
    DB --> WEB
```

---

## 3. Khởi Chạy Trọn Bộ Trên macOS Trong 60 Giây

```bash
pip install -r requirements.txt

# 1. Biên dịch gói ứng dụng gốc macOS Menu Bar `LifeAnalytics.app`
bash macos_app/build_app.sh

# 2. Khởi chạy FastAPI Live Heartbeat Server (Terminal 1)
PYTHONPATH=. uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

# 3. Mở ứng dụng gốc macOS trên thanh Menu Bar (góc trên bên phải màn hình!)
open macos_app/dist/LifeAnalytics.app

# 4. Mở Bảng điều khiển Phân tích Sâu trên Web (Terminal 2 -> http://127.0.0.1:8501)
streamlit run dashboard/streamlit_app.py
```

### Chạy Toàn Bộ 6 Bộ Kiểm Thử Tự Động (`pytest`)
```bash
PYTHONPATH=. pytest -v data_pipeline/tests ml_engine/tests backend/tests web_workspace/tests desktop_agent/tests macos_app/tests
```

---

## 4. Phân Chia 5 Giai Đoạn Nghiên Cứu & Cải Tiến Cho 5 Thành Viên

Dự án được chia thành **5 giai đoạn nghiên cứu và cải tiến chuyên sâu** nối tiếp theo luồng dữ liệu của hệ thống, mỗi thành viên phụ trách chính 1 giai đoạn gắn với module mình sở hữu:

```mermaid
flowchart LR
    S1["GĐ 1: Thu thập & Làm sạch (Hưng)"] --> S2["GĐ 2: Streaming, DB & PII (Khánh)"] --> S3["GĐ 3: Phân loại AI & Scoring (Ming)"] --> S4["GĐ 4: Focus Room & Can thiệp (Quốc Việt)"] --> S5["GĐ 5: Trực quan hoá & Thực nghiệm (Hiếu)"]
```

| Giai đoạn | Thành viên | Trọng tâm Nghiên cứu & Cải tiến | Module sở hữu |
| :---: | :--- | :--- | :--- |
| **GĐ 1** | **Hưng**  | Thu thập tín hiệu thời gian thực, Adaptive Passive Reading & Sweep-Line Attribution | [`macos_app/`](./macos_app/), [`desktop_agent/`](./desktop_agent/), [`data_pipeline/`](./data_pipeline/) |
| **GĐ 2** | **Khánh** | Task-Level Session Hysteresis, Time-Series Aggregation & PII/Secret Redaction | [`backend/`](./backend/) |
| **GĐ 3** | **Ming** | Bộ phân loại lai 3 tầng, Cá nhân hoá Focus Score & AI Coach theo chuỗi thời gian | [`ml_engine/`](./ml_engine/) |
| **GĐ 4** | **Quốc Việt** | Đo lường chú ý đa tín hiệu trên Web & Can thiệp chống xao nhãng thích ứng (JITAI) | [`web_workspace/`](./web_workspace/) |
| **GĐ 5** | **Hiếu** | Trực quan hoá hành vi, Mô hình nhịp độ cá nhân (Goal Pace) & Đánh giá thực nghiệm | [`dashboard/`](./dashboard/) |

---

### Giai đoạn 1: Nghiên cứu Thu thập Tín hiệu & Pipeline Làm sạch / Hợp nhất Dữ liệu — **Hưng**
- **Phạm vi nghiên cứu:** [`macos_app/Sources/main.swift`](./macos_app/Sources/main.swift), [`desktop_agent/rescuetime_agent.py`](./desktop_agent/rescuetime_agent.py), [`data_pipeline/cleaning/afk_cleaner.py`](./data_pipeline/cleaning/afk_cleaner.py), [`data_pipeline/fusion/interval_merger.py`](./data_pipeline/fusion/interval_merger.py)
- **Giới hạn kỹ thuật hiện tại:**
  - Bộ thu thập macOS (`MacOSCollectorEngine`) mới đọc URL trực tiếp của 22 trình duyệt WebKit/Chromium qua AppleEvents; chưa đọc được URL cho Firefox (`org.mozilla.firefox`, chỉ fallback `AXTitle`) và chưa xử lý chia đôi màn hình (split-screen) hoặc Picture-in-Picture.
  - `afk_cleaner.py` bảo toàn *Passive Reading* bằng từ khoá tĩnh (`PASSIVE_WEB_KEYWORDS`) và ngưỡng cứng `max_passive_sec = 1500.0` (25 phút), dễ sai số khi đọc tài liệu dài hoặc mở tab PDF rồi rời máy không bật âm thanh.
  - `interval_merger.py` dùng Sweep-Line $O(N \log N)$ gộp khoảng trùng nhưng mới gắn cờ `is_multitasking_overlap`, chưa có quy tắc phân giải ưu tiên nguồn giữ nhãn chính.
- **Hướng nghiên cứu & cải thiện:**
  1. **Event-Driven Collector:** Chuyển từ polling cố định `2.0s` sang kết hợp sự kiện hệ điều hành (`NSWorkspace.didActivateApplicationNotification`, `AXObserver`) + adaptive polling để giảm CPU/pin khi đứng yên tại một cửa sổ.
  2. **Adaptive Passive-Reading Detection:** Thay ngưỡng cứng 25 phút bằng tín hiệu đa chiều (scroll nhẹ, độ biến thiên `AXTitle`/trang PDF, trạng thái audio CoreAudio).
  3. **Source-Priority Attribution:** Xây dựng ma trận ưu tiên theo độ tin cậy nguồn (`macos_native_app` > `web_focus_room` > `github_web` > `calendar_ics`) khi nhiều nguồn trùng khoảng thời gian.

### Giai đoạn 2: Nghiên cứu Mô hình Streaming Heartbeat, Lưu trữ Dữ liệu & Bảo mật PII — **Khánh**
- **Phạm vi nghiên cứu:** [`backend/app/main.py`](./backend/app/main.py), [`backend/app/persistence.py`](./backend/app/persistence.py), [`backend/app/privacy.py`](./backend/app/privacy.py), [`backend/sql/schema.sql`](./backend/sql/schema.sql)
- **Giới hạn kỹ thuật hiện tại:**
  - `ingest_live_heartbeat` nối phiên bằng khớp chuỗi tuyệt đối `sig = (clean_app.lower(), clean_domain, clean_title.lower())` với `gap_sec < 15.0`. Khi đổi file trong IDE hoặc chuyển tab tài liệu cùng tác vụ, `window_title` thay đổi làm một phiên Deep Work bị tách nhỏ và cộng dồn `context_switches`.
  - `schema.sql` định nghĩa 12 bảng quan hệ chuẩn hoá nhưng `persistence.py` đang lưu event/state dạng JSONB (`la_events`, `la_user_state`) và nạp vào RAM (`_MAX_CACHED_USERS = 200`), hạn chế truy vấn phân tích dài hạn (30–90 ngày).
  - `_build_live_status_payload` cộng toàn bộ `duration_sec` vào giờ bắt đầu (`start_time.hour`), gây lệch phân bố giờ cho các phiên kéo dài qua mốc giờ.
  - `privacy.py` mới lọc PII bằng tập regex/từ khoá cố định (`EMAIL_PATTERN`, `OPENAI_KEY_PATTERN`, `SENSITIVE_QUERY_PARAMS`).
- **Hướng nghiên cứu & cải thiện:**
  1. **Task-Level Session Hysteresis:** Thiết kế cơ chế gộp phiên theo cụm ngữ cảnh (cùng app/repo/domain hoặc cặp IDE ↔ Docs/Localhost trong ngưỡng trễ nhỏ) thay vì cắt phiên mỗi khi đổi tiêu đề cửa sổ.
  2. **Time-Series Aggregation & Hour-Boundary Splitting:** Đồng bộ dữ liệu sang bảng phân tích (`daily_metrics`, `weekly_metrics`, `activity_events`) và tách phiên vắt ngang mốc giờ đúng biên thời gian.
  3. **Mở rộng PII / Secret Redaction:** Kết hợp kiểm tra entropy + mẫu token (JWT, Bearer, SĐT Việt Nam, tên repo nội bộ) trước khi dữ liệu đi tới tầng AI.

### Giai đoạn 3: Nghiên cứu Phân loại Ngữ cảnh Thông minh, Toán học Focus Score & AI Coach — **Ming**
- **Phạm vi nghiên cứu:** [`ml_engine/openai_service.py`](./ml_engine/openai_service.py), [`ml_engine/scoring/focus_score.py`](./ml_engine/scoring/focus_score.py), [`ml_engine/analytics/web_stats.py`](./ml_engine/analytics/web_stats.py), [`ml_engine/insights/insight_generator.py`](./ml_engine/insights/insight_generator.py)
- **Giới hạn kỹ thuật hiện tại:**
  - `classify_rescuetime_activity` dùng thứ tự `if` và khớp chuỗi con (`substring match`), dễ gây dương tính giả (vd. video giải trí chứa từ khoá học thuật trên YouTube vẫn bị xếp `+2 Education`, hoặc bài kỹ thuật chứa từ nhạy cảm trong `_MINUS_2_MARKERS` bị xếp `-2`).
  - `OpenAIStudyCoach` chuyển thẳng từ rule-based (`confidence < 0.80`) sang gọi `gpt-4o-mini`, chưa tận dụng dữ liệu `classification_feedback` để tự học cục bộ.
  - `calculate_focus_score` dùng trọng số cố định `(0.35, 0.30, 0.20, 0.15)` và hàm phạt cố định cho `tab_switches`, chưa phân biệt chuyển tab phục vụ công việc với chuyển tab xao nhãng.
  - `compute_peak_focus_window` chỉ lấy `argmax` theo tổng số phút, chưa xét đến độ liền mạch tập trung trong khung giờ đó.
- **Hướng nghiên cứu & cải thiện:**
  1. **Bộ phân loại lai 3 tầng (Rule + Local ML + LLM):** Dùng word-boundary regex cho từ khoá nhạy cảm, bổ sung tầng phân loại cục bộ nhẹ (TF-IDF / embedding huấn luyện từ `classification_feedback`) trước khi fallback sang `gpt-4o-mini`.
  2. **Cá nhân hoá Focus Score & Phân rã Context-Switch:** Tách `productive_switches` khỏi `distraction_shifts` trong hàm phạt, hiệu chỉnh trọng số và `target_session_min` theo đường cơ sở 14–30 ngày của từng người dùng.
  3. **Peak Window & Insight theo Chuỗi thời gian:** Tính khung giờ vàng theo tích `(thời lượng × độ liền mạch)` và áp dụng phân tích chuỗi thời gian trước/sau can thiệp cho AI Coach.

### Giai đoạn 4: Nghiên cứu Đo lường Tập trung trên Trình duyệt & Cơ chế Can thiệp Hành vi — **Quốc Việt**
- **Phạm vi nghiên cứu:** [`web_workspace/focus_room.py`](./web_workspace/focus_room.py), phối hợp logic Khiên chặn Hyper Focus trong [`macos_app/Sources/main.swift`](./macos_app/Sources/main.swift) và [`backend/app/main.py`](./backend/app/main.py)
- **Giới hạn kỹ thuật ban đầu:**
  - Trong `build_focus_room_html`, đồng hồ chỉ dừng cộng `activeSec` khi `document.hidden == true`. Nếu mở tab Focus Room trên màn hình phụ (split-screen) hoặc rời máy mà không ẩn tab, `window.blur` mới đổi dòng trạng thái chứ chưa dừng đếm; ngoài ra `startSession()` đang gán cứng `user_id: 'local_user'` và `block_level: 1`.
  - Khiên chặn hiện tại mới áp dụng **chặn cứng nhị phân** (chuyển hướng URL ngay lập tức + bật `ShieldPanelWindow`), dễ gây phản ứng tắt khiên khi người dùng cần tra cứu nhanh trong lúc học nhóm.
- **Hướng nghiên cứu & cải thiện:**
  1. **Multi-Signal Browser Attention Inference:** Kết hợp `Page Visibility API` + `window.blur/focus` + theo dõi tương tác nhẹ có debounce + xác nhận định kỳ cho chế độ *Passive Reading* để phân biệt đọc tài liệu thật với mở tab bỏ đó.
  2. **Can thiệp Thích ứng (Just-in-Time Adaptive Intervention — JITAI):** Thử nghiệm các mức ma sát (chặn mềm kèm đếm ngược suy nghĩ 10 giây, thẻ ngoại lệ ngắn 2 phút có lý do) và so sánh với chặn cứng qua tỷ lệ quay lại công việc và tỷ lệ tắt khiên.
  3. **Động lực học Phiên tập trung (Behavioral Loop):** Nghiên cứu cơ chế streak, phục hồi nhịp tập trung sau ngắt quãng và cá nhân hoá thông điệp nhắc nhở theo ngữ cảnh phiên.
- **Đã triển khai:**
  - **Đo chú ý đa tín hiệu** ([`focus_room.py`](./web_workspace/focus_room.py)): `activeSec` chỉ tăng khi tab hiển thị, cửa sổ đang được chọn (`document.hasFocus()`) và có tương tác trong 60 giây gần nhất; đoạn chưa được xác minh bị tính lại thành `idle_duration_sec`. Chế độ *Đọc tài liệu* hỏi xác nhận mỗi 5 phút, chờ trả lời 30 giây. `startSession()` nhận `user_id`, `block_level` và `intervention_mode` từ dashboard thay cho giá trị gán cứng.
  - **JITAI** ([`jitai.py`](./web_workspace/jitai.py), `POST /api/v1/focustime/exception`): bật bằng ô *Chặn mềm thích ứng* ở tab Phòng tập trung (mặc định vẫn là chặn cứng). Chặn mềm đếm ngược 10 giây rồi cho xin thẻ ngoại lệ 2 phút kèm lý do; thẻ thứ hai chờ 20 giây, hết 2 thẻ mỗi phiên thì quay về chặn cứng.
  - **So sánh chặn cứng với JITAI:** backend ghi `blocked`, `returned`, `pass`, `shield_off` theo từng chế độ và trả tỷ lệ trong `focustime.intervention_summary` của `GET /api/v1/live/status`.
  - **Behavioral loop:** payload phiên có thêm `longest_streak_sec`, `interruptions`, `attention_ratio`; Focus Room hiện lời nhắc phục hồi khi quay lại sau ngắt quãng.
- **Giới hạn còn lại:**
  - Bộ chặn cục bộ trong `main.swift` chưa đọc `focustime.exception_domains`, nên thẻ ngoại lệ chưa có hiệu lực trên ứng dụng macOS.
  - Cổng chặn mềm trên trang khiên chỉ chạy ở chế độ một người dùng (`local_user`) vì trang hiện ra trước bước đăng nhập.
  - Chưa có số liệu thực nghiệm so sánh hai chế độ; cần chạy phiên thật ở cả `hard` và `jitai`.

### Giai đoạn 5: Nghiên cứu Trực quan hoá Hành vi, Mô hình Nhịp độ & Đánh giá Thực nghiệm Hệ thống — **Hiếu**
- **Phạm vi nghiên cứu:** [`dashboard/streamlit_app.py`](./dashboard/streamlit_app.py) và phần tổng hợp chỉ số `_build_live_status_payload` trong [`backend/app/main.py`](./backend/app/main.py)
- **Giới hạn kỹ thuật hiện tại:**
  - Trong `render_openai_coach_tab`, `avg_session_min=45.0` đang bị gán cứng khi tính Focus Score và gửi payload cho OpenAI thay vì tính từ độ dài phiên liền mạch thực tế; khi fallback, `live_top` đang gán chung `start_ts = now()`.
  - Trong `_build_live_status_payload`, phép dự báo `Goal Pace` giả định cứng ngày làm việc từ `07:00` đến `21:00` (`(now_local.hour - 7) / 14.0`), khiến người học/làm việc ca tối hoặc đêm dễ bị gắn nhãn `"Tight pace"` thiếu chính xác.
  - Giao diện chưa trực quan hoá được *chuỗi chuyển dịch ngữ cảnh* (từ tác vụ nào trượt sang xao nhãng nào) và chưa có bộ đánh giá thực nghiệm định lượng chuẩn cho toàn hệ thống.
- **Hướng nghiên cứu & cải thiện:**
  1. **Cá nhân hoá Mô hình Nhịp độ (Adaptive Goal Pace):** Xây dựng công thức dự báo `Goal Pace` theo phân bố giờ hoạt động lịch sử (chronotype) của từng người dùng và tính động `avg_session_min` thực tế trên Dashboard.
  2. **Trực quan hoá Hành vi nâng cao (Behavioral Visual Analytics):** Thiết kế biểu đồ dòng thời gian chuyển dịch ngữ cảnh (*Context-Switch Timeline* / *Sankey Flow* từ ứng dụng làm việc → nguồn xao nhãng) và đối sánh xu hướng đa ngày/tuần.
  3. **Khung Đánh giá Thực nghiệm & Ablation Study:** Xây dựng tập dữ liệu gán nhãn chuẩn để đo Precision/Recall/F1 của bộ phân loại, đo sai số thời gian trước/sau lọc AFK & Sweep-Line, và thử nghiệm A/B trong nhóm (bật vs. tắt Focus Shield / AI Nudge) để định lượng mức cải thiện độ dài phiên Deep Work trung bình.
