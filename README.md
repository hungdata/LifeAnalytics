# ⚡ LifeAnalytics — RescueTime AI, Real-Time Live Tracking & FocusTime Platform

> **Understand Your Life Through Data — RescueTime 5-Level Productivity Pulse (`-2` to `+2`) · 2s Real-Time Live Tracking (Zero 5-Minute Lag!) · FocusTime Distraction Blocker · OpenAI `gpt-4o-mini` Smart Context**

[![CI Status](https://img.shields.io/badge/CI-5%2F5%20Pytest%20Suites%20Passing-10B981)](./.github/workflows/ci.yml)
[![RescueTime AI](https://img.shields.io/badge/RescueTime%20Pulse-Real--Time%202s%20Sync-2563EB)](./dashboard/streamlit_app.py)
[![Chrome Extension](https://img.shields.io/badge/Extension-Manifest%20V3%20%2B%20FocusTime-F59E0B)](./browser_extension/manifest.json)
[![AI Engine](https://img.shields.io/badge/OpenAI-gpt--4o--mini%20Smart%20Context-8B5CF6)](./ml_engine/openai_service.py)

📖 **Tài liệu Nghiên cứu & Thiết kế Kỹ thuật Toàn diện (Master Document — 16 Chương):**
👉 **[`LIFE_ANALYTICS_MASTER_DOCUMENT.md`](./LIFE_ANALYTICS_MASTER_DOCUMENT.md)**

---

## 1. Điểm Vượt Trội So Với RescueTime Truyền Thống

| Tính năng | RescueTime Truyền thống | ⚡ LifeAnalytics (RescueTime AI v3) |
| :--- | :--- | :--- |
| **Độ trễ cập nhật giao diện** | Gom lô mỗi **3–5 phút** (dùng dưới 5 phút thường hiện `0m`) | **Cập nhật trực tiếp mỗi 2 giây (`@st.fragment(run_every=2)`)** — thấy ngay App/Tab đang mở và đồng hồ nhảy từng giây! |
| **Quyền cài đặt trên macOS** | Đòi cấp quyền Accessibility phức tạp | **`desktop_agent` dùng `lsappinfo` + `ioreg`** đọc tên App & thời gian nghỉ phần cứng **tức thì, không bật hộp thoại xin quyền!** |
| **Phân biệt ngữ cảnh thông minh** | Thường đánh đồng mọi tab YouTube / ChatGPT | **5 mức `-2` đến `+2` + OpenAI `gpt-4o-mini` (SHA-256 cached)**: phân biệt YouTube bài giảng thuật toán (`+2`) với YouTube giải trí (`-2`). |
| **Chế độ FocusTime Chặn Xao Nhãng** | Tính năng trả phí (RescueTime Premium) | **Tích hợp miễn phí 100% trong `browser_extension/` (Manifest V3)**: bật FocusTime là tự động chặn Facebook, TikTok, Instagram, Netflix! |
| **Quyền riêng tư & Triển khai Cloud** | Đẩy toàn bộ lịch sử lên đám mây đóng | **100% Mã nguồn mở**, lọc sạch PII/token/1Password/Keychain trước khi lưu, chạy Local hoặc Deploy Website miễn phí. |

---

## 2. Kiến Trúc Hệ Thống RescueTime AI 5 Tầng

```mermaid
flowchart LR
    subgraph Collectors["1. Bộ Thu Thập Thời Gian Thực (2s)"]
        MAC["macOS / Desktop Agent (lsappinfo + ioreg)"]
        EXT["Chrome Extension MV3 (Tab URL + FocusTime Shield)"]
        WEB["Web Focus Room & GitHub/ICS Sync"]
    end

    subgraph LiveAPI["2. FastAPI Continuous Heartbeat Merger"]
        PRIV["PII & Vault Blacklist (backend/app/privacy.py)"]
        HB["POST /api/v1/live/heartbeat (Zero 5m Lag Merger)"]
        FT["FocusTime Controller (/api/v1/focustime/*)"]
    end

    subgraph AIEngine["3. RescueTime 5-Level & OpenAI Engine"]
        RT5["5-Point Scale -2..+2 (ml_engine/openai_service.py)"]
        PULSE["Productivity Pulse 0-100 & Focus Score 35/30/20/15"]
    end

    subgraph Storage["4. Cloud / Local PostgreSQL 16"]
        DB["12 Chuẩn Bảng SQL (backend/sql/schema.sql)"]
    end

    subgraph LiveUI["5. Live 2s Dashboard & Extension Popup"]
        DASH["Streamlit Live UI (@st.fragment run_every=2)"]
        POP["Extension Dark Popup (popup.html)"]
    end

    MAC --> PRIV
    EXT --> PRIV
    WEB --> PRIV
    PRIV --> HB --> RT5 --> PULSE --> DB
    HB <--> FT
    DB --> DASH
    FT --> EXT
    PULSE --> POP
```

---

## 3. Đội Ngũ 5 Thành Viên & Phân Quyền Mã Nguồn

| STT | Thành viên | Vai trò chuyên môn (RescueTime AI Edition) | Module sở hữu | Nhánh Git |
| :---: | :--- | :--- | :--- | :--- |
| **1** | **Hưng** | Team Lead, Desktop Agent & Data Pipeline | [`desktop_agent/`](./desktop_agent/), [`data_pipeline/`](./data_pipeline/) | `feat/hung-*` |
| **2** | **Ming** | 5-Level Productivity Pulse, Focus Score & OpenAI Coach | [`ml_engine/`](./ml_engine/) | `feat/ming-*` |
| **3** | **Khánh** | FastAPI Live Heartbeat Merger, FocusTime API & 12-Table DB | [`backend/`](./backend/) | `feat/khanh-*` |
| **4** | **Quốc Việt** | Chrome Extension Manifest V3, FocusTime Blocker & Web Room | [`browser_extension/`](./browser_extension/), [`web_workspace/`](./web_workspace/) | `feat/quocviet-*` |
| **5** | **Hiếu** | Real-Time 2s RescueTime Dashboard, Cloud Deploy & CI/QA | [`dashboard/`](./dashboard/), [`render.yaml`](./render.yaml), [`.github/`](./.github/) | `feat/hieu-*` |

---

## 4. Khởi Chạy Nhanh Trong 60 Giây (MacBook / Linux / Chrome)

```bash
pip install -r requirements.txt

# Bước 1: Bật FastAPI Live Heartbeat Server (Terminal 1)
PYTHONPATH=. uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

# Bước 2: Bật RescueTime Desktop Collector 2s/nhịp (Terminal 2)
PYTHONPATH=. python3 -m desktop_agent.rescuetime_agent --interval 2.0

# Bước 3: Mở RescueTime AI Live Dashboard (Terminal 3 -> http://localhost:8501)
streamlit run dashboard/streamlit_app.py
```

### Cài đặt Chrome / Brave / Edge Extension (`browser_extension/`)
1. Mở `chrome://extensions` → Bật **Developer mode**.
2. Nhấn **Load unpacked** → Chọn thư mục [`browser_extension`](./browser_extension) trong kho mã nguồn này.
3. Nhấn biểu tượng **⚡ LifeAnalytics AI** trên thanh trình duyệt để xem `Productivity Pulse` trực tiếp và bật **⚡ Start 30m FocusTime** tự động khoá các trang `-2 Very Distracting`!

### Kiểm thử Tự động Toàn Hệ thống (5 Bộ Pytest)
```bash
PYTHONPATH=. pytest -v data_pipeline/tests ml_engine/tests backend/tests web_workspace/tests desktop_agent/tests
```
