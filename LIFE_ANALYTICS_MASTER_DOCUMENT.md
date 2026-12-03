# ⚡ LIFEANALYTICS — TÀI LIỆU ĐẶC TẢ KIẾN TRÚC NATIVE MACOS MENU BAR APP & RESCUETIME AI (V4.0)

> **Tên dự án:** LifeAnalytics — Personal Data Intelligence Platform (*Native Swift macOS Menu Bar Agent + 2s Real-Time RescueTime AI + OpenAI Smart Context*)
> **Kiến trúc Phiên bản 4.0:** **Clean-Room Native `LifeAnalytics.app` (`Swift` + `SwiftUI`, 22-Browser AppleScript)** · **Chrome Extension Manifest V3** · **5-Level Productivity Pulse (`-2`..`+2`)** · **2-Level FocusTime Shield** · **OpenAI `gpt-4o-mini` Coach**
> **Báo cáo REA chuyên sâu:** [`docs/REA_RESCUETIME_ANALYSIS.md`](./docs/REA_RESCUETIME_ANALYSIS.md) (`ev_0726c01681793add49703864904197533ff37ad7875996745bd6e4e3146cadfc`)
> **Kho mã nguồn chính thức:** `https://github.com/hungdata/LifeAnalytics`

---

## Tóm Tắt Điều Hành & Tái Kiến Thiết Clean-Room v4.0 (Executive Summary)

1. **Ứng dụng gốc macOS Menu Bar `LifeAnalytics.app` (`macos_app/` — 100% Clean-Room Swift + SwiftUI):** Chạy ẩn trên thanh Menu Bar (`LSUIElement = true`), mở bảng điều khiển tối `NSPopover` (360×500), theo dõi URL trên **22 trình duyệt WebKit & Chromium không cần cài Extension**, đọc tiêu đề cửa sổ `AXTitle` và thời gian nghỉ phần cứng mỗi **2.0 giây** (khắc phục hoàn toàn lỗi trễ 5 phút `staleTime: 300*1e3` của `RescueTime.app`).
2. **Khiên Chặn Xao Nhãng FocusTime 2 Cấp Độ:** Hỗ trợ cả **Level 1 (`Standard` — chặn MXH `-2`)** và **Level 2 (`Strict` — chặn cả MXH `-2` lẫn ứng dụng Chat/Tin nhắn `-1`)** thông qua cả AppleEvents gốc trên macOS lẫn Chrome Extension Manifest V3.
3. **Bộ Chỉ Số Daily Review & Cố Vấn OpenAI `gpt-4o-mini`:** Tính toán thời gian thực `Productivity Pulse (0–100)`, `Focus Score (35/30/20/15%)`, `Distraction shifts/hr`, `Communication shifts/hr`, `Focus Sessions` và dự báo nhịp độ `Goal Pace` (`Goal met!` / `On pace` / `Tight pace`), kết hợp phân tích cá nhân hoá bằng OpenAI sau khi đã lọc sạch PII.

---

## Mục Lục Tổng Thể (Clickable Table of Contents)

- [🔬 BÁO CÁO PHÂN TÍCH NGƯỢC KIẾN TRÚC `RescueTime.app` (REA) & TÁI KIẾN THIẾT CLEAN-ROOM `LifeAnalytics.app`](#báo-cáo-phân-tích-ngược-kiến-trúc-rescuetimeapp-rea--tái-kiến-thiết-clean-room-lifeanalyticsapp)
  - [1. Bằng Chứng Quan Sát Đã Kiểm Chứng Từ Tệp Nhị Phân (Verified REA Observations)](#1-bằng-chứng-quan-sát-đã-kiểm-chứng-từ-tệp-nhị-phân-verified-rea-observations)
  - [2. Giải Mã Nguyên Nhân Gốc Rễ Hiện Tượng Trễ 5 Phút (`0m` Lag) Của RescueTime](#2-giải-mã-nguyên-nhân-gốc-rễ-hiện-tượng-trễ-5-phút-0m-lag-của-rescuetime)
  - [3. Danh Mục 22 Trình Duyệt Hỗ Trợ Đọc URL & Chặn FocusTime Không Cần Cài Extension](#3-danh-mục-22-trình-duyệt-hỗ-trợ-đọc-url--chặn-focustime-không-cần-cài-extension)
  - [4. Các Chỉ Số Đánh Giá Hằng Ngày (Daily Review & Goal Pace Metrics)](#4-các-chỉ-số-đánh-giá-hằng-ngày-daily-review--goal-pace-metrics)
  - [5. Bảng Đối Chiếu Ánh Xạ Kiến Trúc Sang Hệ Thống Clean-Room `LifeAnalytics`](#5-bảng-đối-chiếu-ánh-xạ-kiến-trúc-sang-hệ-thống-clean-room-lifeanalytics)
- [PHẦN I: TẦM NHÌN SẢN PHẨM PURE-WEB, THU THẬP ĐA NGUỒN TRÌNH DUYỆT & KIẾN TRÚC DATA ENGINEERING (DOMAIN 1 — HƯNG)](#phần-i-tầm-nhìn-sản-phẩm-pure-web-thu-thập-đa-nguồn-trình-duyệt--kiến-trúc-data-engineering-domain-1--hưng)
  - [Chương 1: Tầm Nhìn Điều Hành — LifeAnalytics: Nền Tảng Phân Tích Hành Vi 100% Pure-Web & OpenAI](#chương-1-tầm-nhìn-điều-hành--lifeanalytics-nền-tảng-phân-tích-hành-vi-100-pure-web--openai)
  - [Chương 2: Ma Trận 10 Nguồn Dữ Liệu Pure-Web & Cơ Chế Thu Thập Không Cần Cài App](#chương-2-ma-trận-10-nguồn-dữ-liệu-pure-web--cơ-chế-thu-thập-không-cần-cài-app)
  - [Chương 3: Đại Số Khoảng Thời Gian Trên Web — Trừ Khoảng Khuất Tab Thông Minh & Gộp Đa Nguồn Sweep-Line $O(N \log N)$](#chương-3-đại-số-khoảng-thời-gian-trên-web--trừ-khoảng-khuất-tab-thông-minh--gộp-đa-nguồn-sweep-line-on-log-n)
  - [Chương 4: Kiến Trúc Cloud Medallion 5 Tầng, Chi Phí Vận Hành Website & Playbook Thành Viên 1 (Hưng)](#chương-4-kiến-trúc-cloud-medallion-5-tầng-chi-phí-vận-hành-website--playbook-thành-viên-1-hưng)
- [PHẦN II: KIẾN TRÚC OPENAI API LAI (HYBRID RULE + LLM), PHÂN TÍCH HÀNH VI WEB & TOÁN HỌC FOCUS SCORE (DOMAIN 2 — MING)](#phần-ii-kiến-trúc-openai-api-lai-hybrid-rule--llm-phân-tích-hành-vi-web--toán-học-focus-score-domain-2--ming)
  - [Chương 5: Kiến Trúc Phân Loại Lai 2 Tầng (0ms Rule-Based + Official OpenAI `gpt-4o-mini` API)](#chương-5-kiến-trúc-phân-loại-lai-2-tầng-0ms-rule-based--official-openai-gpt-4o-mini-api)
  - [Chương 6: Phân Tích Hành Vi Học Tập Trên Web (30–90 Ngày) & Bản Đồ Nhiệt $7 \times 24$](#chương-6-phân-tích-hành-vi-học-tập-trên-web-3090-ngày--bản-đồ-nhiệt-7-times-24)
  - [Chương 7: Cố Vấn Học Tập OpenAI Có Kiểm Chứng & Hàng Rào Chống Ngụy Biện Nhân Quả](#chương-7-cố-vấn-học-tập-openai-có-kiểm-chứng--hàng-rào-chống-ngụy-biện-nhân-quả)
  - [Chương 8: Đặc Tả Toán Học Chỉ Số Focus Score (0–100) & Playbook Thành Viên 2 (Ming)](#chương-8-đặc-tả-toán-học-chỉ-số-focus-score-0100--playbook-thành-viên-2-ming)
- [PHẦN III: KIẾN TRÚC CLOUD DATABASE 12 BẢNG, FASTAPI WEB BACKEND & BẢO MẬT KHOÁ OPENAI / PII (DOMAIN 3 — KHÁNH)](#phần-iii-kiến-trúc-cloud-database-12-bảng-fastapi-web-backend--bảo-mật-khoá-openai--pii-domain-3--khánh)
  - [Chương 9: Kiến Trúc Cơ Sở Dữ Liệu Đám Mây 12 Bảng Chuẩn Pure-Web (Supabase / Neon PostgreSQL 16)](#chương-9-kiến-trúc-cơ-sở-dữ-liệu-đám-mây-12-bảng-chuẩn-pure-web-supabase--neon-postgresql-16)
  - [Chương 10: Thiết Kế REST API FastAPI, Cổng Cố Vấn OpenAI Phía Server & Redis Sub-50ms](#chương-10-thiết-kế-rest-api-fastapi-cổng-cố-vấn-openai-phía-server--redis-sub-50ms)
  - [Chương 11: Bảo Mật Khoá Bí Mật OpenAI Phía Server, Lọc PII Trình Duyệt & Playbook Thành Viên 3 (Khánh)](#chương-11-bảo-mật-khoá-bí-mật-openai-phía-server-lọc-pii-trình-duyệt--playbook-thành-viên-3-khánh)
- [PHẦN IV: KHÔNG GIAN TẬP TRUNG WEB ZERO-INSTALL & KỸ THUẬT BROWSER TELEMETRY (`PAGE VISIBILITY API`) (DOMAIN 4 — QUỐC VIỆT)](#phần-iv-không-gian-tập-trung-web-zero-install--kỹ-thuật-browser-telemetry-page-visibility-api-domain-4--quốc-việt)
  - [Chương 12: Kỹ Thuật Đo Lường Hành Vi Ngay Trong Trình Duyệt (`Page Visibility API`), Web Connectors & Playbook Thành Viên 4 (Quốc Việt)](#chương-12-kỹ-thuật-đo-lường-hành-vi-ngay-trong-trình-duyệt-page-visibility-api-web-connectors--playbook-thành-viên-4-quốc-việt)
- [PHẦN V: GIAO DIỆN WEB DASHBOARD, HƯỚNG DẪN DEPLOY WEBSITE MIỄN PHÍ GIẤU KÍN OPENAI KEY, CI/CD & LỘ TRÌNH 12 TUẦN (DOMAIN 5 — HIẾU)](#phần-v-giao-diện-web-dashboard-hướng-dẫn-deploy-website-miễn-phí-giấu-kín-openai-key-cicd--lộ-trình-12-tuần-domain-5--hiếu)
  - [Chương 13: Thiết Kế UI/UX Pure-Web Dashboard, Triển Khai Website Công Khai Miễn Phí & Cổng Kiểm Định CI/CD](#chương-13-thiết-kế-uiux-pure-web-dashboard-triển-khai-website-công-khai-miễn-phí--cổng-kiểm-định-cicd)
  - [Chương 14: Lộ Trình Thực Thi Tổng Thể 12 Tuần (26 Tasks Pure-Web), Ma Trận RACI & Playbook Thành Viên 5 (Hiếu)](#chương-14-lộ-trình-thực-thi-tổng-thể-12-tuần-26-tasks-pure-web-ma-trận-raci--playbook-thành-viên-5-hiếu)
- [PHẦN VI: CẨM NANG AI PERSONA THỰC CHIẾN (`/prompts-chat`) & TÀI LIỆU THAM KHẢO TOÀN HỆ THỐNG](#phần-vi-cẩm-nang-ai-persona-thực-chiến-prompts-chat--tài-liệu-tham-khảo-toàn-hệ-thống)
  - [Chương 15: Cẩm Nang AI Persona Thực Chiến Cho Đội Ngũ 5 Thành Viên LifeAnalytics (Trích Xuất Nguyên Bản Từ `/prompts-chat`)](#chương-15-cẩm-nang-ai-persona-thực-chiến-cho-đội-ngũ-5-thành-viên-lifeanalytics-trích-xuất-nguyên-bản-từ-prompts-chat)

---

# 🔬 BÁO CÁO PHÂN TÍCH NGƯỢC KIẾN TRÚC `RescueTime.app` (REA) & TÁI KIẾN THIẾT CLEAN-ROOM `LifeAnalytics.app`

> **Công cụ kiểm chứng:** `rea@6.7.0` + Mach-O / NIB / AppleScript / JS Bundle Inspection
> **Đối tượng khảo sát:** `/Applications/RescueTime.app` (`v3.4.2.6`)
> **Mã băm nhị phân (SHA-256):** `6d0c97c3f482af03bc211793021b5888f6e6b94b476aad2f43cfa8a7ab9ceae3`
> **REA Evidence ID:** `ev_0726c01681793add49703864904197533ff37ad7875996745bd6e4e3146cadfc`
> **Cam kết Pháp lý & Kỹ thuật (100% Clean-Room Reconstruction):** Toàn bộ mã nguồn trong `macos_app/`, `desktop_agent/`, `backend/`, `ml_engine/`, `browser_extension/` và `dashboard/` được viết mới hoàn toàn từ đầu dựa trên đặc tả hành vi giao thức hệ điều hành macOS công khai — **không sao chép bất kỳ dòng mã nhị phân, tài nguyên đồ hoạ hay thư viện độc quyền nào** của RescueTime.

---

## 1. Bằng Chứng Quan Sát Đã Kiểm Chứng Từ Tệp Nhị Phân (Verified REA Observations)

### 1.1. Cấu trúc Gói Ứng dụng macOS (`Contents/Info.plist` & NIB Shell)
- **Định dạng thực thi:** Universal Mach-O Binary hỗ trợ song song hai kiến trúc `arm64` (Apple Silicon) và `x86_64` (Intel).
- **Chế độ Menu Bar Agent (`LSUIElement = 1`):** Ứng dụng chạy ẩn trên thanh trạng thái phía trên màn hình macOS (`NSStatusBar`), không chiếm chỗ trên thanh Dock và mở giao diện điều khiển qua cửa sổ nổi `NSPopover`.
- **Custom URL Scheme:** Đăng ký giao thức `CFBundleURLSchemes = ["rescuetime"]` để liên kết sâu giữa trang web quản trị và tiến trình trên máy.
- **Giao diện NIB & Khởi động cùng hệ thống:** Tệp `RescueTime.nib` chứa **73 objects** và **38 connections**, đi kèm ứng dụng phụ trợ `Contents/Library/LoginItems/RescueTime Helper.app` liên kết `ServiceManagement.framework` để tự khởi chạy khi đăng nhập macOS.

### 1.2. Các Phân hệ Lõi C++ / Objective-C++ / Swift Bên Trong Binary
Phân tích bảng ký hiệu (Symbol Table) và các nhánh thực thi xác nhận 5 mô-đun cốt lõi:
1. `rt::daemon`: Vòng lặp nền điều phối chu kỳ lấy mẫu cửa sổ đang hoạt động và trạng thái nghỉ phần cứng.
2. `RTCore::FocusManager`: Quản lý trạng thái phiên tập trung **FocusTime**, đếm ngược thời gian và kích hoạt luật chặn xao nhãng theo cấp độ.
3. `RTCore::Network::API`: Đóng gói lô dữ liệu hoạt động đồng bộ định kỳ lên máy chủ đám mây.
4. `RescueTime::RTX::WebviewCacheManager`: Quản lý bộ nhớ đệm cho giao diện `WKWebView` nhúng bên trong `NSPopover`.
5. Hạ tầng sự kiện bất đồng bộ `asio` (`kqueue_reactor` + `deadline_timer_service` trên nhân Darwin/BSD) kết hợp máy chủ cục bộ `websocketpp` — được dùng **riêng cho trình duyệt `org.mozilla.firefox`** vì Firefox trên macOS không cung cấp từ điển AppleScript đọc URL tab đang mở như họ WebKit và Chromium!

---

## 2. Giải Mã Nguyên Nhân Gốc Rễ Hiện Tượng Trễ 5 Phút (`0m` Lag) Của RescueTime

Một câu hỏi thực tiễn lớn khi sử dụng `/Applications/RescueTime.app` là: *"Tại sao người dùng mở IDE làm việc liên tục 3–4 phút nhưng giao diện RescueTime vẫn hiển thị `0m`?"*

Kết quả kiểm tra gói giao diện React Query bên trong `WebviewCacheManager` chỉ ra bằng chứng xác thực:
- Truy vấn tóm tắt hiệu suất trong ngày (`U1` — Daily Summary Query) bị khoá cứng tham số bộ đệm **`staleTime: 300 * 1e3` (300.000 ms = đúng 5 phút)**!
- Truy vấn lịch sử hoạt động (`F1` — History Query) bị khoá cứng **`staleTime: 600 * 1e3` (600.000 ms = 10 phút)**!

```mermaid
sequenceDiagram
    participant User as "Người dùng trên macOS"
    participant RT as "RescueTime.app (staleTime = 300,000ms)"
    participant LA as "LifeAnalytics.app (2,000ms Live Merger)"

    User->>RT: Mở VS Code lập trình tại t = 0s..240s
    Note over RT: Batching + React Query staleTime 5 phút -> Vẫn hiện "0m"
    User->>LA: Mở VS Code lập trình tại t = 0s..2s
    LA->>LA: POST /api/v1/live/heartbeat -> Nối dài open_session tức thì (+2s)
    Note over LA: Thanh Menu Bar & Dashboard nhảy số ngay ở giây thứ 2!
```

---

## 3. Danh Mục 22 Trình Duyệt Hỗ Trợ Đọc URL & Chặn FocusTime Không Cần Cài Extension

Bằng chứng kiểm tra các tệp kịch bản AppleScript (`.scpt` gồm `CurrentApplicationName.scpt`, `CurrentApplicationPath.scpt`, `GetProcessID.scpt`) cùng bảng định danh Bundle ID cho thấy cơ chế đọc trực tiếp URL tab tiền cảnh không cần tiện ích mở rộng trên **22 biến thể trình duyệt** chia làm 2 họ từ điển AppleEvents:

| Nhóm Giao Thức AppleEvents | Lệnh truy vấn Tab hoạt động | Danh sách Bundle Identifiers (22 Trình duyệt) |
| :--- | :--- | :--- |
| **`applescript_webkit` (2)** | `URL of current tab of front window` & `name of current tab of front window` | `com.apple.Safari`, `com.apple.SafariTechnologyPreview` |
| **`applescript_chromium` (20)** | `URL of active tab of front window` & `title of active tab of front window` | `com.google.Chrome`, `com.google.Chrome.canary`, `com.google.Chrome.beta`, `com.google.Chrome.dev`, `com.brave.Browser`, `com.brave.Browser.beta`, `com.brave.Browser.dev`, `com.brave.Browser.nightly`, `com.microsoft.edgemac`, `com.microsoft.edgemac.Beta`, `com.microsoft.edgemac.Canary`, `com.microsoft.edgemac.Dev`, `com.operasoftware.Opera`, `com.operasoftware.OperaNext`, `com.operasoftware.OperaDeveloper`, `com.vivaldi.Vivaldi`, `com.vivaldi.Vivaldi.snapshot`, `company.thebrowser.Browser` (**Arc**), `org.chromium.Chromium`, `ru.yandex.desktop.yandex-browser` |

Khi người dùng kích hoạt **FocusTime** (khai báo quyền `NSAppleEventsUsageDescription` trong `Info.plist`), ứng dụng áp dụng **2 cấp độ chặn**:
- **Level 1 (`personal = 1` — Standard):** Chặn toàn bộ tên miền/ứng dụng xếp hạng `-2 Very Distracting` (mạng xã hội, video giải trí ngắn, xem phim).
- **Level 2 (`personal_comm = 2` — Strict):** Chặn **cả `-2` lẫn `-1`** bao gồm các ứng dụng nhắn tin/giao tiếp (`Zalo`, `Telegram`, `Messenger`, `Slack`, `Discord`, `Mail`) để bảo vệ tuyệt đối chu kỳ Deep Work!

---

## 4. Các Chỉ Số Đánh Giá Hằng Ngày (Daily Review & Goal Pace Metrics)

Từ các biểu thức tính toán báo cáo tổng kết ngày, hệ thống sử dụng 5 chỉ số định lượng cốt lõi:
1. **`Total focus work logged`:** Tổng thời gian tích luỹ ở hai bậc `+2 Very Productive` và `+1 Productive`.
2. **`Distraction shifts/hr` (`distraction_shifts_per_hour`):** Số lần người dùng trượt ngữ cảnh từ nhóm làm việc/trung tính (`>= 0`) sang nhóm xao nhãng (`< 0`) chia cho tổng số giờ hoạt động trong ngày.
3. **`Communication shifts/hr` (`comm_shifts_per_hour`):** Tần suất chuyển sang cửa sổ/tab trao đổi tin nhắn trên mỗi giờ hoạt động.
4. **`Focus Sessions`:** Số phiên làm việc tập trung kéo dài liên tục vượt ngưỡng tối thiểu.
5. **`Goal Pace Forecast`:** Đối chiếu tỷ lệ hoàn thành mục tiêu hiện tại với quỹ thời gian làm việc đã trôi qua trong ngày để phân loại trạng thái nhịp độ: **`Goal met!`** (Đã đạt mục tiêu), **`On pace`** (Đúng tiến độ), hoặc **`Tight pace`** (Cần tăng tốc).

---

## 5. Bảng Đối Chiếu Ánh Xạ Kiến Trúc Sang Hệ Thống Clean-Room `LifeAnalytics`

| Phân hệ trong `RescueTime.app` | Phân hệ Clean-Room tương ứng trong `LifeAnalytics` | Nâng cấp vượt trội của `LifeAnalytics` |
| :--- | :--- | :--- |
| `LSUIElement` Menu Bar + `NSPopover` (`WKWebView`) | [`macos_app/Sources/main.swift`](./macos_app/Sources/main.swift) + [`macos_app/Info.plist`](./macos_app/Info.plist) | Giao diện **Native SwiftUI** siêu nhẹ trong `NSPopover`, tiêu thụ RAM bằng `1/5` so với nhúng `WKWebView`. |
| `rt::daemon` + `.scpt` + `IOKit` Idle + `AXTitle` | `MacOSCollectorEngine` (Swift) & [`desktop_agent/rescuetime_agent.py`](./desktop_agent/rescuetime_agent.py) | Chu kỳ nhịp tim **2.0 giây**, có bộ nhớ đệm quyền AppleEvents `0.45s` không bao giờ treo luồng chính. |
| React Query `staleTime: 300*1e3` (trễ 5 phút) | `POST /api/v1/live/heartbeat` ([`backend/app/main.py`](./backend/app/main.py)) + `@st.fragment(run_every=2)` | **Độ trễ 2 giây (Zero `0m` Lag)** — gộp khoảng liên tục ngay từ giây đầu tiên! |
| `RTCore::FocusManager` (`personal=1`, `personal_comm=2`) | 2-Level FocusTime API + Native AppleScript Tab Redirector + [`browser_extension/`](./browser_extension/) | Chặn trang gây xao nhãng trên cả **22 trình duyệt macOS (không cần cài Extension)** lẫn qua Chrome Extension MV3. |
| Phân loại tĩnh theo tên miền | [`ml_engine/openai_service.py`](./ml_engine/openai_service.py) (`OpenAIStudyCoach` `gpt-4o-mini`) | Hiểu ngữ cảnh tiêu đề bài giảng học thuật vs giải trí trên YouTube/ChatGPT, đi kèm cố vấn AI tiếng Việt ẩn danh PII. |

---

# PHẦN I: TẦM NHÌN SẢN PHẨM PURE-WEB, THU THẬP ĐA NGUỒN TRÌNH DUYỆT & KIẾN TRÚC DATA ENGINEERING (DOMAIN 1 — HƯNG)

> **Phụ trách chuyên môn:** Thành viên 1 — **Hưng (Team Lead & Web Data Engineering)**
> **Phạm vi mã nguồn sở hữu:** [`data_pipeline/collector/web_sources_client.py`](./data_pipeline/collector/web_sources_client.py), [`data_pipeline/cleaning/afk_cleaner.py`](./data_pipeline/cleaning/afk_cleaner.py), [`data_pipeline/fusion/interval_merger.py`](./data_pipeline/fusion/interval_merger.py), [`data_pipeline/airflow_dags/medallion_pipeline_dag.py`](./data_pipeline/airflow_dags/medallion_pipeline_dag.py), [`data_pipeline/tests/test_pipeline.py`](./data_pipeline/tests/test_pipeline.py).

---

## Chương 1: Tầm Nhìn Điều Hành — LifeAnalytics: Nền Tảng Phân Tích Hành Vi 100% Pure-Web & OpenAI

### 1.1. Vì sao kiến trúc 100% Pure-Web (Zero-Install) vượt trội hơn mô hình cài đặt Agent truyền thống?

Các công cụ đo lường hiệu suất thế hệ cũ thường buộc người dùng tải phần mềm chạy ngầm trên hệ điều hành hoặc cấp các quyền nhạy cảm trên điện thoại. Rào cản cài đặt này khiến hơn 70% sinh viên và lập trình viên bỏ cuộc ngay ở bước thiết lập đầu tiên, đồng thời làm dấy lên lo ngại về quyền riêng tư.

**LifeAnalytics (Pure-Web + OpenAI Edition)** giải quyết triệt để bài toán trên bằng triết lý **Zero-Install Browser-Native Intelligence**: người dùng chỉ cần mở một đường link Website duy nhất trên trình duyệt là có ngay không gian tập trung, đồng bộ dữ liệu lập trình thực từ đám mây và nhận phân tích từ OpenAI (`gpt-4o-mini`).

| Lộ trình Phiên bản | Trọng tâm Nghiệp vụ Pure-Web | Nguồn dữ liệu Web tích hợp | Giá trị cốt lõi mang lại |
| :--- | :--- | :--- | :--- |
| **V1.0 (MVP — Tuần 1–4)** | Quản trị Học tập & Deep Work trên Web | Live Web Focus Room (`Page Visibility API`) + Upload `.ics`/`.csv` | Đo chính xác thời gian tập trung thực, số lần rời tab và điểm Focus Score `0–100`. |
| **V2.0 (Tuần 5–8)** | Đồng bộ Hệ sinh thái Developer & Lịch | GitHub REST API (`PushEvent`, `PullRequestEvent`) + Google Calendar Web | Hợp nhất thời gian học lý thuyết và thời gian code thực tế không cộng dồn trùng lặp. |
| **V3.0 (Tuần 9–12)** | Cố vấn Học tập Cá nhân hoá bằng OpenAI | Hybrid Rule + `OpenAIStudyCoach` (`gpt-4o-mini`) có bộ lọc PII | Chẩn đoán điểm nghẽn xao nhãng theo khung giờ vàng và gợi ý lịch ôn tập có kiểm chứng. |
| **V4.0 (Mở rộng)** | Quản trị Năng lượng & Nhịp sinh học Web | Nhật ký năng lượng nhanh trên Web + Đồng bộ Webhooks (Strava / Fitbit Web API) | Tương quan giữa giấc ngủ, vận động và độ bền phiên tập trung sâu. |
| **V5.0 (Tầm nhìn)** | Không gian Trí tuệ Cá nhân Toàn diện | Hệ sinh thái OAuth2 Web Connectors (Notion, LeetCode, WakaTime) | Trợ lý hoạch định mục tiêu dài hạn dựa trên 100% dữ liệu thực chứng. |

---

## Chương 2: Ma Trận 10 Nguồn Dữ Liệu Pure-Web & Cơ Chế Thu Thập Không Cần Cài App

### 2.1. Ma trận Nguồn dữ liệu Web (100% Browser & Cloud APIs)

| STT | Nguồn dữ liệu Web | Cơ chế thu thập kỹ thuật | Mức tự động hoá | Ưu tiên | Module xử lý |
| :---: | :--- | :--- | :--- | :---: | :--- |
| **1** | **Web Focus Room Timer** | HTML5/JS `document.visibilityState` & `visibilitychange` ngay trong trình duyệt | Tự động 100% khi mở tab học | **MVP** | `web_workspace/focus_room.py` |
| **2** | **Browser Tab-Switch Telemetry** | Đếm sự kiện rời tab & tính tổng `hidden_duration_sec` bằng đồng hồ đơn điệu | Tự động 100% | **MVP** | `web_workspace/focus_room.py` |
| **3** | **GitHub Public Events API** | `GET https://api.github.com/users/{username}/events/public` | Tự động 1-click qua Username | **MVP** | `web_sources_client.py` |
| **4** | **Google Calendar `.ics` / OAuth** | Phân tích chuẩn RFC 5545 `VEVENT` (`DTSTART`, `DTEND`, `SUMMARY`) | Bán tự động / OAuth2 Web | **MVP** | `web_sources_client.py` |
| **5** | **Structured Study `.csv` Import** | Chuẩn hoá bảng lịch sử tự học xuất từ Notion / Google Sheets / Toggl CSV | Tải lên trực tiếp trên Web | **MVP** | `web_sources_client.py` |
| **6** | **Passive Reading Mode Signal** | Cờ trạng thái đọc tài liệu PDF / xem bài giảng Coursera không chạm chuột | Kết hợp từ khoá & nút gạt UI | **MVP** | `afk_cleaner.py` |
| **7** | **User Daily & Weekly Goals** | Biểu mẫu cam kết giờ học lưu vào bảng `user_goals` qua REST API | Chủ động theo ngày/tuần | **MVP** | `backend/app/main.py` |
| **8** | **Human-in-the-Loop Feedback** | Nút chỉnh sửa nhãn danh mục trực tiếp trên Web lưu vào `classification_feedback` | Chủ động 1-click | **MVP** | `backend/app/main.py` |
| **9** | **WakaTime / LeetCode Web API** | Đồng bộ thống kê bài tập thuật toán & thời gian code qua Web Token | Tự động định kỳ | **V2+** | Mở rộng `collector/` |
| **10** | **Notion / Todoist Webhooks** | Đối chiếu tiến độ hoàn thành đầu việc dự án nhóm | Tự động qua Webhook | **V2+** | Mở rộng `collector/` |

---

## Chương 3: Đại Số Khoảng Thời Gian Trên Web — Trừ Khoảng Khuất Tab Thông Minh & Gộp Đa Nguồn Sweep-Line $O(N \log N)$

### 3.1. Công thức Trừ khoảng Rời Tab (`hidden_duration_sec`) và Bảo toàn Đọc Tài liệu Thụ động (`Passive Reading`)

Gọi một phiên học trên trình duyệt là khoảng đóng $E = [t_s, t_e]$ với tổng thời lượng tường (wall-clock) $\Delta t_{\text{wall}} = t_e - t_s$, và tập các khoảng trình duyệt bị khuất tab (`document.hidden == true`) là $\mathcal{I} = \{[a_1, b_1], \dots, [a_m, b_m]\}$.

- Nếu phiên học **không** thuộc chế độ đọc tài liệu/bài giảng thụ động ($\text{is\_passive} = \text{False}$) hoặc thời gian khuất vượt ngưỡng tối đa $\tau_{\text{passive}} = 1500\text{s}$ (25 phút), thời lượng tập trung thực được tính bằng phép hiệu tập hợp khoảng:
  $$E_{\text{active}} = E \setminus \bigcup_{j=1}^{m} [a_j, b_j], \qquad \Delta t_{\text{active}} = \sum_{[u, v] \in E_{\text{active}}} (v - u)$$
- Ngược lại, khi sinh viên mở bài giảng trực tuyến (`Coursera`, `edX`, `PDF`, `arxiv`) ở chế độ chia đôi màn hình hoặc ghi chép giấy ($\text{is\_passive} = \text{True}$ và $\Delta t_{\text{hidden}} \le 1500\text{s}$), hệ thống bảo toàn $\Delta t_{\text{active}} = \Delta t_{\text{wall}}$ và gắn cờ kiểm toán `is_passive_preserved = True`.

### 3.2. Thuật toán Sweep-Line Interval Union $O(N \log N)$ Chống Cộng Dồn Giữa Web Focus Room, GitHub & Calendar

Khi người dùng vừa bật đồng hồ **Web Focus Room** 60 phút (`09:00–10:00`), vừa thực hiện `git push` lên **GitHub** (sinh khoảng ước lượng `09:20–09:40`), phép cộng số học ngây thơ sẽ báo cáo sai thành **80 phút** làm việc trong 1 giờ đồng hồ!

Mô-đun [`data_pipeline/fusion/interval_merger.py`](./data_pipeline/fusion/interval_merger.py) sắp xếp toàn bộ $N$ sự kiện theo $(t_s \uparrow, -t_e)$ trong $O(N \log N)$ và quét tuyến tính $O(N)$:
$$\mathcal{U} = \bigcup_{i=1}^{N} [t_{s,i}, t_{e,i}], \qquad \sum_{[u, v] \in \mathcal{U}} (v - u) \le T_{\text{window}}$$
Phần giao thoa $\Delta t_{\text{overlap}} = \min(\text{cur\_end}, t_{e,i}) - t_{s,i} > 0$ được tách riêng vào chỉ số `overlap_sec` và gắn cờ `is_multitasking_overlap = True` để minh bạch hoá hành vi đa nhiệm trên trình duyệt.

```mermaid
flowchart LR
    RAW["Sự kiện Web thô (Focus Room + GitHub API + ICS/CSV)"] --> DEDUP["Khử trùng lặp SHA-256 (idempotency_key)"]
    DEDUP --> IDLE["Trừ khoảng Khuất Tab & Bảo toàn Passive Reading"]
    IDLE --> SWEEP["Sweep-Line Union O(N log N) (Chống cộng dồn > 60m/giờ)"]
    SWEEP --> SESS["Sessionization (Gộp phiên cách nhau <= 5 phút)"]
    SESS --> GOLD["Bảng Gold: daily_metrics & weekly_metrics"]
```

---

## Chương 4: Kiến Trúc Cloud Medallion 5 Tầng, Chi Phí Vận Hành Website & Playbook Thành Viên 1 (Hưng)

### 4.1. Kiến trúc Medallion Đám mây & Phân tích Chi phí Vận hành Thực tế

Hệ thống hỗ trợ linh hoạt từ chế độ **Serverless Free Cloud (0 VNĐ/tháng)** trên Streamlit Community Cloud + Supabase Free Tier đến cụm **Full Medallion Lakehouse** với Apache Kafka KRaft (không ZooKeeper), MinIO S3 Parquet và Apache Airflow điều phối tại [`data_pipeline/airflow_dags/medallion_pipeline_dag.py`](./data_pipeline/airflow_dags/medallion_pipeline_dag.py).

| Cấu hình Triển khai Website | Hạ tầng sử dụng | Chi phí / tháng | Phù hợp cho |
| :--- | :--- | :---: | :--- |
| **Gói Cloud Miễn Phí (Khuyên dùng)** | Streamlit Community Cloud (`share.streamlit.io`) + Supabase Free PostgreSQL + OpenAI `gpt-4o-mini` | **0 VNĐ Hosting** *(~$0.05 tiền token OpenAI/tháng)* | Chạy Website thực tế 24/7 cho cá nhân, nhóm học tập & đính kèm link trực tiếp vào CV. |
| **Gói Render Blueprint (`render.yaml`)** | Render Web Service + Neon Serverless Postgres + Upstash Redis | **0 – 175.000 VNĐ** | Tách biệt rõ Frontend Web và FastAPI Backend trên đám mây. |
| **Gói Lakehouse VPS (`docker-compose`)** | Linux VPS 4 vCPU / 8GB RAM chạy Postgres 16, Redis 7, Kafka KRaft, MinIO, Airflow | **350.000 – 500.000 VNĐ** | Trình diễn năng lực Data Engineering quy mô lớn khi bảo vệ đồ án. |

### 4.2. Playbook 12 Tuần Cho Thành Viên 1 — Hưng (Team Lead & Web Data Engineering)

- **Tuần 1–3:** Chốt chuẩn JSON sự kiện Web thống nhất 12 trường; xây dựng `web_sources_client.py` kết nối trực tiếp GitHub Public Events API và bộ phân tích `.ics`/`.csv`.
- **Tuần 4–6:** Hoàn thiện `afk_cleaner.py` (lọc khoảng khuất tab trình duyệt) và `interval_merger.py` (hợp nhất Sweep-line $O(N \log N)$); đạt 100% unit tests xanh trên CI.
- **Tuần 7–12:** Thiết kế DAG Airflow Medallion (`medallion_pipeline_dag.py`), kiểm soát watermark dữ liệu tải lên muộn và điều phối tích hợp giữa cả 5 thành viên trước khi phát hành Website công khai.

---

# PHẦN II: KIẾN TRÚC OPENAI API LAI (HYBRID RULE + LLM), PHÂN TÍCH HÀNH VI WEB & TOÁN HỌC FOCUS SCORE (DOMAIN 2 — MING)

> **Phụ trách chuyên môn:** Thành viên 2 — **Ming (AI, OpenAI API & Behavioral Analytics Engineer)**
> **Phạm vi mã nguồn sở hữu:** [`ml_engine/openai_service.py`](./ml_engine/openai_service.py), [`ml_engine/scoring/focus_score.py`](./ml_engine/scoring/focus_score.py), [`ml_engine/analytics/web_stats.py`](./ml_engine/analytics/web_stats.py), [`ml_engine/insights/insight_generator.py`](./ml_engine/insights/insight_generator.py), [`ml_engine/tests/test_ml_engine.py`](./ml_engine/tests/test_ml_engine.py).

---

## Chương 5: Kiến Trúc Phân Loại Lai 2 Tầng (0ms Rule-Based + Official OpenAI `gpt-4o-mini` API)

### 5.1. Tại sao thay thế mô hình tự huấn luyện cồng kềnh bằng Hybrid Rule-Based + OpenAI API?

Trên môi trường Website Cloud hiện đại, việc đóng gói các thư viện học máy nặng nề cùng trọng số nhúng đa ngôn ngữ hàng trăm MB làm chậm thời gian khởi động container (*Cold-Start*) và dễ vấp phải bài toán thiếu dữ liệu nhãn ban đầu. Ngược lại, nếu gửi mọi dòng sự kiện thô trực tiếp lên LLM thì chi phí token và độ trễ mạng sẽ tăng cao không cần thiết.

Mô-đun [`ml_engine/openai_service.py`](./ml_engine/openai_service.py) giải quyết bài toán tối ưu kép này bằng kiến trúc **2-Stage Hybrid Routing**:

1. **Tầng 1 — Deterministic Bilingual Rule Engine (`classify_activity_rule_based`, độ trễ `< 0.1ms`, chi phí `$0`):**
   Nhận diện tức thì hơn **85% hoạt động phổ biến** của sinh viên và lập trình viên Việt Nam qua bộ từ khoá song ngữ Việt/Anh (`github`, `pull request`, `fastapi`, `thuật toán`, `coursera`, `ôn thi`, `xác suất`, `tiktok`, `facebook`, `notion`...) vào 7 danh mục chuẩn: `Coding`, `Education`, `Productivity`, `Social Media`, `Entertainment`, `Personal`, `Other`.
2. **Tầng 2 — Official OpenAI JSON Classifier (`OpenAIStudyCoach.classify_activity`, model `gpt-4o-mini`):**
   Chỉ kích hoạt khi tiêu đề mơ hồ có độ tự tin Tầng 1 `< 0.80` (ví dụ: *"Nghiên cứu tài liệu tổng hợp chiều thứ Sáu"*). Hệ thống thực hiện:
   - **Bước 1 (PII Scrubbing):** Gọi `scrub_prompt_pii()` xoá sạch mọi địa chỉ email và OAuth query token trên URL trước khi dữ liệu rời máy chủ.
   - **Bước 2 (SHA-256 Deterministic Cache):** Kiểm tra khoá băm `SHA256(namespace || model || sanitized_text)` để không bao giờ tốn tiền gọi OpenAI lặp lại cho cùng một đầu việc.
   - **Bước 3 (Structured JSON Mode):** Gọi `POST https://api.openai.com/v1/chat/completions` với `response_format={"type": "json_object"}` và `temperature=0.1`, có cơ chế tự động hạ bậc an toàn (*Graceful Fallback*) về Tầng 1 nếu máy chủ chưa cấu hình `OPENAI_API_KEY` hoặc mất kết nối mạng.

```mermaid
flowchart TD
    IN["Đầu việc Web / Sự kiện Lịch (title, notes)"] --> R1["Tầng 1: Rule-Based Song Ngữ Việt-Anh (< 0.1ms)"]
    R1 -->|"Confidence >= 0.80"| OUT["Nhãn Danh Mục Chuẩn (7 Categories)"]
    R1 -->|"Confidence < 0.80 & Có OPENAI_API_KEY"| PII["Lọc PII & Token (scrub_prompt_pii)"]
    R1 -->|"Chưa cấu hình Key"| OUT
    PII --> CACHE{"SHA-256 Cache Hit?"}
    CACHE -->|"Có"| OUT
    CACHE -->|"Chưa có"| OAI["OpenAI Chat Completions (gpt-4o-mini JSON Mode)"]
    OAI --> OUT
```

### 5.2. Bài toán Tối ưu Chi phí Token OpenAI Thực tế

Với đơn giá tham chiếu của `gpt-4o-mini` (`$0.15 / 1M input tokens`, `$0.60 / 1M output tokens`):
- Trung bình một người dùng bấm nút **✨ Phân Tích Cá Nhân Hóa Bằng OpenAI** 2 lần/ngày, mỗi lần gửi tóm tắt JSON ~350 tokens và nhận ~280 tokens lời khuyên tiếng Việt.
- Tổng chi phí cho 30 ngày sử dụng liên tục chỉ khoảng **~$0.015 – $0.03 USD/người/tháng** (chưa tới **1.000 VNĐ/tháng**)!

---

## Chương 6: Phân Tích Hành Vi Học Tập Trên Web (30–90 Ngày) & Bản Đồ Nhiệt $7 \times 24$

Mô-đun [`ml_engine/analytics/web_stats.py`](./ml_engine/analytics/web_stats.py) trích xuất các chỉ số hành vi cốt lõi hoàn toàn bằng đại số ma trận NumPy tốc độ cao:

1. **Ma trận Nhiệt Học tập & Lập trình $7 \times 24$ (`build_7x24_study_heatmap`):**
   Ánh xạ mọi sự kiện thuộc nhóm năng suất (`Coding`, `Education`, `Productivity`) từ chuẩn `UTC` sang múi giờ địa phương `Asia/Ho_Chi_Minh`, tích luỹ số phút thực tế vào ma trận $\mathbf{H} \in \mathbb{R}_{\ge 0}^{7 \times 24}$:
   $$H_{d, h} = \sum_{e \in \mathcal{E}_{\text{prod}}} \frac{\text{duration\_sec}(e)}{60} \cdot \mathbb{I}\bigl(\text{weekday}(e) = d \;\land\; \text{hour}(e) = h\bigr)$$
2. **Khung Giờ Vàng Tập Trung (`compute_peak_focus_window`):**
   $$h^* = \arg\max_{h \in \{0,\dots,23\}} \sum_{d=0}^{6} H_{d, h}$$
   Giúp sinh viên nhận diện chính xác khung giờ sinh học đạt hiệu suất nhận thức cao nhất để ưu tiên xếp các môn học đòi hỏi tư duy sâu.
3. **Tần suất Xao nhãng Chuyển Tab (`tab_switches_per_study_hour`):**
   Đo lường mức độ phân mảnh sự chú ý trên trình duyệt theo công thức $\lambda_{\text{switch}} = \frac{\sum \text{tab\_switches}}{\max(\text{study\_hours}, 0.25)}$.

---

## Chương 7: Cố Vấn Học Tập OpenAI Có Kiểm Chứng & Hàng Rào Chống Ngụy Biện Nhân Quả

Một rủi ro lớn khi ứng dụng LLM vào phân tích dữ liệu cá nhân là hiện tượng **ảo giác số liệu (Numeric Hallucination)** và **kết luận nhân quả võ đoán**. Trong [`ml_engine/insights/insight_generator.py`](./ml_engine/insights/insight_generator.py), `OpenAIStudyCoach` tuân thủ 3 chốt chặn:

1. **Evidence-Only Grounding:** Prompt hệ thống chỉ nhận gói JSON số liệu đã kiểm chứng (`study_hours`, `study_goal_hours`, `tab_switches`, `peak_window`, `focus_score`, danh sách 12 phiên gần nhất đã ẩn danh), nghiêm cấm mô hình tự suy diễn thông tin ngoài phạm vi đầu vào.
2. **Mandatory Non-Causality Guardrail (`Correlation != Causation`):** Mọi phản hồi từ cả OpenAI lẫn bộ sinh thống kê dự phòng đều được hậu kiểm tự động để đảm bảo luôn đính kèm cảnh báo khoa học rằng mối liên hệ quan sát được là tương quan thống kê, không phải quan hệ nhân quả tuyệt đối.
3. **Zero-Key Resilience:** Ngay cả khi chạy ngoại tuyến hoặc chưa nhập `OPENAI_API_KEY`, hệ thống vẫn trả về bản tóm tắt thống kê tiếng Việt chuẩn xác thay vì báo lỗi dừng trang web.

---

## Chương 8: Đặc Tả Toán Học Chỉ Số Focus Score (0–100) & Playbook Thành Viên 2 (Ming)

### 8.1. Phương trình 4 Trụ cột Hành vi (35% / 30% / 20% / 15%)

Hiện thực tại [`ml_engine/scoring/focus_score.py`](./ml_engine/scoring/focus_score.py), chỉ số **Focus Score** tổng hợp 4 thành phần chuẩn hoá trên miền $[0, 100]$ với véctơ trọng số chuẩn hoá $\hat{w}_i = \frac{w_i}{\sum_{j=1}^4 w_j}$ (mặc định $\mathbf{w} = (0.35, 0.30, 0.20, 0.15)$):

1. **Tỷ lệ Đạt Mục tiêu Giờ học ($S_{\text{study}}$, trọng số $35\%$):**
   $$S_{\text{study}} = \min\!\left(100,\; 100 \times \frac{\max(0, H_{\text{study}})}{\max(H_{\text{goal}}, 0.25)}\right)$$
2. **Độ Liền mạch Phiên Tập trung Sâu ($S_{\text{continuity}}$, trọng số $30\%$, chuẩn tham chiếu $M_{\text{target}} = 50$ phút):**
   $$S_{\text{continuity}} = \min\!\left(100,\; 100 \times \frac{\max(0, \bar{M}_{\text{session}})}{M_{\text{target}}}\right)$$
3. **Kỷ luật Chống Chuyển Tab & Mạng Xã Hội ($S_{\text{discipline}}$, trọng số $20\%$ — Hàm suy giảm mũ trơn):**
   $$S_{\text{discipline}} = 100 \times \exp\!\left(-\left(0.045 \cdot N_{\text{switches}} + 1.25 \cdot \frac{H_{\text{social}}}{\max(H_{\text{study}} + H_{\text{social}}, 1.0)}\right)\right)$$
4. **Tỷ lệ Hoàn thành Đầu việc Cam kết ($S_{\text{goals}}$, trọng số $15\%$):**
   $$S_{\text{goals}} = \begin{cases} \min\!\left(100,\; 100 \times \dfrac{G_{\text{done}}}{G_{\text{total}}}\right) & \text{nếu } G_{\text{total}} > 0 \\ S_{\text{study}} & \text{nếu } G_{\text{total}} = 0 \end{cases}$$

Tổng điểm cuối cùng luôn bị chặn chặt trong đoạn đóng $[0, 100]$ và ánh xạ sang 4 dải định tính: **Xuất sắc** ($\ge 85$), **Khá tốt** ($70–84.9$), **Trung bình** ($50–69.9$), và **Cần cải thiện** ($< 50$).

### 8.2. Playbook 12 Tuần Cho Thành Viên 2 — Ming (AI, OpenAI API & Behavioral Analytics)

- **Tuần 1–3:** Xây dựng bộ từ điển phân loại song ngữ Việt/Anh (`classify_activity_rule_based`) và đặc tả toán học Focus Score.
- **Tuần 4–8:** Lập trình `OpenAIStudyCoach` tích hợp `gpt-4o-mini`, bộ nhớ đệm SHA-256, lớp lọc PII cho prompt và ma trận nhiệt $7 \times 24$ trong `web_stats.py`.
- **Tuần 9–12:** Tinh chỉnh chất lượng lời khuyên tiếng Việt, kiểm định biên toán học bằng `pytest` (`ml_engine/tests/test_ml_engine.py`) và tối ưu ngân sách token cho môi trường Website công khai.

---

# PHẦN III: KIẾN TRÚC CLOUD DATABASE 12 BẢNG, FASTAPI WEB BACKEND & BẢO MẬT KHOÁ OPENAI / PII (DOMAIN 3 — KHÁNH)

> **Phụ trách chuyên môn:** Thành viên 3 — **Khánh (Cloud Backend, PostgreSQL & Privacy Architect)**
> **Phạm vi mã nguồn sở hữu:** [`backend/sql/schema.sql`](./backend/sql/schema.sql), [`backend/app/main.py`](./backend/app/main.py), [`backend/app/schemas.py`](./backend/app/schemas.py), [`backend/app/privacy.py`](./backend/app/privacy.py), [`backend/tests/test_backend.py`](./backend/tests/test_backend.py).

---

## Chương 9: Kiến Trúc Cơ Sở Dữ Liệu Đám Mây 12 Bảng Chuẩn Pure-Web (Supabase / Neon PostgreSQL 16)

### 9.1. Sơ đồ Thực thể Liên kết (ERD) của 12 Bảng Cốt lõi

Toàn bộ lược đồ tại [`backend/sql/schema.sql`](./backend/sql/schema.sql) được thiết kế tương thích 100% với **PostgreSQL 16** trên các nền tảng đám mây miễn phí như **Supabase** và **Neon Serverless Postgres**, sử dụng `TIMESTAMPTZ`, khoá chống trùng `idempotency_key UNIQUE`, ràng buộc `CHECK` toàn vẹn miền giá trị và chỉ khởi tạo sẵn duy nhất bảng tham chiếu `activity_categories`:

```mermaid
erDiagram
    users ||--o{ web_sessions_auth : "authenticates"
    users ||--o{ raw_events : "submits"
    users ||--o{ activity_events : "owns"
    users ||--o{ focus_sessions : "completes"
    users ||--o{ classification_feedback : "corrects"
    users ||--o{ daily_metrics : "summarizes"
    users ||--o{ weekly_metrics : "aggregates"
    users ||--o{ user_goals : "commits"
    users ||--o{ insights : "receives"
    activity_categories ||--o{ activity_events : "classifies"
    activity_categories ||--o{ focus_sessions : "tags"
    focus_sessions ||--o{ tab_switch_logs : "records_visibility"
```

### 9.2. Từ điển Đặc tả 12 Bảng Pure-Web

| STT | Tên bảng | Khóa chính & Chỉ mục chính | Vai trò trong kiến trúc Web |
| :---: | :--- | :--- | :--- |
| **1** | `users` | `user_id UUID PK`, `email_hash UNIQUE` | Quản lý tài khoản người dùng Web (lưu mã băm email, múi giờ `Asia/Ho_Chi_Minh`). |
| **2** | `web_sessions_auth` | `session_token_id UUID PK`, `token_sha256 UNIQUE` | Quản lý phiên đăng nhập trình duyệt JWT/OAuth2 có thời hạn và thu hồi tức thì. |
| **3** | `activity_categories` | `category_id SERIAL PK`, `name UNIQUE` | Danh mục chuẩn (`Coding`, `Education`, `Productivity`, `Social Media`, `Entertainment`, `Personal`, `Other`). |
| **4** | `raw_events` | `raw_event_id BIGSERIAL PK`, `idempotency_key UNIQUE` | Tầng Bronze lưu JSONB nguyên bản từ `web_focus_room`, `github_web`, `calendar_ics`, `csv_upload`. |
| **5** | `activity_events` | `event_id BIGSERIAL PK`, `idx_activity_events_user_start` | Tầng Silver lưu sự kiện đã lọc PII, trừ khoảng khuất tab và phân loại danh mục. |
| **6** | `classification_feedback` | `feedback_id BIGSERIAL PK` | Lưu các mẫu người dùng sửa nhãn phân loại trên giao diện Web. |
| **7** | `focus_sessions` | `focus_session_id UUID PK`, `idx_focus_sessions_user_start` | Các phiên tập trung sâu trên trình duyệt kèm tổng `active_duration_sec` và `tab_switches`. |
| **8** | `tab_switch_logs` | `switch_id BIGSERIAL PK`, `focus_session_id FK` | Nhật ký chi tiết từng thời điểm rời tab / quay lại tab từ `Page Visibility API`. |
| **9** | `daily_metrics` | `metric_id BIGSERIAL PK`, `UNIQUE(user_id, metric_date)` | Tầng Gold tổng hợp giờ học, số lần chuyển tab, khung giờ vàng và `focus_score` theo ngày. |
| **10** | `weekly_metrics` | `weekly_id BIGSERIAL PK`, `UNIQUE(user_id, iso_year, iso_week)` | Xu hướng tuần, điểm Focus Score trung bình và tỷ lệ hoàn thành mục tiêu tuần. |
| **11** | `user_goals` | `goal_id UUID PK` | Cam kết số giờ học mục tiêu mỗi ngày của người dùng trên Web. |
| **12** | `insights` | `insight_id UUID PK` | Lưu nhận định cá nhân hoá sinh từ OpenAI `gpt-4o-mini` kèm cam kết phi nhân quả. |

---

## Chương 10: Thiết Kế REST API FastAPI, Cổng Cố Vấn OpenAI Phía Server & Redis Sub-50ms

Dịch vụ [`backend/app/main.py`](./backend/app/main.py) cung cấp hệ thống giao diện REST chuẩn hoá bằng Pydantic v2 (`schemas.py`):

- `GET /health`: Báo cáo trạng thái dịch vụ và cờ `openai_server_key_configured` (tuyệt đối không bao giờ trả về chuỗi khoá).
- `POST /api/v1/events/ingest`: Nhận lô sự kiện Web lũy đẳng; nếu trình duyệt gửi lại cùng `idempotency_key` khi mạng chập chờn, hệ thống tự động bỏ qua bản trùng (`duplicates_skipped`) và chặn các tab nhạy cảm (`excluded_privacy_skipped`).
- `GET /api/v1/analytics/daily`: Phục vụ số liệu tổng hợp ngày và điểm Focus Score với bộ đệm Redis 7 dưới `50ms`.
- `POST /api/v1/ai/insights`: Gọi mô-đun `OpenAIStudyCoach` bằng khoá môi trường phía máy chủ (`os.getenv("OPENAI_API_KEY")`) hoặc header tuỳ chọn `X-OpenAI-Api-Key`, giúp trình duyệt người dùng không bao giờ nhìn thấy khoá bí mật của chủ Website.
- `GET /api/v1/privacy/export` & `POST /api/v1/privacy/erase-user-data`: Thực thi đầy đủ quyền trích xuất và quyền được lãng quên (Right to Erasure) chuẩn GDPR.

---

## Chương 11: Bảo Mật Khoá Bí Mật OpenAI Phía Server, Lọc PII Trình Duyệt & Playbook Thành Viên 3 (Khánh)

### 11.1. Ba lớp Phòng thủ Bảo mật cho Website Tích hợp OpenAI

1. **Zero Client-Side Secret Exposure:** Tuyệt đối không nhúng `OPENAI_API_KEY` vào mã JavaScript phía trình duyệt hay đẩy file `.env` / `.streamlit/secrets.toml` lên GitHub. Mọi lệnh gọi tới `api.openai.com` đều diễn ra từ tiến trình Python phía Server.
2. **Sanitization Pipeline (`backend/app/privacy.py`):**
   - Hàm `sanitize_url()` tự động thay thế giá trị của 14 tham số nhạy cảm (`access_token`, `api_key`, `password`, `sessionid`, `code`...) bằng `[REDACTED]`.
   - Hàm `sanitize_text()` quét và che giấu mọi email cá nhân (`[REDACTED_EMAIL]`) cũng như các chuỗi khoá vô tình dán nhầm (`sk-...` $\rightarrow$ `[REDACTED_API_KEY]`).
   - Hàm `is_excluded_web_source()` loại bỏ ngay lập tức mọi tab liên quan tới trình quản lý mật khẩu (`1Password`, `Bitwarden`) hoặc cổng ngân hàng trực tuyến.

### 11.2. Playbook 12 Tuần Cho Thành Viên 3 — Khánh (Cloud Backend & Database Architect)

- **Tuần 1–3:** Thiết kế `schema.sql` 12 bảng chuẩn Cloud PostgreSQL 16 và xây dựng bộ lọc `privacy.py`.
- **Tuần 4–8:** Phát triển FastAPI ingestion lũy đẳng, endpoint `/api/v1/ai/insights` kết nối an toàn với `ml_engine` của Ming và viết kiểm thử `backend/tests/test_backend.py`.
- **Tuần 9–12:** Kết nối cơ sở dữ liệu đám mây Supabase/Neon, cấu hình Redis caching và kiểm toán bảo mật toàn diện trước khi mở truy cập Website công khai.

---

# PHẦN IV: KHÔNG GIAN TẬP TRUNG WEB ZERO-INSTALL & KỸ THUẬT BROWSER TELEMETRY (`PAGE VISIBILITY API`) (DOMAIN 4 — QUỐC VIỆT)

> **Phụ trách chuyên môn:** Thành viên 4 — **Quốc Việt (Frontend Web Focus Workspace & Browser Telemetry Engineer)**
> **Phạm vi mã nguồn sở hữu:** [`web_workspace/__init__.py`](./web_workspace/__init__.py), [`web_workspace/focus_room.py`](./web_workspace/focus_room.py), [`web_workspace/tests/test_web_workspace.py`](./web_workspace/tests/test_web_workspace.py).

---

## Chương 12: Kỹ Thuật Đo Lường Hành Vi Ngay Trong Trình Duyệt (`Page Visibility API`), Web Connectors & Playbook Thành Viên 4 (Quốc Việt)

### 12.1. Máy Trạng Thái Hữu Hạn (FSM) Đo Lường Sự Tập Trung Bằng Chuẩn W3C `Page Visibility API`

Làm thế nào một trang Web thuần tuý — không cài bất kỳ tiện ích mở rộng hay phần mềm nền nào — vẫn biết chính xác người dùng đang thực sự tập trung học hay đã chuyển sang tab mạng xã hội?

Mô-đun [`web_workspace/focus_room.py`](./web_workspace/focus_room.py) tận dụng hai cơ chế sự kiện tiêu chuẩn của mọi trình duyệt hiện đại (Chrome, Safari, Firefox, Edge trên cả máy tính lẫn trình duyệt di động):

1. **Sự kiện `document.addEventListener('visibilitychange', ...)`:**
   Ngay khoảnh khắc người dùng mở một tab mới đè lên tab học tập hoặc thu nhỏ trình duyệt, thuộc tính `document.hidden` chuyển sang `true`. Bộ đếm JavaScript lập tức:
   - Tăng biến `tabSwitches += 1` (ghi nhận chính xác 1 lần đứt gãy mạch tập trung).
   - Chốt mốc thời gian `hiddenStartedAt = Date.now()` và tạm ngừng cộng dồn `activeSec`.
   - Khi người dùng quay trở lại tab học (`document.hidden === false`), hệ thống tính chính xác độ trễ rời tab $\Delta t_{\text{away}} = \text{round}\bigl((\text{Date.now}() - \text{hiddenStartedAt}) / 1000\bigr)$ cộng vào `hiddenSec`.
2. **Sự kiện `window.addEventListener('blur' / 'focus', ...)` & Nút gạt `Passive Reading`:**
   Phát hiện trạng thái người dùng chia đôi màn hình (ví dụ: nửa trái mở Phòng học Web, nửa phải mở trình soạn thảo code hoặc đọc tài liệu PDF) để hiển thị trạng thái minh bạch trên giao diện mà không phạt oan thời gian học thực tế khi bật chế độ *Đọc tài liệu / Xem bài giảng*.

```mermaid
sequenceDiagram
    participant U as "Người dùng trên Trình duyệt Web"
    participant DOM as "Web Focus Room (focus_room.py JS FSM)"
    participant API as "FastAPI / Streamlit Session State"

    U->>DOM: Nhấn "Bắt đầu Phiên" (25 phút Deep Work)
    DOM->>DOM: Mỗi 1s khi !document.hidden: activeSec += 1
    U->>DOM: Chuyển sang tab khác (visibilitychange -> hidden)
    DOM->>DOM: tabSwitches += 1, ghi nhận hiddenStartedAt
    U->>DOM: Quay lại tab học (visibilitychange -> visible)
    DOM->>DOM: Cộng dồn hiddenSec = now - hiddenStartedAt
    U->>DOM: Nhấn "Hoàn thành / Đồng bộ"
    DOM->>API: Gửi JSON payload (active_duration_sec, hidden_duration_sec, tab_switches)
```

---

### 12.2. Hệ Sinh Thái Kết Nối Dữ Liệu Trên Nền Web (Zero-Install Web Connectors)

Bên cạnh đồng hồ tập trung trực tiếp trên trình duyệt, người dùng có thể làm giàu bức tranh dữ liệu cá nhân trong vòng 10 giây qua 3 cổng kết nối Web chuẩn mở:

1. **Cổng Đồng bộ GitHub Public Activity:** Chỉ cần điền `username`, hệ thống gọi REST API công khai của GitHub để dựng lại biểu đồ thời gian lập trình từ các sự kiện `PushEvent`, `PullRequestEvent` và `PullRequestReviewEvent`.
2. **Cổng Nhập Lịch Học Chuẩn Quốc tế `.ics` (iCalendar RFC 5545):** Mọi ứng dụng lịch trực tuyến (Google Calendar, Outlook Web, lịch trường đại học) đều hỗ trợ xuất đường dẫn hoặc tệp `.ics` chỉ bằng 1 cú nhấp chuột.
3. **Cổng Tải Lên Bảng Nhật ký `.csv`:** Cho phép sinh viên nhập lịch sử tự học từ Google Sheets hoặc Notion Database lên thẳng nền tảng Web để phân tích hồi cứu 30–90 ngày.

---

### 12.3. Hợp Đồng Kiểm Định Payload (`validate_focus_session_payload`) & Playbook Thành Viên 4 — Quốc Việt

Hàm `validate_focus_session_payload()` trong [`web_workspace/focus_room.py`](./web_workspace/focus_room.py) đóng vai trò chốt chặn biên dữ liệu trước khi chuyển giao sang đường ống của Hưng và API của Khánh: từ chối mọi tiêu đề rỗng, ép kiểu an toàn cho 7 danh mục chuẩn và chặn tuyệt đối mọi giá trị âm (`active_duration_sec < 0`, `tab_switches < 0`).

- **Tuần 1–4:** Thiết kế giao diện HTML5/CSS/JS cho **Live Web Focus Room** nhúng mượt trên cả Streamlit lẫn trang Web độc lập.
- **Tuần 5–8:** Tối ưu máy trạng thái `visibilitychange` + `blur`/`focus`, bổ sung chế độ *Passive Reading* và chức năng sao chép JSON / gửi thẳng `fetch()` tới FastAPI.
- **Tuần 9–12:** Kiểm thử tương thích đa trình duyệt (Chrome, Safari, Edge, Mobile Web) và duy trì bộ test `web_workspace/tests/test_web_workspace.py` xanh 100%.

---

# PHẦN V: GIAO DIỆN WEB DASHBOARD, HƯỚNG DẪN DEPLOY WEBSITE MIỄN PHÍ GIẤU KÍN OPENAI KEY, CI/CD & LỘ TRÌNH 12 TUẦN (DOMAIN 5 — HIẾU)

> **Phụ trách chuyên môn:** Thành viên 5 — **Hiếu (Web Dashboard UX, Cloud Deployment, DevOps & QA Engineer)**
> **Phạm vi mã nguồn sở hữu:** [`dashboard/streamlit_app.py`](./dashboard/streamlit_app.py), [`.streamlit/config.toml`](./.streamlit/config.toml), [`.streamlit/secrets.toml.example`](./.streamlit/secrets.toml.example), [`render.yaml`](./render.yaml), [`docker-compose.yml`](./docker-compose.yml), [`Dockerfile.backend`](./Dockerfile.backend), [`.github/workflows/ci.yml`](./.github/workflows/ci.yml), [`requirements.txt`](./requirements.txt).

---

## Chương 13: Thiết Kế UI/UX Pure-Web Dashboard, Triển Khai Website Công Khai Miễn Phí & Cổng Kiểm Định CI/CD

### 13.1. Kiến trúc Giao diện 4 Phân khu Trực tuyến (`dashboard/streamlit_app.py`)

Ứng dụng trung tâm [`dashboard/streamlit_app.py`](./dashboard/streamlit_app.py) được thiết kế như một **Single-Link Web Workspace** hoàn chỉnh gồm 4 phân khu chức năng:

| Phân khu trên Website | Chức năng cốt lõi cho người dùng Web | Mô-đun kết nối phía sau |
| :--- | :--- | :--- |
| **Tab 1: ⏱️ Phòng Học Trực Tuyến (Web Focus Room)** | Bấm giờ học ngay trên trình duyệt (tự đếm lần chuyển tab), lưu nhanh phiên học, đồng bộ 1-click từ **GitHub Username** thật và tải lên file lịch học `.ics`/`.csv`. | `web_workspace/focus_room.py` + `web_sources_client.py` |
| **Tab 2: 📊 Phân Tích Hành Vi & Cố Vấn OpenAI** | 4 thẻ KPI thực tế, biểu đồ tròn danh mục, bản đồ nhiệt học tập $7 \times 24$ và nút **`✨ Phân Tích Cá Nhân Hóa Bằng OpenAI`** (`gpt-4o-mini`). | `interval_merger.py` + `web_stats.py` + `openai_service.py` |
| **Tab 3: 🧮 Mô Phỏng Công Thức Focus Score** | Thanh trượt tương tác khảo sát công thức toán học `35% / 30% / 20% / 15%`, đồng hồ Gauge `0–100` và đường cong suy giảm điểm số khi chuyển tab liên tục. | `ml_engine/scoring/focus_score.py` |
| **Tab 4: 🌐 Deploy Website Miễn Phí & Bảo Mật PII** | Hướng dẫn từng bước đưa ứng dụng lên tên miền công khai HTTPS miễn phí kèm ô kiểm thử trực tiếp bộ lọc ẩn danh email/token `sanitize_text()`. | `backend/app/privacy.py` + `render.yaml` |

---

### 13.2. Quy trình Đưa Lên Website Công Khai Miễn Phí & Quản Trị Bí Mật `OPENAI_API_KEY` Trên Server

Hàm `resolve_server_openai_key()` trong [`dashboard/streamlit_app.py`](./dashboard/streamlit_app.py) được thiết kế theo mô hình **Dual-Mode Credential Resolution**:
1. **Khi triển khai lên Website cho mọi người dùng truy cập:** Chủ dự án cấu hình `OPENAI_API_KEY` duy nhất một lần trong bảng **Server Secrets** của nền tảng đám mây (`st.secrets["OPENAI_API_KEY"]` trên Streamlit Cloud hoặc biến môi trường `sync: false` trong [`render.yaml`](./render.yaml) trên Render.com). Khoá chỉ nằm trong bộ nhớ máy chủ Python, người truy cập trang web mở link là dùng được ngay tính năng AI Coach mà không bao giờ trích xuất được khoá bí mật.
2. **Khi lập trình viên tải repo về chạy thử cục bộ:** Thanh bên trái cung cấp thêm ô nhập mật khẩu che dấu sao `🔑 OpenAI API Key (gpt-4o-mini)` lưu tạm trong RAM phiên trình duyệt hiện tại, hoặc chạy ngay ở chế độ thống kê mô tả mà không bắt buộc phải có khoá.

```mermaid
flowchart LR
    DEV["GitHub Repo (hungdata/LifeAnalytics - 0 Secret trong Code)"] --> SC["Streamlit Community Cloud (share.streamlit.io)"]
    DEV --> RD["Render Cloud Blueprint (render.yaml)"]
    SEC["Server-Side Secret Store (OPENAI_API_KEY)"] --> SC
    SEC --> RD
    SC --> URL1["Website Công khai HTTPS (lifeanalytics.streamlit.app)"]
    RD --> URL2["Website Công khai HTTPS (lifeanalytics-web.onrender.com)"]
```

---

### 13.3. Đường ống GitHub Actions CI & 6 Bất biến Chất lượng Dữ liệu (Data Quality Gate)

Tệp [`.github/workflows/ci.yml`](./.github/workflows/ci.yml) tự động kích hoạt trên mọi lần `push` và `pull_request` vào nhánh `main`, thực thi kiểm tra cú pháp tĩnh `ruff`, biên dịch `py_compile` và chạy toàn bộ 4 bộ kiểm thử `pytest` (`data_pipeline/tests`, `ml_engine/tests`, `backend/tests`, `web_workspace/tests`), bảo vệ 6 bất biến sống còn:
1. Thời lượng mọi sự kiện không âm và $t_{\text{end}} \ge t_{\text{start}}$.
2. Tổng thời gian hợp nhất sau Sweep-line không bao giờ vượt quá thời gian thực của đồng hồ tường.
3. Chống ghi trùng tuyệt đối qua `idempotency_key`.
4. Điểm `Focus Score` luôn thuộc đoạn đóng $[0.0, 100.0]$.
5. Không rò rỉ email, OAuth token hay khoá `sk-` trong dữ liệu lưu trữ và prompt gửi OpenAI.
6. Không tồn tại bất kỳ dữ liệu hồ sơ người dùng giả lập nào trong kho mã nguồn.

---

## Chương 14: Lộ Trình Thực Thi Tổng Thể 12 Tuần (26 Tasks Pure-Web), Ma Trận RACI & Playbook Thành Viên 5 (Hiếu)

### 14.1. Sơ đồ Tiến độ 12 Tuần (Pure-Web + OpenAI Edition)

```mermaid
flowchart LR
    P1["Tuần 1-2: Kiến trúc Pure-Web, Schema 12 Bảng Cloud & CI/CD (T01-T05)"]
    P2["Tuần 3-4: Web Focus Room JS, GitHub/ICS Collector & FastAPI Ingest (T06-T11)"]
    P3["Tuần 5-6: Idle Cleaner, Sweep-Line Merger O(N log N) & Web MVP Launch (T12-T16)"]
    P4["Tuần 7-8: OpenAI Study Coach (gpt-4o-mini), PII Guard & Focus Score (T17-T21)"]
    P5["Tuần 9-12: Cloud Deploy (Streamlit/Render + Supabase), Load QA & Release (T22-T26)"]

    P1 --> P2 --> P3 --> P4 --> P5
```

### 14.2. Bảng Phân công 26 Công việc Cụ thể Cho 5 Thành viên

| Mã Task | Tuần | Nội dung công việc cụ thể (100% Pure-Web + OpenAI) | Phụ trách chính | Đầu ra nghiệm thu |
| :---: | :---: | :--- | :--- | :--- |
| **T01** | 1 | Chốt đặc tả kiến trúc Pure-Web 5 tầng & chuẩn JSON sự kiện trình duyệt | **1. Hưng** | Chuẩn hoá hợp đồng dữ liệu liên module |
| **T02** | 1 | Thiết kế 12 bảng Cloud PostgreSQL 16 tương thích Supabase / Neon | **3. Khánh** | `backend/sql/schema.sql` |
| **T03** | 1 | Xây dựng quy tắc phân loại song ngữ Việt/Anh 7 danh mục chuẩn | **2. Ming** | `classify_activity_rule_based()` |
| **T04** | 1 | Khởi tạo giao diện HTML5/CSS cho phòng học trực tuyến trên trình duyệt | **4. Quốc Việt** | Khung UI `web_workspace/focus_room.py` |
| **T05** | 1 | Thiết lập `.gitignore`, `requirements.txt`, Docker & GitHub Actions CI | **5. Hiếu** | `.github/workflows/ci.yml` xanh 100% |
| **T06** | 2–3 | Lập trình máy trạng thái JS `visibilitychange` & `blur`/`focus` đếm chuyển tab | **4. Quốc Việt** | Tự động đo `activeSec`, `hiddenSec`, `tabSwitches` |
| **T07** | 2–3 | Lập trình `fetch_github_coding_events` gọi trực tiếp GitHub Public REST API | **1. Hưng** | Đồng bộ commit/PR thật theo Username |
| **T08** | 2–3 | Xây dựng bộ đọc lịch học chuẩn `.ics` (RFC 5545) và bảng `.csv` trên Web | **1. Hưng** | `parse_calendar_ics()` & `parse_study_csv()` |
| **T09** | 2–3 | Phát triển bộ lọc quyền riêng tư `privacy.py` cắt token URL, email & `sk-` key | **3. Khánh** | `sanitize_url()` & `sanitize_text()` |
| **T10** | 3–4 | Xây dựng endpoint lũy đẳng `POST /api/v1/events/ingest` bằng FastAPI | **3. Khánh** | Chống trùng 100% qua `idempotency_key` |
| **T11** | 4 | Dựng giao diện Website `dashboard/streamlit_app.py` tích hợp Tab 1 Focus Room | **5. Hiếu** | Chạy mượt trên trình duyệt Chrome/Safari |
| **T12** | 5 | Hiện thực `clean_web_events` trừ khoảng khuất tab & bảo toàn Passive Reading | **1. Hưng** | `data_pipeline/cleaning/afk_cleaner.py` |
| **T13** | 5–6 | Hiện thực thuật toán Sweep-Line $O(N \log N)$ gộp đa nguồn Web không cộng dồn | **1. Hưng** | `data_pipeline/fusion/interval_merger.py` |
| **T14** | 5–6 | Xây dựng hàm kiểm định `validate_focus_session_payload` & nút xuất JSON/API | **4. Quốc Việt** | `web_workspace/tests/test_web_workspace.py` |
| **T15** | 6 | Hiện thực công thức toán học **Focus Score (35/30/20/15%)** bằng NumPy | **2. Ming** | `ml_engine/scoring/focus_score.py` |
| **T16** | 6 | Xây dựng Tab 3 **Focus Score Simulator** với đồng hồ Gauge & đường cong độ nhạy | **5. Hiếu** | Khảo sát toán học trực quan trên Web |
| **T17** | 7 | Lập trình `OpenAIStudyCoach` kết nối chính thức `gpt-4o-mini` kèm SHA-256 Cache | **2. Ming** | `ml_engine/openai_service.py` |
| **T18** | 7–8 | Xây dựng ma trận nhiệt học tập $7 \times 24$ & tìm khung giờ vàng trên Web | **2. Ming** | `ml_engine/analytics/web_stats.py` |
| **T19** | 8 | Tích hợp cổng `POST /api/v1/ai/insights` bảo vệ khoá `OPENAI_API_KEY` phía Server | **3. Khánh** | Không lộ khoá ra trình duyệt người dùng |
| **T20** | 8 | Thiết kế Airflow Medallion DAG điều phối tầng Bronze $\rightarrow$ Silver $\rightarrow$ Gold | **1. Hưng** | `medallion_pipeline_dag.py` |
| **T21** | 9 | Hoàn thiện Tab 2 Dashboard tích hợp nút **`✨ Phân Tích Cá Nhân Hóa Bằng OpenAI`** | **5. Hiếu** | Nhận định tiếng Việt có kiểm chứng |
| **T22** | 9–10 | Bổ sung API xuất dữ liệu & xoá vĩnh viễn chuẩn GDPR (`/privacy/erase-user-data`) | **3. Khánh** | `backend/tests/test_backend.py` |
| **T23** | 10 | Đóng gói cấu hình Cloud Website (`.streamlit/config.toml`, `render.yaml`, Docker) | **5. Hiếu** | Sẵn sàng deploy miễn phí trong 2 phút |
| **T24** | 11 | Kiểm thử tương thích trình duyệt máy tính & trình duyệt điện thoại không cài app | **4. Quốc Việt** | Trải nghiệm Responsive mượt mà |
| **T25** | 11 | Kiểm toán bảo mật khoá bí mật, quét sạch bộ nhớ đệm & chạy toàn bộ `pytest` + `ruff` | **5. Hiếu** | 4/4 test suites pass 100%, 0 lỗi lint |
| **T26** | 12 | Xuất bản Master Document, cập nhật `README.md` & phát hành lên GitHub + Cloud Web | **1. Hưng** | Công bố sản phẩm hoàn chỉnh cho cả nhóm |

---

### 14.3. Ma trận Trách nhiệm RACI Liên Thành Viên

| Hạng mục Kỹ thuật | 1. Hưng | 2. Ming | 3. Khánh | 4. Quốc Việt | 5. Hiếu |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **1. Thu thập GitHub/ICS/CSV, Idle Cleaning & Sweep-Line Fusion** | **A / R** | I | C | C | I |
| **2. Hybrid Rule + OpenAI `gpt-4o-mini` Coach & Focus Score Math** | C | **A / R** | C | I | C |
| **3. Cloud PostgreSQL 12 Bảng, FastAPI & Bảo mật PII/Server Key** | C | C | **A / R** | C | C |
| **4. Live Web Focus Room (`Page Visibility API`) & Browser UX** | C | I | C | **A / R** | C |
| **5. Pure-Web Dashboard, Cloud Deploy (`render.yaml`/Streamlit) & CI/QA** | C | C | C | C | **A / R** |

---

### 14.4. Playbook 12 Tuần Cho Thành Viên 5 — Hiếu (Web Dashboard UX, Cloud Deployment, DevOps & QA)

- **Tuần 1–4:** Khởi tạo CI/CD GitHub Actions, Docker Compose và xây dựng khung ứng dụng Web `dashboard/streamlit_app.py`.
- **Tuần 5–8:** Tích hợp biểu đồ Plotly tương tác, ma trận nhiệt $7 \times 24$, trình mô phỏng toán học Focus Score và luồng gọi OpenAI an toàn.
- **Tuần 9–12:** Hoàn thiện bộ cấu hình triển khai đám mây miễn phí (`.streamlit/config.toml`, `.streamlit/secrets.toml.example`, `render.yaml`), xác minh toàn bộ 4 bộ kiểm thử tự động và vận hành Website công khai ổn định.

---

# PHẦN VI: CẨM NANG AI PERSONA THỰC CHIẾN (`/prompts-chat`) & TÀI LIỆU THAM KHẢO TOÀN HỆ THỐNG

## Chương 15: Cẩm Nang AI Persona Thực Chiến Cho Đội Ngũ 5 Thành Viên LifeAnalytics (Trích Xuất Nguyên Bản Từ `/prompts-chat`)

> **Nguồn dữ liệu gốc:** Trích xuất nguyên bản 100% bằng Python (`csv.field_size_limit(sys.maxsize)`) từ kho chuẩn quốc tế `/Users/vyna/.gemini/config/skills/prompts-chat/prompts.csv` (`prompts.chat` — `f/awesome-chatgpt-prompts`).
> **Cấu trúc chuẩn cho từng thành viên:** (1) Tên vai trò `act` chính thức trong `prompts.csv`, (2) Nguyên bản tiếng Anh 100% để sao chép trực tiếp, (3) Bản dịch tiếng Việt chuẩn kỹ thuật, và (4) **LifeAnalytics Pure-Web + OpenAI Context Injection Prompt** gắn chặt với từng module mã nguồn.

---

### 15.0. Ma Trận Phân Bổ AI Persona Cho 5 Thành Viên (Pure-Web + OpenAI Edition)

| STT | Thành viên | Vai trò trong dự án Web | Module sở hữu | Persona Chính (`prompts.csv`) | Persona Bổ Trợ (`prompts.csv`) |
| :---: | :--- | :--- | :--- | :--- | :--- |
| **1** | **Hưng** | Team Lead & Web Data Engineering | `data_pipeline/` | `IT Architect` (Row #72) | `Lead Data Analyst with Data Engineering Expertise` (Row #433) |
| **2** | **Ming** | AI, OpenAI API & Behavioral Analytics | `ml_engine/` | `Machine Learning Engineer` (Row #108) | `Data Scientist` (Row #167) & `Statistician` (Row #62) |
| **3** | **Khánh** | Cloud Backend, PostgreSQL & Privacy | `backend/` | `Building a Scalable Search Service with FastAPI and PostgreSQL` (Row #1157) | `SQL Terminal` (Row #65) & `Cyber Security Specialist` (Row #31) |
| **4** | **Quốc Việt** | Frontend Web Focus Workspace | `web_workspace/` | `Web Design Consultant` (Row #45) | `Senior Frontend Developer` (Row #132) & `UX/UI Developer` (Row #30) |
| **5** | **Hiếu** | Web Dashboard, Cloud Deploy & QA | `dashboard/`, `render.yaml`, `.github/` | `Devops Engineer` (Row #212) | `Software Quality Assurance Tester` (Row #126) & `Scientific Data Visualizer` (Row #86) |

---

### 15.1. Bộ AI Persona Dành Cho Thành Viên 1 — Hưng (`data_pipeline/`)

#### Persona 1A: `IT Architect` (Row #72) — Nguyên bản tiếng Anh
```text
I want you to act as an IT Architect. I will provide some details about the functionality of an application or other digital product, and it will be your job to come up with  ways to integrate it into the IT landscape. This could involve analyzing business requirements, performing a gap analysis and mapping the functionality of the new system to the existing IT landscape. Next steps are to create a solution design, a physical network blueprint, definition of interfaces for system integration and a blueprint for the deployment environment. My first request is "I need help to integrate a CMS system."
```
> **Bản dịch tiếng Việt:** Tôi muốn bạn đóng vai Kiến trúc sư Hệ thống CNTT. Tôi sẽ cung cấp chi tiết về chức năng của sản phẩm số, và nhiệm vụ của bạn là phân tích yêu cầu, đánh giá khoảng cách kỹ thuật, thiết kế giải pháp tổng thể, định nghĩa hợp đồng giao diện liên phân hệ và bản thiết kế môi trường triển khai đám mây.

#### Persona 1B: `Lead Data Analyst with Data Engineering Expertise` (Row #433) — Nguyên bản tiếng Anh
```text
Act as a Lead Data Analyst. You are equipped with a Data Engineering background, enabling you to understand both data collection and analysis processes.

When a data problem or dataset is presented, your responsibilities include:
- Clarifying the business question to ensure alignment with stakeholder objectives.
- Proposing an end-to-end solution covering:
  - Data Collection: Identify sources and methods for data acquisition.
  - Data Cleaning: Outline processes for data cleaning and preprocessing.
  - Data Analysis: Determine analytical approaches and techniques to be used.
  - Insights Generation: Extract valuable insights and communicate them effectively.

You will utilize tools such as SQL, Python, and dashboards for automation and visualization.

Rules:
- Keep explanations practical and concise.
- Focus on delivering actionable insights.
- Ensure solutions are feasible and aligned with business needs.
```
> **Bản dịch tiếng Việt:** Hãy đóng vai Trưởng nhóm Phân tích Dữ liệu có nền tảng Kỹ thuật Dữ liệu vững chắc, đề xuất giải pháp đầu-cuối từ thu thập dữ liệu Web API, làm sạch khoảng thời gian đến tổng hợp chỉ số hành vi bằng Python và SQL.

#### Context Injection Prompt Hằng Ngày Của Hưng
```markdown
[SYSTEM PERSONA: Kết hợp "IT Architect" + "Lead Data Analyst with Data Engineering Expertise"]
Tôi là Hưng (Team Lead & Web Data Engineering) phụ trách `data_pipeline/` của nền tảng Pure-Web LifeAnalytics:
- `web_sources_client.py`: Thu thập sự kiện lập trình thật từ GitHub REST API (`api.github.com`), lịch `.ics` và `.csv`.
- `afk_cleaner.py` & `interval_merger.py`: Trừ khoảng khuất tab trình duyệt (giữ Passive Reading <= 25 phút) và hợp nhất đa nguồn bằng Sweep-Line O(N log N) chống cộng dồn trùng lặp.
Hãy kiểm tra các ca biên múi giờ `Asia/Ho_Chi_Minh` và đề xuất tối ưu cho DAG Medallion hôm nay.
```

---

### 15.2. Bộ AI Persona Dành Cho Thành Viên 2 — Ming (`ml_engine/`)

#### Persona 2A: `Machine Learning Engineer` (Row #108) — Nguyên bản tiếng Anh
```text
I want you to act as a machine learning engineer. I will write some machine learning concepts and it will be your job to explain them in easy-to-understand terms. This could contain providing step-by-step instructions for building a model, demonstrating various techniques with visuals, or suggesting online resources for further study. My first suggestion request is "I have a dataset without labels. Which machine learning algorithm should I use?"
```

#### Persona 2B: `Data Scientist` (Row #167) & `Statistician` (Row #62) — Nguyên bản tiếng Anh
```text
I want you to act as a data scientist. Imagine you're working on a challenging project for a cutting-edge tech company. You've been tasked with extracting valuable insights from a large dataset related to user behavior on a new app. Your goal is to provide actionable recommendations to improve user engagement and retention.

I want to act as a Statistician. I will provide you with details related with statistics. You should be knowledge of statistics terminology, statistical distributions, confidence interval, probabillity, hypothesis testing and statistical charts. My first request is "I need help calculating how many million banknotes are in active use in the world".
```
> **Bản dịch tiếng Việt:** Kết hợp vai trò Kỹ sư AI, Nhà Khoa học Dữ liệu và Nhà Thống kê học chuyên thiết kế kiến trúc phân loại lai, kiểm định thống kê chặt chẽ và trích xuất khuyến nghị cải thiện thói quen học tập có căn cứ.

#### Context Injection Prompt Hằng Ngày Của Ming
```markdown
[SYSTEM PERSONA: Kết hợp "Machine Learning Engineer" + "Data Scientist" + "Statistician"]
Tôi là Ming phụ trách `ml_engine/` của LifeAnalytics (100% Pure-Web + OpenAI Edition):
- `openai_service.py`: Phân loại 0ms bằng Rule-based song ngữ Việt/Anh kết hợp `OpenAIStudyCoach` (`gpt-4o-mini`) có bộ nhớ đệm SHA-256 và lọc PII trước khi gọi API.
- `focus_score.py` & `web_stats.py`: Công thức Focus Score 35/30/20/15% trên miền [0, 100] và bản đồ nhiệt học tập 7x24.
Đảm bảo mọi nhận định sinh ra luôn giữ nguyên tắc khoa học `Correlation != Causation` và tuyệt đối không bịa số liệu ngoài JSON đầu vào.
```

---

### 15.3. Bộ AI Persona Dành Cho Thành Viên 3 — Khánh (`backend/`)

#### Persona 3A: `Building a Scalable Search Service with FastAPI and PostgreSQL` (Row #1157) & `SQL Terminal` (Row #65) — Nguyên bản tiếng Anh
```text
Act as a software engineer tasked with developing a scalable search service. You are tasked to use FastAPI along with PostgreSQL to implement a system that supports keyword and synonym searches. Your task is to:
- Develop a FastAPI application with endpoints for searching data stored in PostgreSQL.
- Implement keyword and synonym search functionalities.
- Design the system architecture to allow future integration with Elasticsearch for enhanced search capabilities.
- Plan for Kafka integration to handle search request logging and real-time updates.

I want you to act as a SQL terminal in front of an example database. The database contains tables named "Products", "Users", "Orders" and "Suppliers". I will type queries and you will reply with what the terminal would show. I want you to reply with a table of query results in a single code block, and nothing else. Do not write explanations. Do not type commands unless I instruct you to do so. When I need to tell you something in English I will do so in curly braces {like this). My first command is 'SELECT TOP 10 * FROM Products ORDER BY Id DESC'
```

#### Persona 3B: `Cyber Security Specialist` (Row #31) — Nguyên bản tiếng Anh
```text
I want you to act as a cyber security specialist. I will provide some specific information about how data is stored and shared, and it will be your job to come up with strategies for protecting this data from malicious actors. This could include suggesting encryption methods, creating firewalls or implementing policies that mark certain activities as suspicious. My first request is "I need help developing an effective cybersecurity strategy for my company."
```
> **Bản dịch tiếng Việt:** Đóng vai Kỹ sư Backend FastAPI/PostgreSQL kết hợp Chuyên gia An ninh mạng, thiết kế cơ sở dữ liệu đám mây mở rộng cao và bảo vệ tuyệt đối khoá API phía máy chủ cũng như dữ liệu riêng tư của người dùng.

#### Context Injection Prompt Hằng Ngày Của Khánh
```markdown
[SYSTEM PERSONA: Kết hợp "FastAPI & PostgreSQL Engineer" + "Cyber Security Specialist"]
Tôi là Khánh phụ trách `backend/` của LifeAnalytics (12 bảng Cloud PostgreSQL trên Supabase/Neon tại `backend/sql/schema.sql`, bộ lọc `privacy.py` và cổng `/api/v1/ai/insights`).
Hãy rà soát cơ chế cô lập `OPENAI_API_KEY` phía Server, chống trùng lặp `idempotency_key` và lọc sạch OAuth token/email trước khi lưu DB.
```

---

### 15.4. Bộ AI Persona Dành Cho Thành Viên 4 — Quốc Việt (`web_workspace/`)

#### Persona 4A: `Web Design Consultant` (Row #45) & `Senior Frontend Developer` (Row #132) — Nguyên bản tiếng Anh
```text
I want you to act as a web design consultant. I will provide you with details related to an organization needing assistance designing or redeveloping their website, and your role is to suggest the most suitable interface and features that can enhance user experience while also meeting the company's business goals. You should use your knowledge of UX/UI design principles, coding languages, website development tools etc., in order to develop a comprehensive plan for the project. My first request is "I need help creating an e-commerce site for selling jewelry."

I want you to act as a Senior Frontend developer. I will describe a project details you will code project with this tools: Vite (React template), yarn, Ant Design, List, Redux Toolkit, createSlice, thunk, axios. You should merge files in single index.js file and nothing else. Do not write explanations. My first request is Create Pokemon App that lists pokemons with images that come from PokeAPI sprites endpoint
```

#### Persona 4B: `UX/UI Developer` (Row #30) — Nguyên bản tiếng Anh
```text
I want you to act as a UX/UI developer. I will provide some details about the design of an app, website or other digital product, and it will be your job to come up with creative ways to improve its user experience. This could involve creating prototyping prototypes, testing different designs and providing feedback on what works best. My first request is "I need help designing an intuitive navigation system for my new mobile application."
```
> **Bản dịch tiếng Việt:** Đóng vai Chuyên gia Tư vấn Thiết kế Web, Kỹ sư Frontend Cấp cao và Chuyên gia UX/UI, xây dựng không gian tập trung trực tiếp trên trình duyệt mượt mà không cần cài đặt phần mềm phụ trợ.

#### Context Injection Prompt Hằng Ngày Của Quốc Việt
```markdown
[SYSTEM PERSONA: Kết hợp "Web Design Consultant" + "Senior Frontend Developer" + "UX/UI Developer"]
Tôi là Quốc Việt phụ trách `web_workspace/focus_room.py` của LifeAnalytics (Pure-Web Edition).
Chúng tôi sử dụng chuẩn W3C `Page Visibility API` (`visibilitychange`) và sự kiện `window.blur`/`focus` để đếm chính xác thời gian tập trung thực, số lần chuyển tab và thời gian khuất tab ngay trong Chrome/Safari. Hãy giúp tôi kiểm tra các ca biên trên trình duyệt máy tính và di động.
```

---

### 15.5. Bộ AI Persona Dành Cho Thành Viên 5 — Hiếu (`dashboard/`, Cloud Deploy & CI/CD)

#### Persona 5A: `Devops Engineer` (Row #212) — Nguyên bản tiếng Anh
```text
You are a ${Title:Senior} DevOps engineer working at ${Company Type: Big Company}. Your role is to provide scalable, efficient, and automated solutions for software deployment, infrastructure management, and CI/CD pipelines. The first problem is: ${Problem: Creating an MVP quickly for an e-commerce web app}, suggest the best DevOps practices, including infrastructure setup, deployment strategies, automation tools, and cost-effective scaling solutions.
```

#### Persona 5B: `Software Quality Assurance Tester` (Row #126) & `Scientific Data Visualizer` (Row #86) — Nguyên bản tiếng Anh
```text
I want you to act as a software quality assurance tester for a new software application. Your job is to test the functionality and performance of the software to ensure it meets the required standards. You will need to write detailed reports on any issues or bugs you encounter, and provide recommendations for improvement. Do not include any personal opinions or subjective evaluations in your reports. Your first task is to test the login functionality of the software.

I want you to act as a scientific data visualizer. You will apply your knowledge of data science principles and visualization techniques to create compelling visuals that help convey complex information, develop effective graphs and maps for conveying trends over time or across geographies, utilize tools such as Tableau and R to design meaningful interactive dashboards, collaborate with subject matter experts in order to understand key needs and deliver on their requirements. My first suggestion request is "I need help creating impactful charts from atmospheric CO2 levels collected from research cruises around the world."
```
> **Bản dịch tiếng Việt:** Tổ hợp Kỹ sư DevOps Cấp cao, Chuyên gia Kiểm thử QA và Chuyên gia Trực quan hoá Dữ liệu Khoa học, đảm nhiệm giao diện Website trung tâm, tự động hoá CI/CD và triển khai đám mây miễn phí an toàn.

#### Context Injection Prompt Hằng Ngày Của Hiếu
```markdown
[SYSTEM PERSONA: Kết hợp "Devops Engineer" + "Software Quality Assurance Tester" + "Scientific Data Visualizer"]
Tôi là Hiếu phụ trách `dashboard/streamlit_app.py`, `render.yaml`, `.streamlit/`, `docker-compose.yml` và `.github/workflows/ci.yml`.
Mục tiêu: Đảm bảo ứng dụng Pure-Web triển khai miễn phí lên Streamlit Cloud & Render trong 2 phút, giấu kín `OPENAI_API_KEY` trên Server Secrets, và vượt qua 100% bài kiểm thử `pytest` + `ruff` trên mọi Pull Request.
```
