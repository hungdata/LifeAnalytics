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
| **Khiên Chặn FocusTime** | 2 cấp độ (`personal=1`, `personal_comm=2`) — tính năng trả phí | **Miễn phí 100% cả 2 cấp độ**: Level 1 chặn MXH (`-2`), Level 2 chặn cả Chat/Tin nhắn (`-1 & -2`) bằng AppleScript & Extension! |
| **Chỉ số Daily Review & AI** | `Distraction shifts/hr`, `Comm shifts/hr`, `Goal Pace` | Đầy đủ bộ chỉ số Daily Review **+** **Cố vấn OpenAI `gpt-4o-mini`** hiểu ngữ cảnh học thuật vs giải trí (lọc sạch PII). |

---

## 2. Kiến Trúc Hệ Thống 5 Tầng (Native macOS + Extension + Live API + OpenAI)

```mermaid
flowchart LR
    subgraph NativeAndWeb["1. Bộ Thu Thập Thời Gian Thực (2.0s)"]
        APP["Native macOS LifeAnalytics.app (SwiftUI + 22 Browsers)"]
        CLI["Cross-Platform CLI Agent (desktop_agent/)"]
        EXT["Chrome Extension MV3 (browser_extension/)"]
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
    EXT --> PRIV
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

## 4. Đội Ngũ 5 Thành Viên & Phân Quyền Mã Nguồn

| STT | Thành viên | Vai trò chuyên môn | Module sở hữu |
| :---: | :--- | :--- | :--- |
| **1** | **Hưng** | Team Lead, Native macOS Collector & Data Pipeline | [`macos_app/`](./macos_app/), [`desktop_agent/`](./desktop_agent/), [`data_pipeline/`](./data_pipeline/) |
| **2** | **Ming** | 5-Level Productivity Pulse, Focus Score & OpenAI Coach | [`ml_engine/`](./ml_engine/) |
| **3** | **Khánh** | FastAPI Live Heartbeat Merger, 2-Level FocusTime & 12-Table DB | [`backend/`](./backend/) |
| **4** | **Quốc Việt** | Chrome Extension Manifest V3, Web Focus Room & UX | [`browser_extension/`](./browser_extension/), [`web_workspace/`](./web_workspace/) |
| **5** | **Hiếu** | Live 2s Web Dashboard, REA Verification, Cloud Deploy & CI/QA | [`dashboard/`](./dashboard/), [`docs/`](./docs/), [`.github/`](./.github/) |
