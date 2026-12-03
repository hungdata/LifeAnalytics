# 🌐 LifeAnalytics — Personal Data Intelligence Platform (100% Pure Web + OpenAI Edition)

> **Understand Your Life Through Data — Zero Desktop/Mobile App Installation · Browser Telemetry · Official OpenAI API (`gpt-4o-mini`)**

[![CI Status](https://img.shields.io/badge/CI-Ruff%20%2B%20Pytest%20Passing-10B981)](./.github/workflows/ci.yml)
[![Edition](https://img.shields.io/badge/Architecture-100%25%20Pure%20Web%20%2B%20Cloud-2563EB)](./dashboard/streamlit_app.py)
[![AI Engine](https://img.shields.io/badge/AI-OpenAI%20gpt--4o--mini-8B5CF6)](./ml_engine/openai_service.py)
[![Database](https://img.shields.io/badge/PostgreSQL%2016-Supabase%20%7C%20Neon%20Ready-06B6D4)](./backend/sql/schema.sql)

📖 **Tài liệu Nghiên cứu & Thiết kế Kỹ thuật Toàn diện (Master Document — 16 Chương):**
👉 **[`LIFE_ANALYTICS_MASTER_DOCUMENT.md`](./LIFE_ANALYTICS_MASTER_DOCUMENT.md)**

---

## 1. Tầm Nhìn Sản Phẩm (100% Pure-Web & Zero-Install)

**LifeAnalytics** là nền tảng Web phân tích hiệu suất học tập, lập trình và quản trị sự tập trung cá nhân hoạt động **100% trực tiếp trên trình duyệt** (Chrome, Safari, Edge, Firefox) mà **không yêu cầu cài bất kỳ phần mềm máy tính hay ứng dụng điện thoại nào**:

- **⏱️ Live Web Focus Room (`Page Visibility API`):** Bấm giờ Pomodoro / Deep Work ngay trên Web; trình duyệt tự động phát hiện chính xác số lần rời tab (`visibilitychange`), mất tiêu điểm cửa sổ (`blur`/`focus`) và hỗ trợ chế độ đọc tài liệu học thuật (*Passive Reading Whitelist*).
- **🐙 1-Click GitHub Coding Sync & Lịch Học `.ics` / `.csv`:** Đồng bộ trực tiếp lịch sử commit/PR thực tế từ GitHub Public REST API (`api.github.com`) và lịch học từ Google Calendar (`.ics`) hoặc bảng `.csv`, hợp nhất bằng thuật toán **Sweep-Line $O(N \log N)$** chống nhân đôi thời gian.
- **🤖 Hybrid Rule + Official OpenAI API (`gpt-4o-mini`):** Phân loại hoạt động song ngữ Việt/Anh tức thì (0ms Rule-first + OpenAI JSON fallback), tính điểm toán học **Focus Score (35% / 30% / 20% / 15%)**, và sinh khuyến nghị học tập cá nhân hoá qua `OpenAIStudyCoach` (đã lọc sạch PII/token trước khi gọi API).
- **☁️ Sẵn sàng Deploy Website Miễn phí trong 2 phút:** Tích hợp sẵn cấu hình cho **Streamlit Community Cloud (`share.streamlit.io`)** và **Render Blueprint (`render.yaml`)**, giữ khoá `OPENAI_API_KEY` bảo mật tuyệt đối trên biến môi trường phía Server.

---

## 2. Kiến Trúc Hệ Thống 5 Tầng (Pure-Web + OpenAI Cloud Architecture)

```mermaid
flowchart LR
    subgraph WebSources["1. Nguồn Dữ Liệu Pure-Web (Zero Install)"]
        WFR["Web Focus Room (W3C Page Visibility API)"]
        GH["GitHub REST API (Public Coding Events)"]
        ICS["Google Calendar (.ics) & Study (.csv)"]
    end

    subgraph Ingest["2. Cổng Tiếp Nhận & Bảo Mật PII"]
        PRIV["PII & Token Sanitizer (backend/app/privacy.py)"]
        API["FastAPI Service (/api/v1/events/ingest)"]
    end

    subgraph Pipeline["3. Medallion Data Pipeline"]
        CLEAN["Smart Browser Idle Cleaner (afk_cleaner.py)"]
        FUSE["Sweep-Line O(N log N) Merger (interval_merger.py)"]
        DB["Cloud PostgreSQL 16 - 12 Tables (Supabase / Neon)"]
    end

    subgraph Intelligence["4. Toán Học & OpenAI Intelligence"]
        SCORE["Focus Score 35/30/20/15 (focus_score.py)"]
        OAI["OpenAI Study Coach gpt-4o-mini (openai_service.py)"]
    end

    subgraph WebApp["5. Giao Diện Website Công Khai"]
        UI["Pure-Web Dashboard (dashboard/streamlit_app.py)"]
    end

    WFR --> PRIV
    GH --> PRIV
    ICS --> PRIV
    PRIV --> API --> CLEAN --> FUSE --> DB
    DB --> SCORE --> OAI --> UI
```

---

## 3. Cấu Trúc Thư Mục Mã Nguồn (Repository Tree)

```text
LifeAnalytics/
├── LIFE_ANALYTICS_MASTER_DOCUMENT.md     # Tài liệu đặc tả kiến trúc, toán học & lộ trình 16 chương
├── README.md                             # Trang chủ hướng dẫn chạy & deploy Website
├── requirements.txt                      # Thư viện Python tinh gọn (tích hợp openai>=1.40.0)
├── render.yaml                           # Blueprint deploy Website miễn phí 1-click lên Render.com
├── docker-compose.yml                    # Hạ tầng Docker (Postgres 16, Redis 7, FastAPI, Web, Kafka KRaft)
├── Dockerfile.backend                    # Container Python 3.11-slim non-root
├── .env.example                          # Mẫu biến môi trường (OPENAI_API_KEY, DATABASE_URL...)
├── .streamlit/
│   ├── config.toml                       # Giao diện Web hiện đại cho Streamlit Cloud
│   └── secrets.toml.example              # Mẫu cấu hình OPENAI_API_KEY phía Server
├── .github/workflows/ci.yml              # GitHub Actions CI (Ruff + Pytest tự động)
├── data_pipeline/                        # [1. Hưng] Thu thập Web API, Làm sạch Idle & Gộp khoảng O(N log N)
│   ├── collector/web_sources_client.py
│   ├── cleaning/afk_cleaner.py
│   ├── fusion/interval_merger.py
│   ├── airflow_dags/medallion_pipeline_dag.py
│   └── tests/test_pipeline.py
├── ml_engine/                            # [2. Ming] Công thức Focus Score, Heatmap 7x24 & OpenAI API Coach
│   ├── openai_service.py
│   ├── scoring/focus_score.py
│   ├── analytics/web_stats.py
│   ├── insights/insight_generator.py
│   └── tests/test_ml_engine.py
├── backend/                              # [3. Khánh] 12 bảng Cloud PostgreSQL, FastAPI & Lọc PII
│   ├── sql/schema.sql
│   ├── app/main.py
│   ├── app/schemas.py
│   ├── app/privacy.py
│   └── tests/test_backend.py
├── web_workspace/                        # [4. Quốc Việt] Live Web Focus Room (HTML5/JS Page Visibility API)
│   ├── focus_room.py
│   └── tests/test_web_workspace.py
└── dashboard/                            # [5. Hiếu] Ứng dụng Website trung tâm tích hợp OpenAI
    └── streamlit_app.py
```

---

## 4. Đội Ngũ Phát Triển 5 Thành Viên & Phân Quyền Nhánh Git

| STT | Thành viên | Vai trò chuyên môn (Pure-Web Edition) | Module sở hữu | Quy ước nhánh Git |
| :---: | :--- | :--- | :--- | :--- |
| **1** | **Hưng** | Team Lead & Web Data Engineering | [`data_pipeline/`](./data_pipeline/) | `feat/hung-*` |
| **2** | **Ming** | AI, OpenAI API & Behavioral Analytics Engineer | [`ml_engine/`](./ml_engine/) | `feat/ming-*` |
| **3** | **Khánh** | Cloud Backend, PostgreSQL & Privacy Architect | [`backend/`](./backend/) | `feat/khanh-*` |
| **4** | **Quốc Việt** | Frontend Web Focus Workspace & Browser Telemetry | [`web_workspace/`](./web_workspace/) | `feat/quocviet-*` |
| **5** | **Hiếu** | Web Dashboard UX, Cloud Deployment, DevOps & QA | [`dashboard/`](./dashboard/), [`render.yaml`](./render.yaml), [`.github/`](./.github/) | `feat/hieu-*` |

---

## 5. Hướng Dẫn Đưa Lên Website Công Khai (Miễn Phí & Giấu Kín OpenAI Key)

### Cách A: Deploy lên Streamlit Community Cloud (`share.streamlit.io` — 2 phút, 0 VNĐ)
1. Đăng nhập **`https://share.streamlit.io`** bằng tài khoản GitHub → Nhấn **Create app**.
2. Chọn Repository: `hungdata/LifeAnalytics` · Branch: `main` · Main file path: `dashboard/streamlit_app.py`.
3. Nhấn **Advanced settings → Secrets** và dán khoá OpenAI của bạn (chỉ lưu trên Server, người truy cập web sử dụng được tính năng AI nhưng không bao giờ thấy khoá):
   ```toml
   OPENAI_API_KEY = "nhap-khoa-openai-cua-ban-tai-day"
   OPENAI_MODEL = "gpt-4o-mini"
   ```
4. Nhấn **Deploy!** → Bạn có ngay đường link Website `https://lifeanalytics.streamlit.app` mở được trên mọi máy tính/điện thoại!

### Cách B: Deploy lên Render.com qua `render.yaml`
1. Vào **`https://dashboard.render.com`** → **New → Blueprint** → Chọn repo `hungdata/LifeAnalytics`.
2. Nhập giá trị `OPENAI_API_KEY` vào biến môi trường bảo mật trên giao diện Render → Nhấn **Apply**.

### Cách C: Chạy kiểm thử trên máy cá nhân hoặc Docker
```bash
pip install -r requirements.txt

# 1. Chạy toàn bộ bộ kiểm thử tự động (4 test suites)
PYTHONPATH=. pytest -v data_pipeline/tests ml_engine/tests backend/tests web_workspace/tests

# 2. Mở ứng dụng Web tại http://localhost:8501
export OPENAI_API_KEY="khoa-tuy-chon-cua-ban"
streamlit run dashboard/streamlit_app.py

# 3. Hoặc bật toàn bộ cụm Docker (Postgres 16 + Redis 7 + FastAPI + Web Dashboard)
docker compose up -d --build
```

---

## 6. Cam Kết Dữ Liệu Thực & Bảo Mật Quyền Riêng Tư (Privacy-First)

- **Zero App Install & Zero Intrusive OS Hooks:** Không đọc trộm cửa sổ ngầm toàn hệ điều hành, không ghi phím gõ, không chụp màn hình.
- **Strict Real Data Only:** Tuyệt đối không sinh hồ sơ người dùng giả lập; mọi biểu đồ đều đến từ phiên học Web thực tế, GitHub REST API công khai hoặc file lịch học người dùng chủ động tải lên.
- **PII Scrubbing Trước Khi Gọi OpenAI:** Mọi email cá nhân, OAuth token trên URL và chuỗi nhạy cảm đều được lọc bỏ bởi [`backend/app/privacy.py`](./backend/app/privacy.py) và [`ml_engine/openai_service.py`](./ml_engine/openai_service.py) trước khi lưu trữ hoặc gửi lên OpenAI API.
