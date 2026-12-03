# LifeAnalytics — Personal Data Intelligence Platform

> **Understand Your Life Through Data** · *Local-First · Privacy-by-Design · Cross-Device Interval Fusion · Explainable Behavioral AI*

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](./requirements.txt)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI%20%2B%20Pydantic%20v2-009688?logo=fastapi&logoColor=white)](./backend/app/main.py)
[![PostgreSQL 16](https://img.shields.io/badge/Database-PostgreSQL%2016%20(12%20Tables)-4169E1?logo=postgresql&logoColor=white)](./backend/sql/schema.sql)
[![Flutter & Kotlin](https://img.shields.io/badge/Mobile-Flutter%20%2B%20Kotlin%20UsageStats-02569B?logo=flutter&logoColor=white)](./clients/flutter_app/)
[![Lakehouse](https://img.shields.io/badge/Lakehouse-Kafka%20KRaft%20%7C%20Airflow%20%7C%20MinIO-FF6F00?logo=apachekafka&logoColor=white)](./docker-compose.yml)
[![Privacy-First](https://img.shields.io/badge/Privacy-Local--First%20%26%20Zero%20Mock%20Data-2EA44F)](./backend/app/privacy.py)
[![CI Suite](https://github.com/hungdata/LifeAnalytics/actions/workflows/ci.yml/badge.svg)](./.github/workflows/ci.yml)

---

## 📖 Tài Liệu Nghiên Cứu & Kiến Trúc Toàn Hệ Thống (Master Document)

Toàn bộ cơ sở toán học, giải thuật làm sạch AFK & hợp nhất đa thiết bị $O(N \log N)$, hệ thống phân loại NLP 3 tầng, 10 mô hình Machine Learning, công thức **Focus Score (0–100)**, lược đồ ERD 12 bảng PostgreSQL 16, khảo sát Android `UsageStatsManager` vs. iOS `Screen Time API`, thiết kế bảo mật Privacy-First chuẩn GDPR/Google Play, lộ trình 12 tuần (26 công việc cụ thể), Playbook cá nhân và Cẩm nang AI Persona (`/prompts-chat`) được biên soạn đầy đủ trong tài liệu trung tâm (16 Chương):

👉 **[ĐỌC TÀI LIỆU TOÀN TẬP: `LIFE_ANALYTICS_MASTER_DOCUMENT.md`](./LIFE_ANALYTICS_MASTER_DOCUMENT.md)**

---

## 🎯 Tầm Nhìn Dự Án (Project Vision)

Hầu hết các công cụ quản lý năng suất truyền thống chỉ lưu **ý định thủ công** (*To-Do Lists*) hoặc cộng dồn thô thời gian mở màn hình dẫn đến sai số 35%–60%, trong khi các chatbot AI thông thường đưa ra lời khuyên chung chung vì mù ngữ cảnh hành vi thực tế của người dùng.

**LifeAnalytics** được kiến trúc như một **Nền tảng Kỹ thuật Dữ liệu & Trí tuệ Hành vi Cá nhân (Personal Data Engineering & Behavioral Intelligence Platform)**:

- **Thu thập tự động không ma sát (*Zero-Friction Capture*):** Kết nối trực tiếp với daemon mã nguồn mở **ActivityWatch** (`http://localhost:5600/api/0`), tiện ích trình duyệt (`aw-watcher-web`), VS Code (`aw-watcher-vscode`) và điện thoại Android qua `UsageStatsManager.queryEvents()` (`ACTIVITY_RESUMED` / `ACTIVITY_PAUSED`).
- **Làm sạch thông minh & Hợp nhất đa thiết bị chính xác tới từng giây:**
  - **Smart AFK Subtraction ([`afk_cleaner.py`](./data_pipeline/cleaning/afk_cleaner.py)):** Trừ chính xác thời gian rời bàn (*True AFK*) khi lập trình/lướt web nhưng bảo toàn thông minh các phiên học bài giảng Coursera/YouTube hoặc đọc PDF không chạm chuột trong ngưỡng `max_passive_sec`.
  - **$O(N \log N)$ Sweep-Line Cross-Device Fusion ([`interval_merger.py`](./data_pipeline/fusion/interval_merger.py)):** Khi mở VS Code trên MacBook 60 phút và lướt mạng xã hội trên Android 20 phút trùng khung giờ, hệ thống ghi nhận đúng **60 phút hoạt động đồng hồ thực** (tuyệt đối không cộng đúp thành 80 phút) và gắn nhãn **20 phút `is_multitasking_overlap`**.
- **Phân loại Ngữ nghĩa Đa tầng & Điểm Tập trung Minh bạch:**
  - **Layer 0 Override + 3-Tier Classifier ([`activity_classifier.py`](./ml_engine/classifier/activity_classifier.py)):** Kết hợp `Regex Rules` (`<0.1ms`) $\rightarrow$ `Word+Char TF-IDF + LogisticRegression` (`~0.8ms`) $\rightarrow$ `Multilingual MiniLM-L12-v2 Embeddings` để phân biệt chính xác cùng một ứng dụng `ChatGPT` / `YouTube` / `Chrome` đang phục vụ `Education`, `Coding` hay `Personal` / `Entertainment`.
  - **Mathematical Focus Score (`0–100`, [`focus_score.py`](./ml_engine/scoring/focus_score.py)):** Tổng hợp có trọng số từ 4 trụ cột hành vi: **35%** Đạt mục tiêu thời lượng · **30%** Độ bền phiên tập trung sâu · **20%** Độ tinh khiết chú ý (phạt chuyển đổi ngữ cảnh & đa nhiệm chồng lấn) · **15%** Hoàn thành đầu việc mục tiêu.
  - **Non-Causal Statistical Insights ([`insight_generator.py`](./ml_engine/insights/insight_generator.py)):** Kiểm định phi tham số Spearman $\rho$ & Mann-Whitney U kèm rào chắn bắt buộc *"Tương quan thống kê không đồng nghĩa với quan hệ nhân quả (Correlation $\neq$ Causation)"*.

---

## 🏗️ Kiến Trúc Tổng Thể 5 Tầng (System Architecture Overview)

```mermaid
flowchart TB
    subgraph L1["1. Data Sources Layer (Multi-Device Collectors)"]
        AW["Desktop ActivityWatch (localhost:5600 - Window, AFK, Web, VS Code)"]
        MOB["Flutter + Kotlin Android Collector (UsageStatsManager + SQLite Queue)"]
        USR["User Interactions (Goals & 1-Click Classification Feedback)"]
    end

    subgraph L2["2. Ingestion, Privacy & Streaming Layer"]
        PRIV["Local & Edge Privacy Sanitizer (Strip URL Tokens, PII & Banking Apps)"]
        API["FastAPI Gateway (/api/v1/events/ingest - SHA-256 Idempotency)"]
        PG["PostgreSQL 16 OLTP (12 Normalized Tables + RLS)"]
        CDC["Debezium WAL CDC (user_goals & classification_feedback)"]
        KFK["Apache Kafka 3.7 KRaft (activity.raw | activity.cleaned | analytics.events)"]
    end

    subgraph L3["3. Medallion Lakehouse & Processing Layer"]
        BRZ["Bronze Layer: MinIO S3 Parquet (Raw Immutable Archive)"]
        AIR["Apache Airflow Orchestrator (medallion_pipeline_dag.py)"]
        SLV["Silver Layer: SmartAFKCleaner + O(N log N) CrossDeviceIntervalMerger"]
        GLD["Gold Layer: PostgreSQL 16 (MVP) -> ClickHouse OLAP (Scale)"]
    end

    subgraph L4["4. Behavioral ML & Intelligence Layer"]
        CLS["3-Tier Bilingual Classifier + Active Learning"]
        FSC["Focus Score Engine (0-100: 35% / 30% / 20% / 15%)"]
        CLU["K-Means Day Archetypes, Isolation Forest & 7x24 Heatmap"]
        INS["Evidence-Grounded Non-Causal Insight Narrator"]
    end

    subgraph L5["5. Low-Latency Serving & Dashboard Layer"]
        RDS["Redis 7 Cache (Sub-50ms Dashboard Reads)"]
        UI["Streamlit Personal Intelligence Dashboard (-> Next.js Production)"]
    end

    AW & MOB --> PRIV --> API --> KFK
    USR --> API --> PG --> CDC --> KFK
    KFK --> BRZ --> AIR --> SLV
    SLV <--> CLS
    SLV --> FSC & CLU --> INS --> GLD
    GLD --> RDS --> UI
```

---

## 📂 Cấu Trúc Thư Mục Mã Nguồn (Repository Directory Tree)

```text
LifeAnalytics/
├── README.md                                  # Trang chủ dự án & Hướng dẫn khởi chạy nhanh
├── LIFE_ANALYTICS_MASTER_DOCUMENT.md          # Tài liệu nghiên cứu & thiết kế kiến trúc 16 Chương toàn tập
├── requirements.txt                           # Thư viện Python tương thích Python 3.11+ (macOS & Linux)
├── .env.example                               # Mẫu cấu hình biến môi trường an toàn (Privacy-First)
├── Dockerfile.backend                         # Container image chuẩn cho FastAPI Backend & Streamlit
├── docker-compose.yml                         # Kiến trúc đa profile: `mvp` (~1.2GB RAM) & `lakehouse` (KRaft/MinIO/Airflow)
├── .github/workflows/ci.yml                   # GitHub Actions CI: tự động kiểm tra `ruff` & `pytest` toàn hệ thống
│
├── data_pipeline/                             # [Domain 1 — Hưng] Thu thập, Làm sạch AFK & Hợp nhất Đa thiết bị
│   ├── collector/activitywatch_client.py      # Client kết nối thật localhost:5600/api/0 với IncrementalCursor
│   ├── cleaning/afk_cleaner.py                # Chuẩn hóa UTC/Asia-Ho_Chi_Minh & Smart AFK bảo toàn Passive Learning
│   ├── fusion/interval_merger.py              # Sweep-Line Interval Merging O(N log N) & phát hiện Multitasking Overlap
│   ├── airflow_dags/medallion_pipeline_dag.py # Airflow DAG điều phối Bronze -> Silver -> Gold
│   └── tests/test_pipeline.py                 # Kiểm thử toán học khoảng thời gian & khử trùng lặp
│
├── ml_engine/                                 # [Domain 2 — Ming] Phân loại NLP 3 Tầng, Focus Score & Học máy Hành vi
│   ├── classifier/activity_classifier.py      # Layer 0 Feedback + Tier 1 Regex + Tier 2 TF-IDF/LR + Tier 3 Embeddings
│   ├── scoring/focus_score.py                 # Công thức Focus Score (35/30/20/15) & Bayesian Simplex Weight Fitter
│   ├── analytics/behavioral_clustering.py     # K-Means Day Archetypes, Isolation Forest, 7x24 Heatmap & Spearman/Mann-Whitney
│   ├── insights/insight_generator.py          # Sinh nhận định ngôn ngữ tự nhiên kiểm soát phi nhân quả
│   └── tests/test_ml_engine.py                # Kiểm thử phân loại song ngữ Việt-Anh, tính đơn điệu Focus Score & K-Means
│
├── backend/                                   # [Domain 3 — Khánh] CSDL 12 Bảng PostgreSQL, FastAPI & Privacy Security
│   ├── sql/schema.sql                         # DDL chuẩn hóa 12 bảng, CHECK constraints, composite indexes & seed danh mục
│   ├── app/schemas.py                         # Hợp đồng dữ liệu Pydantic v2 nghiêm ngặt
│   ├── app/privacy.py                         # Bộ lọc PII, cắt token OAuth URL & chặn ứng dụng nhạy cảm
│   ├── app/main.py                            # FastAPI Ingestion, Analytics, GDPR Export & Right-to-Erasure API
│   └── tests/test_backend.py                  # Kiểm thử idempotency_key, lọc PII & toàn vẹn 12 bảng SQL
│
├── clients/                                   # [Domain 4 — Quốc Việt] Ứng dụng Flutter/Kotlin Android & Desktop Guides
│   ├── flutter_app/
│   │   ├── pubspec.yaml                       # Cấu hình dự án Flutter life_analytics_mobile
│   │   ├── android/.../UsageStatsPlugin.kt    # Native Kotlin MethodChannel tái tạo khoảng từ UsageStatsManager.queryEvents()
│   │   └── lib/                               # Màn hình Prominent Disclosure, lọc blacklist trên máy & SQLite Offline Queue
│   └── desktop_collectors/
│       └── collector_setup_guide.md           # Hướng dẫn cài đặt ActivityWatch (macOS Accessibility), Browser & VS Code
│
└── dashboard/                                 # [Domain 5 — Hiếu] Bảng điều khiển Trực quan hóa & Simulator
    └── streamlit_app.py                       # Dashboard kết nối trực tiếp ActivityWatch/Backend + Focus Score Simulator
```

---

## 👥 Đội Ngũ Phát Triển 5 Thành Viên (5-Member Engineering Roster)

| STT | Thành viên | Vai trò Chuyên môn | Thư mục Phụ trách | Quy ước Nhánh Git | Điểm nhấn Kỹ thuật Cốt lõi |
| :-: | :--- | :--- | :--- | :--- | :--- |
| **1** | **Hưng** | **Team Lead & Data Engineering** | [`data_pipeline/`](./data_pipeline/) | `feat/hung-*` | Kiến trúc 5 tầng Medallion, `ActivityWatchClient` con trỏ trượt, `SmartAFKCleaner`, `CrossDeviceIntervalMerger` $O(N \log N)$, Airflow DAG. |
| **2** | **Ming** | **Machine Learning & NLP Engineer** | [`ml_engine/`](./ml_engine/) | `feat/ming-*` | Phân loại 3 tầng song ngữ Việt–Anh + Active Learning, công thức toán học **Focus Score (0–100)**, K-Means, Isolation Forest, Non-Causal Insights. |
| **3** | **Khánh** | **Backend & Database Architect** | [`backend/`](./backend/) | `feat/khanh-*` | DDL 12 bảng PostgreSQL 16, khử trùng lặp `idempotency_key`, FastAPI + Redis `<50ms`, Debezium CDC, lọc PII `privacy.py` & API xóa dữ liệu GDPR. |
| **4** | **Quốc Việt** | **Mobile & Client Collector Engineer** | [`clients/`](./clients/) | `feat/quocviet-*` | Kotlin `UsageStatsManager.queryEvents()` FSM, hàng đợi SQLite offline-first + `WorkManager`, UX xin quyền minh bạch Google Play, khảo sát iOS Screen Time. |
| **5** | **Hiếu** | **Frontend Dashboard, DevOps & QA** | [`dashboard/`](./dashboard/), Docker, `.github/` | `feat/hieu-*` | Streamlit Personal Intelligence Dashboard & Focus Score Simulator, Docker Compose đa profile (`mvp` & `lakehouse`), GitHub Actions CI & Data Quality QA. |

---

## 🚀 Hướng Dẫn Khởi Chạy Nhanh (Quickstart Guide)

### Cách 1: Chạy Local MVP Trực Tiếp Trên MacBook / Linux (0 VNĐ/tháng)

Chế độ này kết nối trực tiếp với daemon **ActivityWatch** đang chạy trên máy cá nhân của bạn (`http://localhost:5600/api/0`) mà không tốn chi phí máy chủ:

```bash
# 1. Cài đặt môi trường ảo Python 3.11+ và các thư viện cần thiết
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. Sao chép cấu hình môi trường mặc định
cp .env.example .env

# 3. Chạy toàn bộ bộ kiểm thử tự động Pytest (Data Pipeline + ML Engine + FastAPI Backend)
PYTHONPATH=. pytest data_pipeline/tests ml_engine/tests backend/tests -v

# 4. (Tùy chọn) Khởi chạy dịch vụ FastAPI Backend tại http://localhost:8000
PYTHONPATH=. uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload

# 5. Khởi chạy Personal Intelligence Dashboard tại http://localhost:8501
PYTHONPATH=. streamlit run dashboard/streamlit_app.py
```

> **Cài đặt ActivityWatch trên máy cá nhân:** Tải bản chính thức tại [activitywatch.net/downloads](https://activitywatch.net/downloads/) và cấp quyền `System Settings -> Privacy & Security -> Accessibility` trên macOS theo hướng dẫn chi tiết tại [`clients/desktop_collectors/collector_setup_guide.md`](./clients/desktop_collectors/collector_setup_guide.md). Nếu chưa bật ActivityWatch, Dashboard sẽ hiển thị trạng thái kết nối trung thực kèm tab **Focus Score Formula Simulator** tương tác.

---

### Cách 2: Triển Khai Bằng Docker Compose (`mvp` & `lakehouse` Profiles)

File [`docker-compose.yml`](./docker-compose.yml) hỗ trợ 2 chế độ vận hành linh hoạt theo cấu hình RAM máy tính:

```bash
# Chế độ A — Lightweight MVP Stack (~1.2 GB RAM):
# Khởi chạy tự động PostgreSQL 16 (nạp sẵn 12 bảng schema.sql) + Redis 7 + FastAPI (8000) + Streamlit (8501)
docker compose up -d --build

# Chế độ B — Full Medallion Lakehouse Stack (~4.2 GB RAM):
# Bổ sung Apache Kafka 3.7 (KRaft mode không cần ZooKeeper) + MinIO S3 (9000/9001) + Apache Airflow (8080)
docker compose --profile lakehouse up -d --build

# Kiểm tra sức khỏe dịch vụ
curl http://localhost:8000/health
```

| Dịch vụ | Cổng Mặc định | Profile | Mô tả |
| :--- | :---: | :---: | :--- |
| **Streamlit Dashboard** | `http://localhost:8501` | `mvp` (Default) | Giao diện phân tích cá nhân, kết nối ActivityWatch & Focus Score Simulator |
| **FastAPI Swagger UI** | `http://localhost:8000/docs` | `mvp` (Default) | Tài liệu OpenAPI tương tác cho Ingestion, Analytics & Privacy API |
| **PostgreSQL 16** | `localhost:5432` | `mvp` (Default) | Cơ sở dữ liệu 12 bảng tự động khởi tạo từ `./backend/sql/schema.sql` |
| **Redis 7** | `localhost:6379` | `mvp` (Default) | Bộ đệm truy vấn tốc độ cao `< 50ms` & giới hạn tần suất (Rate Limiting) |
| **Apache Kafka (KRaft)** | `localhost:29092` | `lakehouse` | Streaming broker cho `activity.raw`, `activity.cleaned`, `analytics.events` |
| **MinIO S3 Console** | `http://localhost:9001` | `lakehouse` | Lưu trữ đối tượng Parquet chuẩn S3 cho tầng Bronze & Silver |
| **Apache Airflow UI** | `http://localhost:8080` | `lakehouse` | Điều phối trực quan DAG `medallion_pipeline_dag.py` |

---

## 🔒 Cam Kết Quyền Riêng Tư & Trung Thực Dữ Liệu (Privacy-First & Zero Mock Data)

LifeAnalytics được thiết kế bởi người học và phục vụ chính người học với **5 nguyên tắc bất khả xâm phạm**:

1. **Local-First Mặc Định:** Toàn bộ log gốc nằm trên thiết bị của người dùng (`privacy_sync_enabled = FALSE` mặc định); đồng bộ đám mây hoàn toàn là tùy chọn (*Opt-in*).
2. **Không Keylogging — Không Chụp Màn Hình:** Hệ thống chỉ đọc siêu dữ liệu thời gian cửa sổ/ứng dụng cấp hệ điều hành, tuyệt đối không ghi phím gõ, không chụp ảnh màn hình, không đọc nội dung tin nhắn hay mã nguồn.
3. **Lọc PII & Danh Sách Đen Ngay Tại Biên:** Tự động loại bỏ ứng dụng Ngân hàng, Ví điện tử, Trình quản lý mật khẩu (`1Password`, `Bitwarden`, cửa sổ ẩn danh *Incognito*) và cắt sạch OAuth token/email/SĐT khỏi URL & tiêu đề trước khi lưu trữ ([`backend/app/privacy.py`](./backend/app/privacy.py)).
4. **Quyền Xuất & Xóa Trắng Dữ Liệu 100%:** Hỗ trợ đầy đủ `GET /api/v1/privacy/export` (Data Portability) và `POST /api/v1/privacy/erase-user-data` (Right to Erasure chuẩn GDPR Điều 17 & Google Play Data Safety).
5. **Zero Mock User Data:** Kho mã nguồn tuyệt đối không chứa hồ sơ người dùng giả lập hay nhật ký hoạt động bịa đặt; mọi dữ liệu hiển thị đều đến từ trình thu thập thực tế hoặc được gắn nhãn rõ ràng là trình mô phỏng toán học (*Mathematical Formula Simulator*).

---

## 📄 Giấy Phép & Liên Kết Nhanh

- 📚 **Tài liệu Thiết kế & Nghiên cứu Toàn tập (16 Chương):** [`LIFE_ANALYTICS_MASTER_DOCUMENT.md`](./LIFE_ANALYTICS_MASTER_DOCUMENT.md)
- 🛠️ **Hướng dẫn Thiết lập Collectors trên Desktop:** [`clients/desktop_collectors/collector_setup_guide.md`](./clients/desktop_collectors/collector_setup_guide.md)
- 🗄️ **Lược đồ Cơ sở dữ liệu 12 Bảng PostgreSQL 16:** [`backend/sql/schema.sql`](./backend/sql/schema.sql)
