# ⚡ LifeAnalytics — Native macOS (`LifeAnalytics.app`), Native Windows 10/11 (`LifeAnalytics.exe`) & RescueTime AI Platform

> **Understand Your Life Through Data — Native macOS Menu Bar Agent (22 Browsers) & Native Windows 10/11 System Tray Agent (24 Browsers via UI Automation) · 2s Real-Time Sync (Zero 5-Minute Lag!) · 2-Layer Non-Locking Hyper-Focus Shield · OpenAI `gpt-4o-mini` Smart Context**

[![CI Status](https://img.shields.io/badge/CI-7%2F7%20Pytest%20Suites%20%2B%20Windows%20.exe-10B981)](./.github/workflows/ci.yml)
[![macOS Native](https://img.shields.io/badge/macOS%20App-Swift%20%2B%20SwiftUI%20Menu%20Bar-0EA5E9)](./macos_app/Sources/main.swift)
[![Windows Native](https://img.shields.io/badge/Windows%2010%2F11-High--DPI%20Tray%20%2B%20UIA%20%2B%20WASAPI-2563EB)](./windows_app/)
[![REA Analysis](https://img.shields.io/badge/Architecture-Clean--Room%20REA%20Verified-F59E0B)](./docs/REA_RESCUETIME_ANALYSIS.md)
[![AI Engine](https://img.shields.io/badge/OpenAI-gpt--4o--mini%20Smart%20Context-8B5CF6)](./ml_engine/openai_service.py)

📖 **Tài liệu Đặc tả Kiến trúc Tổng thể (16 Chương):** 👉 **[`LIFE_ANALYTICS_MASTER_DOCUMENT.md`](./LIFE_ANALYTICS_MASTER_DOCUMENT.md)**
🔬 **Báo cáo Phân tích Kiến trúc `RescueTime.app` (REA) & Clean-Room Reconstruction:** 👉 **[`docs/REA_RESCUETIME_ANALYSIS.md`](./docs/REA_RESCUETIME_ANALYSIS.md)**

---

## 1. So Sánh Kiến Trúc `RescueTime.app` vs. `LifeAnalytics` (macOS & Windows 10/11 Clean-Room)

| Tiêu chí Kỹ thuật | `RescueTime.app` (`v3.4.2.6`) | ⚡ `LifeAnalytics.app` & `LifeAnalytics.exe` (Multi-OS Clean-Room) |
| :--- | :--- | :--- |
| **Giao diện Khay Hệ thống Gốc** | `LSUIElement=1` + `NSPopover` nhúng `WKWebView` | **macOS:** Native Swift/SwiftUI `NSPopover` (`388pt`) · **Windows 10/11:** High-DPI Win32 `Shell_NotifyIconW` System Tray + `388px` Daylight Porcelain Popover (`SPI_GETWORKAREA`). |
| **Độ trễ cập nhật số liệu** | Khoá cứng React Query `staleTime: 300*1e3` (**trễ 5 phút**, hiện `0m`) | **Cập nhật thời gian thực mỗi 2.0 giây** (`POST /api/v1/live/heartbeat` Continuous Merger + `@st.fragment(run_every=2)`). |
| **Theo dõi URL Không Cần Extension** | 22 trình duyệt WebKit & Chromium qua AppleEvents + WS cho Firefox | **macOS:** 22 Bundle IDs qua AppleEvents + `AXTitle` · **Windows 10/11:** **Mở rộng lên 24 trình duyệt** (16 Chromium + 8 Gecko/Firefox) qua **Windows UI Automation (`IUIAutomation`)** + suy luận tiêu đề thông minh! |
| **Khiên Chặn Hyper Focus 2 Lớp** | 2 cấp độ (`personal=1`, `personal_comm=2`) — tính năng trả phí | **Miễn phí 100% cả 2 cấp độ trên cả macOS & Windows**: Lớp 1 chuyển hướng tab + thu nhỏ app/game (`SW_MINIMIZE`); Lớp 2 bật **Khiên nổi không khóa máy `560x390`** (`Esc` / `"Quay về"` + 5s grace cooldown). |
| **Chỉ số Daily Review & AI** | `Distraction shifts/hr`, `Comm shifts/hr`, `Goal Pace` | Đầy đủ bộ chỉ số Daily Review **+** **Cố vấn OpenAI `gpt-4o-mini`** hiểu ngữ cảnh học thuật vs giải trí (lọc sạch PII đường dẫn macOS & `C:\Users\<user>\` trên Windows). |

---

## 2. Kiến Trúc Hệ Thống 5 Tầng (Native macOS & Windows + Live API + OpenAI + Neon DB + Web UI)

```mermaid
flowchart LR
    subgraph NativeAndWeb["1. Bộ Thu Thập Thời Gian Thực (2.0s)"]
        MAC["Native macOS LifeAnalytics.app (SwiftUI + 22 Browsers + CoreAudio)"]
        WIN["Native Windows 10/11 LifeAnalytics.exe (Win32 Tray + 24 Browsers UIA + WASAPI)"]
        CLI["Cross-Platform CLI Agent (desktop_agent/)"]
    end

    subgraph LiveBackend["2. FastAPI Continuous Heartbeat Merger"]
        PRIV["Multi-OS PII & Vault Redactor (privacy.py)"]
        HB["POST /api/v1/live/heartbeat (Zero 300s Lag)"]
        FT["2-Level FocusTime & Permissions (/api/v1/desktop/*)"]
    end

    subgraph Intelligence["3. RescueTime 5-Level & OpenAI Coach"]
        PULSE["Productivity Pulse 0-100 & Shifts/hr"]
        OAI["OpenAI gpt-4o-mini Smart Context"]
    end

    subgraph Storage["4. PostgreSQL 16 (12 Bảng)"]
        DB["Local / Supabase / Neon SQL (schema.sql)"]
    end

    subgraph UI["5. Native Tray Popovers & Live Web UI"]
        POP["macOS Menu Bar & Windows Tray Popover (388px)"]
        WEB["Streamlit Live 2s Dashboard (port 8501)"]
    end

    MAC --> PRIV
    WIN --> PRIV
    CLI --> PRIV
    PRIV --> HB --> PULSE --> OAI --> DB
    HB <--> FT
    DB --> POP
    DB --> WEB
```

---

## 3. Windows 10/11 Native System Tray App (`windows_app/`)

Gói [`windows_app/`](./windows_app/) cùng mô-đun thu thập [`desktop_agent/win32_telemetry.py`](./desktop_agent/win32_telemetry.py) mở rộng toàn bộ trải nghiệm gốc của `LifeAnalytics.app` sang **Windows 10 & Windows 11** mà không cần quyền Administrator (Zero-UAC) và không cần cài Browser Extension:

### 3.1. Ma Trận Mở Rộng Kỹ Thuật macOS vs. Windows 10/11

| Thành phần Kiến trúc | Bản gốc macOS (`macos_app/`) | Bản mở rộng Windows 10/11 (`windows_app/` & `win32_telemetry.py`) |
| :--- | :--- | :--- |
| **System Tray & Popover UI** | Swift/SwiftUI `NSStatusItem` + `388pt` `NSPopover` | Per-Monitor-V2 High-DPI Win32 `Shell_NotifyIconW` System Tray + **`388px` Daylight Porcelain Popover** neo chuẩn vào khay tác vụ qua `SPI_GETWORKAREA`. |
| **Cửa sổ tiền cảnh & UWP Unwrap** | `NSWorkspace.frontmostApplication` + `LSApplicationCategoryType` | Win32 `GetForegroundWindow` + `GetWindowTextW` + **`EnumChildWindows` bóc lớp UWP `CoreWindow`** phía sau `ApplicationFrameHost.exe` + đọc `version.dll` `FileDescription` & Registry `Uninstall` nhận diện IDE/Office/Game. |
| **Theo dõi URL Trình duyệt (Không Extension)** | 22 trình duyệt WebKit/Chromium qua AppleEvents (`AXTitle` cho Firefox) | **24 trình duyệt Windows**: 16 Chromium (`chrome.exe`, `msedge.exe`, `brave.exe`, `vivaldi.exe`, `opera.exe`, `opera_gx.exe`, `arc.exe`, `chromium.exe`, `browser.exe`, `whale.exe`, `thorium.exe`, `centbrowser.exe`, `iridium.exe`, `maxthon.exe`, `sidekick.exe`, `comet.exe`) **+ 8 Gecko/Độc lập** (`firefox.exe`, `zen.exe`, `waterfox.exe`, `librewolf.exe`, `floorp.exe`, `palemoon.exe`, `seamonkey.exe`, `duckduckgo.exe`) qua **UI Automation** có cache `(hwnd, title)` & xử lý ký tự ẩn `\u200b` của Edge. |
| **Âm thanh hệ thống (`is_audible`)** | CoreAudio `kAudioDevicePropertyDeviceIsRunningSomewhere` | **Windows Core Audio (`WASAPI` / `mmdevapi.dll`)** COM `IMMDeviceEnumerator` -> `IAudioMeterInformation::GetPeakValue > 0.0005` bảo toàn phiên nghe giảng/họp thực tế. |
| **Nghỉ phần cứng & Khóa máy (`Win+L`)** | `CGEventSource` + `ioreg -c IOHIDSystem` | `GetLastInputInfo` + 64-bit `GetTickCount64` (chống tràn 49.7 ngày) **+ phát hiện khóa máy `Win+L`** (`OpenInputDesktop` / `LockApp.exe` / `LogonUI.exe` ép `idle >= 120s`, không bao giờ ghi nhầm Deep Work khi khóa màn hình). |
| **Khiên Hyper Focus 2 Lớp (`0.6s`)** | AppleScript redirect + `560x390` `.floating` `ShieldPanelWindow` | **Lớp 1:** Chuyển hướng tab trình duyệt về `?focustime_blocked=1&domain=...` + `ShowWindow(hwnd, SW_MINIMIZE)` với game/chat; **Lớp 2:** Khiên nổi `TopMost` **`560x390`** không khóa máy (`Esc` hoặc nút **"Quay về"** kích hoạt 5.0s grace cooldown & khôi phục cửa sổ làm việc gần nhất; tuyệt đối không dùng `BlockInput` hay `TerminateProcess`). |
| **Ghép nối Google PKCE & Autostart** | `UserDefaults` + `Info.plist` `lifeanalytics://` | `%APPDATA%\LifeAnalytics\config.json` + đăng ký giao thức **`HKCU\Software\Classes\lifeanalytics`** (`lifeanalytics://pair?...`) + IPC đơn tiến trình + tự khởi động `HKCU\...\CurrentVersion\Run` (100% Zero-UAC). |

### 3.2. Đóng Gói `.exe` & Cài Đặt Nhanh Trên Windows 10/11 (PowerShell)

```powershell
# 1. Cài đặt thư viện & PyInstaller trên Windows 10/11
python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller

# 2. Sinh biểu tượng đa kích thước AppIcon.ico (16px..256px) & đóng gói LifeAnalytics.exe + LifeAnalytics-Windows.zip
pwsh -File windows_app/build_windows.ps1

# 3. Cài đặt Zero-UAC vào %LOCALAPPDATA%\Programs\LifeAnalytics (đăng ký lifeanalytics:// & Autostart)
powershell -ExecutionPolicy Bypass -File windows_app/install_windows.ps1

# (Mẹo SmartScreen khi tải file .zip từ GitHub Releases):
Unblock-File .\LifeAnalytics-Windows.zip
```

### 3.3. Tham Số Dòng Lệnh (`python -m windows_app` / `LifeAnalytics.exe`)

| Cờ CLI | Chức năng |
| :--- | :--- |
| *(không truyền cờ)* | Khởi chạy ứng dụng khay hệ thống Windows (`Shell_NotifyIconW`), Popover `388px`, đồng bộ nhịp tim `2s/5s` và Khiên Hyper Focus `0.6s`. |
| `--headless-once` | Thu thập 1 ảnh chụp telemetry thực tế (`source="windows_native_app"`, `supported_browsers_count=24`, `uia_available`, `is_audible`, `idle_seconds`), in JSON chuẩn và thoát `0`. |
| `--verify-shield-self-test` | Tự kiểm tra luật chặn 24 trình duyệt, xử lý tiêu đề Edge `\u200b`, hình học Khiên nổi `560x390`, phím thoát `Esc` và kiểm định mật độ điểm ảnh Daylight Porcelain/Cobalt. |
| `--render-ui-preview <dir>` | Kết xuất 5 ảnh PNG giao diện Popover & Khiên `560x390` chuẩn Daylight Porcelain bằng Pillow (chạy headless trên cả Windows, macOS và Linux CI). |
| `--register-protocol` | Đăng ký URL scheme `lifeanalytics://` vào `HKCU\Software\Classes\lifeanalytics` (không cần quyền Admin). |
| `--enable-autostart` / `--disable-autostart` | Bật hoặc tắt tự khởi động cùng Windows trong `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`. |
| `--pair-url "lifeanalytics://pair?..."` | Chuyển tiếp liên kết ghép nối Google PKCE / Device Token vào tiến trình đang chạy hoặc lưu trực tiếp vào `%APPDATA%\LifeAnalytics\config.json`. |

---

## 4. Khởi Chạy Trọn Bộ Trên macOS Trong 60 Giây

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

### Chạy Toàn Bộ 7 Bộ Kiểm Thử Tự Động (`pytest`)
```bash
PYTHONPATH=. TIMEZONE=Asia/Ho_Chi_Minh pytest -v data_pipeline/tests ml_engine/tests backend/tests web_workspace/tests desktop_agent/tests macos_app/tests windows_app/tests
```

---

## 5. Phân Chia 5 Giai Đoạn Nghiên Cứu & Cải Tiến Cho 5 Thành Viên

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
- **Đã triển khai** (chi tiết: [báo cáo GĐ 4](./docs/BAO_CAO_GD4.md)):
  - **Đo chú ý đa tín hiệu** ([`focus_room.py`](./web_workspace/focus_room.py)): `activeSec` chỉ tăng khi tab hiển thị, cửa sổ đang được chọn (`document.hasFocus()`) và có tương tác trong 60 giây gần nhất; đoạn chưa được xác minh bị tính lại thành `idle_duration_sec`. Chế độ *Đọc tài liệu* hỏi xác nhận mỗi 5 phút, chờ trả lời 30 giây. `startSession()` nhận `user_id`, `block_level` và `intervention_mode` từ dashboard thay cho giá trị gán cứng.
  - **JITAI** ([`jitai.py`](./web_workspace/jitai.py), `POST /api/v1/focustime/exception`): bật bằng ô *Chặn mềm thích ứng* cạnh nút *Bật Hyper Focus* ở tab Hôm nay (mặc định vẫn là chặn cứng). Chặn mềm đếm ngược 10 giây rồi cho xin thẻ ngoại lệ 2 phút kèm lý do; thẻ thứ hai chờ 20 giây, hết 2 thẻ mỗi phiên thì quay về chặn cứng. Thẻ được lưu chung bảng `snoozed_targets` với nút *Mở tạm 2 phút*; trong phiên JITAI, nút này bị khoá để không bỏ qua bước nêu lý do.
  - **AI nhận diện website giải trí:** khi Hyper Focus bật, website chưa có trong danh sách được AI đánh giá (tên miền, tiêu đề, URL đã lọc PII); nếu là web giải trí thì app đưa tab về trang khiên. Mỗi website chỉ hỏi AI một lần và dùng lại kết quả cho tới khi backend khởi động lại. Cần đặt `OPENROUTER_API_KEY` (khoá `sk-or-...`) trong `.env` hoặc biến môi trường của **backend**; `OPENAI_API_KEY` vẫn dùng được. Đổi mô hình bằng `OPENAI_MODEL`. Không có khoá, hết `OPENAI_DAILY_LIMIT_PER_USER` hoặc AI lỗi thì website lạ không bị chặn. Quy tắc riêng của người dùng luôn thắng AI.
  - **App máy tính tôn trọng thẻ:** bộ chặn cục bộ của Windows (`windows_app/agent_vm.py`) và macOS (`macos_app/Sources/main.swift`) đọc `focustime.snoozed_targets`, cho mở trang đang có thẻ rồi chặn lại khi hết hạn.
  - **So sánh chặn cứng với JITAI:** backend ghi `blocked`, `returned`, `pass`, `shield_off` theo từng chế độ, trả tỷ lệ trong `focustime.intervention_summary` của `GET /api/v1/live/status` và hiện ở tab Hôm nay khi đã có lần chặn.
  - **Behavioral loop:** payload phiên có thêm `longest_streak_sec`, `interruptions`, `attention_ratio`; Focus Room hiện lời nhắc phục hồi khi quay lại sau ngắt quãng.
- **Giới hạn còn lại:**
  - Trang khiên cấp thẻ cho tài khoản Google đang đăng nhập dashboard trên cùng trình duyệt; nếu chưa đăng nhập, thẻ rơi vào `local_user` và không tới app đã ghép tài khoản.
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
