# LIFEANALYTICS — PERSONAL DATA INTELLIGENCE PLATFORM
## Tài Liệu Nghiên Cứu Chuyên Sâu, Đặc Tả Toán Học & Thiết Kế Kiến Trúc Toàn Hệ Thống ("Understand Your Life Through Data")

> **Phiên bản tài liệu:** `v1.0.0 — Master Engineering & Research Specification`  
> ** Kho lưu trữ chính thức (GitHub):** [`https://github.com/hungdata/LifeAnalytics`](https://github.com/hungdata/LifeAnalytics)  
> **Triết lý cốt lõi:** *Local-First · Privacy-by-Design · Deterministic Data Fusion · Explainable & Non-Causal Behavioral AI · Zero Mock User Data*  
> **Phạm vi bao phủ:** 16 Chương toàn diện nối kết 5 miền kỹ thuật chuyên sâu (**Data Engineering · Machine Learning & NLP · Backend & Database · Mobile & Client Collectors · Dashboard, DevOps & QA**) cùng Cẩm nang AI Persona thực chiến (`/prompts-chat`).

---

## Tóm Tắt Điều Hành (Executive Summary)

**LifeAnalytics – Personal Data Intelligence Platform** là nền tảng Kỹ thuật Dữ liệu và Trí tuệ Hành vi Cá nhân giúp sinh viên, lập trình viên và người lao động tri thức **thấu hiểu cuộc sống của chính mình thông qua dữ liệu thực nghiệm khách quan** thay vì những lời khuyên sáo rỗng hay ước lượng cảm tính. Hệ thống giải quyết trọn vẹn 5 bài toán kỹ thuật khó nhất của lĩnh vực *Personal Informatics*:

1. **Thu thập tự động đa nền tảng không gây ma sát (*Zero-Friction Multi-Source Telemetry*):** Kết nối trực tiếp với daemon cục bộ **ActivityWatch** (`http://localhost:5600/api/0` qua [`data_pipeline/collector/activitywatch_client.py`](./data_pipeline/collector/activitywatch_client.py)), trình duyệt (`aw-watcher-web`), IDE (`aw-watcher-vscode`) và điện thoại Android thông qua cầu nối Kotlin `MethodChannel` gọi trực tiếp `UsageStatsManager.queryEvents()` ([`UsageStatsPlugin.kt`](./clients/flutter_app/android/app/src/main/kotlin/com/lifeanalytics/app/UsageStatsPlugin.kt)) kèm hàng đợi ngoại tuyến SQLite ([`offline_sync_queue.dart`](./clients/flutter_app/lib/services/offline_sync_queue.dart)).
2. **Làm sạch Smart AFK & Hợp nhất đa thiết bị chính xác tới từng giây ($O(N \log N)$ Interval Algebra):** Khử thời gian rời máy thực sự (*True AFK*) nhưng bảo toàn thông minh các phiên học bài giảng/đọc tài liệu PDF thụ động ([`afk_cleaner.py`](./data_pipeline/cleaning/afk_cleaner.py)); đồng thời sử dụng thuật toán đường quét nén tọa độ **Sweep-Line Interval Merging $O(N \log N)$** ([`interval_merger.py`](./data_pipeline/fusion/interval_merger.py)) để hợp nhất thời gian giữa MacBook và Android mà không bao giờ cộng đúp giờ (`60 phút Laptop + 20 phút Điện thoại trùng giờ = 60 phút hoạt động thực + 20 phút gắn cờ is_multitasking_overlap`).
3. **Phân loại Ngữ nghĩa Đa tầng & Định lượng Tập trung Minh bạch:** Giải quyết bài toán siêu ứng dụng đa mục đích (*Browser / ChatGPT / YouTube Multi-Intent Problem*) bằng kiến trúc thác nước **Layer 0 Override + 3-Tier NLP Cascade** (`Regex Rules` $\rightarrow$ `Bilingual Word/Char TF-IDF + LogisticRegression` $\rightarrow$ `Multilingual MiniLM-L12-v2 Embeddings` trong [`activity_classifier.py`](./ml_engine/classifier/activity_classifier.py)), kết hợp công thức toán học **Focus Score $\in [0, 100]$** (35% Mục tiêu thời lượng · 30% Độ bền phiên sâu · 20% Độ tinh khiết chú ý · 15% Hoàn thành đầu việc trong [`focus_score.py`](./ml_engine/scoring/focus_score.py)) và hệ sinh thái 10 mô hình học máy tuân thủ nghiêm ngặt nguyên lý **Tương quan $\neq$ Nhân quả (*Correlation $\neq$ Causation*)** ([`insight_generator.py`](./ml_engine/insights/insight_generator.py)).
4. **Hạ tầng Lưu trữ Lũy đẳng 12 Bảng & Kiến trúc Hồ Dữ liệu Medallion Tiết kiệm Chi phí:** Lược đồ PostgreSQL 16 gồm 12 bảng chuẩn hóa ([`backend/sql/schema.sql`](./backend/sql/schema.sql)) với khóa lũy đẳng `idempotency_key UNIQUE`, cổng tiếp nhận FastAPI + Redis `< 50ms` ([`backend/app/main.py`](./backend/app/main.py)), luồng streaming **Apache Kafka (chế độ KRaft)** kết hợp **Debezium WAL CDC**, và luồng điều phối **Apache Airflow** Bronze $\rightarrow$ Silver $\rightarrow$ Gold ([`medallion_pipeline_dag.py`](./data_pipeline/airflow_dags/medallion_pipeline_dag.py)). Toàn bộ hệ thống hỗ trợ chạy **0 VNĐ/tháng** ngay trên MacBook cá nhân (`mvp` profile) hoặc triển khai lên Linux VPS chỉ từ **150.000 – 500.000 VNĐ/tháng** (`lakehouse` profile trong [`docker-compose.yml`](./docker-compose.yml)).
5. **Quyền riêng tư Tuyệt đối (*Privacy-First*) & Tuân thủ Chuẩn Quốc tế:** Cam kết kiến trúc **"5 KHÔNG"** (Không Keylogging, Không Chụp màn hình, Không Đọc nội dung chat/code, Không Quảng cáo, Không gửi log thô lên Cloud LLM), tích hợp bộ lọc PII đa tầng ([`backend/app/privacy.py`](./backend/app/privacy.py)), quyền xuất/xóa trắng dữ liệu chuẩn GDPR Điều 17 & 20, và luồng *Prominent In-App Disclosure* đạt chuẩn xét duyệt Google Play Console.

---

## Đội Ngũ Kỹ Sư 5 Thành Viên & Ma Trận Sở Hữu Mã Nguồn

| STT | Thành viên | Vai trò Chuyên môn | Phân hệ Mã nguồn Sở hữu | Nhánh Git Quy ước | Chương Phụ trách Chính |
| :-: | :--- | :--- | :--- | :--- | :--- |
| **1** | **Hưng** | **Team Lead & Data Engineering** | [`data_pipeline/`](./data_pipeline/) (`collector/`, `cleaning/`, `fusion/`, `airflow_dags/`, `tests/`) | `feat/hung-*` | Chương 1, 2, 3, 4 & Chương 15 (§15.1) |
| **2** | **Ming** | **Machine Learning & NLP Engineer** | [`ml_engine/`](./ml_engine/) (`classifier/`, `scoring/`, `analytics/`, `insights/`, `tests/`) | `feat/ming-*` | Chương 5, 6, 7, 8 & Chương 15 (§15.2) |
| **3** | **Khánh** | **Backend & Database Architect** | [`backend/`](./backend/) (`sql/schema.sql`, `app/schemas.py`, `app/privacy.py`, `app/main.py`, `tests/`) | `feat/khanh-*` | Chương 9, 10, 11 & Chương 15 (§15.3) |
| **4** | **Quốc Việt** | **Mobile & Client Collector Engineer** | [`clients/`](./clients/) (`flutter_app/`, Kotlin `UsageStatsPlugin.kt`, `desktop_collectors/`) | `feat/quocviet-*` | Chương 12 & Chương 15 (§15.4) |
| **5** | **Hiếu** | **Frontend Dashboard, DevOps & QA** | [`dashboard/`](./dashboard/), [`docker-compose.yml`](./docker-compose.yml), [`Dockerfile.backend`](./Dockerfile.backend), [`.github/workflows/ci.yml`](./.github/workflows/ci.yml) | `feat/hieu-*` | Chương 13, 14 & Chương 15 (§15.5) |

---

## Mục Lục Toàn Diện (Clickable Table of Contents — Chương 1 → Chương 16)

- **[PHẦN I: TẦM NHÌN SẢN PHẨM, THU THẬP ĐA NGUỒN, HỢP NHẤT DỮ LIỆU & KIẾN TRÚC DATA ENGINEERING (DOMAIN 1 — HƯNG)](#phần-i-tầm-nhìn-sản-phẩm-thu-thập-đa-nguồn-hợp-nhất-dữ-liệu--kiến-trúc-data-engineering-domain-1--hưng)**
  - **[Chương 1: Tầm Nhìn Điều Hành — LifeAnalytics: Understand Your Life Through Data](#chương-1-tầm-nhìn-điều-hành--lifeanalytics-understand-your-life-through-data)**
  - **[Chương 2: Ma Trận Toàn Diện 11 Nguồn Dữ Liệu & Kỹ Thuật Thu Thập Desktop qua ActivityWatch](#chương-2-ma-trận-toàn-diện-11-nguồn-dữ-liệu--kỹ-thuật-thu-thập-desktop-qua-activitywatch)**
  - **[Chương 3: Đại Số Khoảng Thời Gian — Làm Sạch Smart AFK & Hợp Nhất Đa Thiết Bị Sweep-Line O(N log N)](#chương-3-đại-số-khoảng-thời-gian--làm-sạch-smart-afk--hợp-nhất-đa-thiết-bị-sweep-line-on-log-n)**
  - **[Chương 4: Kiến Trúc Hệ Thống 5 Tầng Medallion Lakehouse, Chi Phí Hạ Tầng, Giá Trị CV & Playbook Thành Viên 1 (Hưng)](#chương-4-kiến-trúc-hệ-thống-5-tầng-medallion-lakehouse-chi-phí-hạ-tầng-giá-trị-cv--playbook-thành-viên-1-hưng)**
    - [5.4. Playbook Chi Tiết Cho Thành Viên 1 — Hưng (Team Lead & Data Engineering)](#54-playbook-chi-tiết-cho-thành-viên-1--hưng-team-lead--data-engineering)
- **[PHẦN II: TRÍ TUỆ NHÂN TẠO, XỬ LÝ NGÔN NGỮ TỰ NHIÊN & MÔ HÌNH HÓA HÀNH VI (DOMAIN 2 — MING)](#phần-ii-trí-tuệ-nhân-tạo-xử-lý-ngôn-ngữ-tự-nhiên--mô-hình-hóa-hành-vi-domain-2--ming)**
  - **[Chương 5: Hệ Thống Phân Loại Hoạt Động 3 Tầng (3-Tier Classification) & Học Chủ Động Cá Nhân Hóa (Active Learning)](#chương-5-hệ-thống-phân-loại-hoạt-động-3-tầng-3-tier-classification--học-chủ-động-cá-nhân-hóa-active-learning)**
  - **[Chương 6: Phân Tích Hành Vi Học Tập Dài Hạn (30–90 Ngày), Kiểm Định Thống Kê & Ma Trận Nhiệt 7x24](#chương-6-phân-tích-hành-vi-học-tập-dài-hạn-3090-ngày-kiểm-định-thống-kê--ma-trận-nhiệt-7x24)**
  - **[Chương 7: Hệ Sinh Thái 10 Mô Hình Học Máy & Trí Tuệ Nhân Tạo Cốt Lõi trong LifeAnalytics](#chương-7-hệ-sinh-thái-10-mô-hình-học-máy--trí-tuệ-nhân-tạo-cốt-lõi-trong-lifeanalytics)**
  - **[Chương 8: Đặc Tả Toán Học Chỉ Số Tập Trung Focus Score (0–100) & Playbook Thành Viên 2 (Ming)](#chương-8-đặc-tả-toán-học-chỉ-số-tập-trung-focus-score-0100--playbook-thành-viên-2-ming)**
    - [4.5. Playbook Chi Tiết Cho Thành Viên 2 — Ming (Machine Learning & NLP Engineer)](#45-playbook-chi-tiết-cho-thành-viên-2--ming-machine-learning--nlp-engineer)
    - [5.4. Điểm nhấn Giá trị Hồ sơ Năng lực (Measurable CV / Resume Impact cho Ming)](#54-điểm-nhấn-giá-trị-hồ-sơ-năng-lực-measurable-cv--resume-impact-cho-ming)
- **[PHẦN III: KIẾN TRÚC CƠ SỞ DỮ LIỆU 12 BẢNG, FASTAPI BACKEND & BẢO MẬT PRIVACY-FIRST (DOMAIN 3 — KHÁNH)](#phần-iii-kiến-trúc-cơ-sở-dữ-liệu-12-bảng-fastapi-backend--bảo-mật-privacy-first-domain-3--khánh)**
  - **[Chương 9: Kiến Trúc Cơ Sở Dữ Liệu Toàn Diện (12 Bảng PostgreSQL 16, Idempotency & OLTP vs. OLAP ClickHouse)](#chương-9-kiến-trúc-cơ-sở-dữ-liệu-toàn-diện-12-bảng-postgresql-16-idempotency--oltp-vs-olap-clickhouse)**
  - **[Chương 10: Thiết Kế Tầng Tiếp Nhận & Truy Vấn FastAPI, Redis Sub-50ms & Kafka / Debezium CDC](#chương-10-thiết-kế-tầng-tiếp-nhận--truy-vấn-fastapi-redis-sub-50ms--kafka--debezium-cdc)**
  - **[Chương 11: Kỹ Thuật Bảo Mật Quyền Riêng Tư Privacy-First, Tuân Thủ GDPR / Google Play & Playbook Thành Viên 3 (Khánh)](#chương-11-kỹ-thuật-bảo-mật-quyền-riêng-tư-privacy-first-tuân-thủ-gdpr--google-play--playbook-thành-viên-3-khánh)**
    - [3.3.5. Playbook Chi Tiết Cho Thành Viên 3 — Khánh (Backend & Database Architect)](#335-playbook-chi-tiết-cho-thành-viên-3--khánh-backend--database-architect)
- **[PHẦN IV: THU THẬP DỮ LIỆU DI ĐỘNG ANDROID, KHẢO SÁT KHẢ THI iOS SCREEN TIME & HỆ SINH THÁI CLIENT COLLECTORS (DOMAIN 4 — QUỐC VIỆT)](#phần-iv-thu-thập-dữ-liệu-di-động-android-khảo-sát-khả-thi-ios-screen-time--hệ-sinh-thái-client-collectors-domain-4--quốc-việt)**
  - **[Chương 12: Thu Thập Dữ Liệu Android (`UsageStatsManager`), Khả Thi iOS `Screen Time API`, Đa Nguồn Collectors & Playbook Thành Viên 4 (Quốc Việt)](#chương-12-thu-thập-dữ-liệu-android-usagestatsmanager-khả-thi-ios-screen-time-api-đa-nguồn-collectors--playbook-thành-viên-4-quốc-việt)**
    - [12.1. Kỹ Thuật Thu Thập Dữ Liệu Di Động Trên Android (Flutter + Kotlin `UsageStatsManager`)](#121-kỹ-thuật-thu-thập-dữ-liệu-di-động-trên-android-flutter--kotlin-usagestatsmanager)
    - [12.2. Khảo Sát Khả Thi Trên iOS & Lộ Trình R&D (iOS Feasibility & Screen Time API Deep Dive)](#122-khảo-sát-khả-thi-trên-ios--lộ-trình-rd-ios-feasibility--screen-time-api-deep-dive)
    - [12.3. Hệ Sinh Thái Đa Nguồn Client Collectors (Multi-Source Client Collectors Ecosystem)](#123-hệ-sinh-thái-đa-nguồn-client-collectors-multi-source-client-collectors-ecosystem)
    - [12.4. Hợp Đồng Giao Tiếp Dữ Liệu (Payload Contracts) & Playbook Chi Tiết Cho Thành Viên 4 — Quốc Việt](#124-hợp-đồng-giao-tiếp-dữ-liệu-payload-contracts--playbook-chi-tiết-cho-thành-viên-4--quốc-việt)
- **[PHẦN V: UI/UX DASHBOARD, HẠ TẦNG DEVOPS/QA/MLOPS & LỘ TRÌNH THỰC THI 12 TUẦN (DOMAIN 5 — HIẾU)](#phần-v-uiux-dashboard-hạ-tầng-devopsqamlops--lộ-trình-thực-thi-12-tuần-domain-5--hiếu)**
  - **[Chương 13: Thiết Kế UI/UX Personal Intelligence Dashboard & Hạ Tầng DevOps, Docker Đa Cấu Hình, Data Quality QA & MLOps](#chương-13-thiết-kế-uiux-personal-intelligence-dashboard--hạ-tầng-devops-docker-đa-cấu-hình-data-quality-qa--mlops)**
    - [13.1. Thiết Kế UI/UX cho Personal Intelligence Dashboard (Từ Streamlit MVP đến Next.js Production)](#131-thiết-kế-uiux-cho-personal-intelligence-dashboard-từ-streamlit-mvp-đến-nextjs-production)
    - [13.2. Kiến Trúc DevOps, Containerization, Data Quality QA & MLOps](#132-kiến-trúc-devops-containerization-data-quality-qa--mlops)
  - **[Chương 14: Lộ Trình Thực Thi Tổng Thể 12 Tuần (26 Tasks Cụ Thể), Ma Trận RACI, Quy Trình Git Nhóm & Playbook Thành Viên 5 (Hiếu)](#chương-14-lộ-trình-thực-thi-tổng-thể-12-tuần-26-tasks-cụ-thể-ma-trận-raci-quy-trình-git-nhóm--playbook-thành-viên-5-hiếu)**
    - [5.3.5. Playbook Chi Tiết Cho Thành Viên 5 — Hiếu (Frontend Dashboard, DevOps & QA)](#535-playbook-chi-tiết-cho-thành-viên-5--hiếu-frontend-dashboard-devops--qa)
    - [5.4.1. Sứ mệnh Kỹ thuật & Phạm vi Sở hữu](#541-sứ-mệnh-kỹ-thuật--phạm-vi-sở-hữu)
    - [5.4.2. Lịch trình Tác chiến Cá nhân của Hiếu qua 12 Tuần](#542-lịch-trình-tác-chiến-cá-nhân-của-hiếu-qua-12-tuần)
    - [5.4.3. Điểm Giao tiếp Kỹ thuật (Integration Contracts) Giữa Hiếu và 4 Đồng Đội](#543-điểm-giao-tiếp-kỹ-thuật-integration-contracts-giữa-hiếu-và-4-đồng-đội)
    - [5.4.4. Bộ Chỉ số Định lượng Giá trị Hồ sơ Năng lực (Quantifiable CV Impact Metrics cho Hiếu)](#544-bộ-chỉ-số-định-lượng-giá-trị-hồ-sơ-năng-lực-quantifiable-cv-impact-metrics-cho-hiếu)
- **[PHẦN VI: CẨM NANG AI PERSONA THỰC CHIẾN (`/prompts-chat`) & TÀI LIỆU THAM KHẢO TOÀN HỆ THỐNG](#phần-vi-cẩm-nang-ai-persona-thực-chiến-prompts-chat--tài-liệu-tham-khảo-toàn-hệ-thống)**
  - **[Chương 15: Cẩm Nang AI Persona Thực Chiến Cho Đội Ngũ 5 Thành Viên LifeAnalytics (Trích Xuất Nguyên Bản Từ `/prompts-chat`)](#chương-15-cẩm-nang-ai-persona-thực-chiến-cho-đội-ngũ-5-thành-viên-lifeanalytics-trích-xuất-nguyên-bản-từ-prompts-chat)**
    - [15.0. Tổng Quan Ma Trận Phân Bổ AI Persona Theo Thành Viên](#150-tổng-quan-ma-trận-phân-bổ-ai-persona-theo-thành-viên)
    - [15.1. Bộ AI Persona Dành Cho Thành Viên 1 — Hưng (Team Lead & Data Engineering — `data_pipeline/`)](#151-bộ-ai-persona-dành-cho-thành-viên-1--hưng-team-lead--data-engineering--data_pipeline)
    - [15.2. Bộ AI Persona Dành Cho Thành Viên 2 — Ming (Machine Learning & NLP Engineer — `ml_engine/`)](#152-bộ-ai-persona-dành-cho-thành-viên-2--ming-machine-learning--nlp-engineer--ml_engine)
    - [15.3. Bộ AI Persona Dành Cho Thành Viên 3 — Khánh (Backend & Database Architect — `backend/`)](#153-bộ-ai-persona-dành-cho-thành-viên-3--khánh-backend--database-architect--backend)
    - [15.4. Bộ AI Persona Dành Cho Thành Viên 4 — Quốc Việt (Mobile & Client Collector Engineer — `clients/`)](#154-bộ-ai-persona-dành-cho-thành-viên-4--quốc-việt-mobile--client-collector-engineer--clients)
    - [15.5. Bộ AI Persona Dành Cho Thành Viên 5 — Hiếu (Frontend Dashboard, DevOps & QA — `dashboard/`, Docker, CI/CD)](#155-bộ-ai-persona-dành-cho-thành-viên-5--hiếu-frontend-dashboard-devops--qa--dashboard-docker-cicd)
    - [15.6. Quy Trình Phối Hợp AI Pair-Programming An Toàn Giữa 5 Thành Viên](#156-quy-trình-phối-hợp-ai-pair-programming-an-toàn-giữa-5-thành-viên)
  - **[Chương 16: Hệ Thống Tài Liệu Tham Khảo Chính Thức & Bản Đồ Mã Nguồn Thực Thi](#chương-16-hệ-thống-tài-liệu-tham-khảo-chính-thức--bản-đồ-mã-nguồn-thực-thi)**

---

# PHẦN I: TẦM NHÌN SẢN PHẨM, THU THẬP ĐA NGUỒN, HỢP NHẤT DỮ LIỆU & KIẾN TRÚC DATA ENGINEERING (DOMAIN 1 — HƯNG)

> **Phụ trách kỹ thuật:** Thành viên 1 — **Hưng (Team Lead & Data Engineering)**
> **Phân hệ mã nguồn sở hữu:**
> - [`data_pipeline/collector/activitywatch_client.py`](./data_pipeline/collector/activitywatch_client.py) — Bộ thu thập sự kiện thời gian thực từ ActivityWatch REST API (`localhost:5600`) theo cơ chế con trỏ cửa sổ tăng dần (*Incremental Time-Window Cursor*).
> - [`data_pipeline/cleaning/afk_cleaner.py`](./data_pipeline/cleaning/afk_cleaner.py) — Bộ làm sạch dữ liệu chuẩn hóa múi giờ (`UTC` $\leftrightarrow$ `Asia/Ho_Chi_Minh`), khử trùng lặp heartbeat, đối soát dữ liệu đến trễ (*Watermark Reconciliation*) và thuật toán **Smart AFK Subtraction** bảo toàn học tập thụ động (*Passive Learning Whitelist*).
> - [`data_pipeline/fusion/interval_merger.py`](./data_pipeline/fusion/interval_merger.py) — Bộ hợp nhất dữ liệu đa thiết bị bằng thuật toán đường quét **Sweep-Line Interval Merging** $O(N \log N)$, kết nối thời gian (*Temporal Join*) giữa MacBook & Android, phát hiện đa nhiệm xao nhãng (`is_multitasking_overlap`) và gom cụm phiên tập trung (`focus_sessions`).
> - [`data_pipeline/airflow_dags/medallion_pipeline_dag.py`](./data_pipeline/airflow_dags/medallion_pipeline_dag.py) — Bản thiết kế luồng điều phối Apache Airflow chuẩn kiến trúc hồ dữ liệu **Medallion (Bronze $\rightarrow$ Silver $\rightarrow$ Gold)**.
> - [`data_pipeline/tests/test_pipeline.py`](./data_pipeline/tests/test_pipeline.py) — Bộ kiểm thử tự động `pytest` xác minh toàn bộ bất biến toán học trên khoảng thời gian.

---

## Chương 1: Tầm Nhìn Điều Hành — LifeAnalytics: Understand Your Life Through Data

### 1.1. Bài toán cốt lõi: Tại sao sự tự nhận thức dựa trên dữ liệu thực nghiệm vượt trội hoàn toàn so với lời khuyên AI chung chung?

Trong kỷ nguyên bùng nổ của các mô hình ngôn ngữ lớn (LLM), bất kỳ sinh viên hay kỹ sư phần mềm nào cũng có thể đặt câu hỏi: *"Làm sao để tôi học tập hiệu quả hơn và bớt xao nhãng?"*. Tuy nhiên, mọi trợ lý AI hội thoại thông thường đều mắc phải **điểm mù ngữ cảnh hành vi (Behavioral Context Blindness)**: chúng không hề có dữ liệu đo đạc thực nghiệm về nhịp sinh học, thói quen chuyển đổi ngữ cảnh (*context switching*), hay cơ chế gây xao nhãng đặc thù của chính người dùng đó. Hệ quả là người dùng chỉ nhận được những lời khuyên sáo rỗng mang tính trung bình cộng như *"Hãy áp dụng phương pháp Pomodoro 25 phút"*, *"Hãy tắt thông báo điện thoại"*, hoặc *"Hãy dậy lúc 5 giờ sáng"*.

Thực tế kỹ thuật hành vi chỉ ra 3 sai lệch nhận thức nghiêm trọng khi con người tự đánh giá thời gian của mình mà không có hệ thống đo lường khách quan (*Self-Report Bias*):

1. **Ảo tưởng hiện diện tại bàn học (Desk-Presence Illusion):** Một sinh viên ngồi trước MacBook từ `19:00` đến `23:00` (4 tiếng đồng hồ) thường tự ghi nhận mình đã học 4 tiếng. Nhưng khi đối chiếu log phần cứng từ `aw-watcher-afk` và `UsageStatsManager` trên Android, dữ liệu thực tế bóc tách rõ: 45 phút rời bàn ăn tối (*True AFK*), 35 phút cầm điện thoại lướt TikTok song song khi màn hình VS Code vẫn mở sáng (*Multitasking Overlap*), và 14 lần chuyển tab qua mạng xã hội làm vỡ vụn trạng thái tập trung sâu (*Deep Work Fragmentation*). Thời gian học ròng không gián đoạn (*Pure Uninterrupted Focus*) thực chất chỉ đạt **112 phút**, không phải 240 phút.
2. **Sai lệch đồng hồ sinh học cá nhân (Chronotype Mismatch):** Lời khuyên đại trà khuyến khích học sáng sớm, nhưng phân tích chuỗi thời gian 60 ngày trên dữ liệu cá nhân có thể chứng minh một kỹ sư đạt hiệu suất biên dịch code cao nhất và tỷ lệ gián đoạn thấp nhất trong khung giờ `20:30 – 23:15`, trong khi khung `08:00 – 09:30` có mật độ đọc tin tức/mạng xã hội cao gấp 2.8 lần.
3. **Đứt gãy vòng lặp phản hồi mục tiêu (Open-Loop Goal Failure):** Các ứng dụng ghi chú mục tiêu truyền thống (Notion, Todoist) chỉ lưu **ý định (Intent)** mà không tự động đối soát với **hành vi thực thi (Actual Execution)**. Khi người dùng đặt mục tiêu *"Học Hệ phân tán 15 giờ/tuần"*, họ không biết đến thứ Năm mình mới đạt 4.2 giờ thực tế và cần điều chỉnh lịch trình như thế nào.

**LifeAnalytics – Personal Data Intelligence Platform ("Understand Your Life Through Data")** ra đời để giải quyết triệt để khoảng trống này. Thay vì là một ứng dụng nhắc việc thủ công hay một chatbot khuyên nhủ cảm tính, LifeAnalytics được kiến trúc như một **Nền tảng Kỹ thuật Dữ liệu & Trí tuệ Hành vi Cá nhân (Personal Data Engineering & Behavioral Intelligence Platform)** theo triết lý *Local-First, Privacy-First*:

| Tiêu chí đối chiếu | Lời khuyên AI chung chung / App To-Do truyền thống | LifeAnalytics – Personal Data Intelligence Platform |
| :--- | :--- | :--- |
| **Nguồn đầu vào** | Cảm nhận chủ quan, trí nhớ ước lượng của người dùng | Telemetry thực nghiệm tự động từ Desktop OS, Browser, IDE, Android `UsageStatsManager` |
| **Độ chính xác thời gian** | Sai số ước lượng 35% – 60% do chồng lấp và quên giờ nghỉ | Độ chính xác tới từng giây nhờ **Smart AFK Subtraction** & **Sweep-Line Cross-Device Fusion** |
| **Xử lý đa thiết bị** | Cộng dồn ngây thơ (60p laptop + 20p điện thoại = 80p sai lệch) | Hợp nhất khoảng thời gian thực tế: **60p tổng active** + gắn nhãn **20p `is_multitasking_overlap`** |
| **Phân loại ngữ cảnh** | Gắn cứng theo tên ứng dụng (mở Chrome/YouTube không rõ học hay chơi) | Phân loại 3 tầng (**Rule $\rightarrow$ TF-IDF + LogReg $\rightarrow$ Multilingual Embedding**) + Học chủ động từ phản hồi người dùng |
| **Đầu ra thông minh** | Lời khuyên tĩnh, khẩu hiệu động viên chung chung | **Focus Score (0–100)** minh bạch toán học, phát hiện khung giờ vàng, cảnh báo bất thường & tương quan thống kê phi nhân quả |
| **Quyền riêng tư** | Đẩy văn bản nhạy cảm lên đám mây bên thứ ba | **Local-First**: làm sạch PII ngay tại thiết bị, không keylogger, không chụp màn hình, kiểm soát xóa/xuất dữ liệu 100% |

### 1.2. Hành trình Trải nghiệm Sản phẩm (UI/UX Product Walkthrough)

Trải nghiệm của người dùng trên LifeAnalytics được thiết kế theo nguyên lý **"Thu thập vô hình — Kiểm soát minh bạch — Phân tích hành động được" (Zero-Friction Capture, Transparent Control, Actionable Insight)**:

1. **Bước 1 — Thiết lập Local-First trong 3 phút (Onboarding & Privacy Consent):**
   - Trên máy tính (macOS/Windows/Linux), người dùng khởi chạy daemon mã nguồn mở **ActivityWatch** (`localhost:5600`) cùng tiện ích `aw-watcher-web` trên trình duyệt và `aw-watcher-vscode` trong IDE.
   - Trên điện thoại Android, người dùng mở ứng dụng Flutter **LifeAnalytics Mobile**, đọc màn hình **Explicit Privacy Disclosure** giải thích rõ ứng dụng chỉ đọc siêu dữ liệu thời gian tiền cảnh (`ACTIVITY_RESUMED` / `ACTIVITY_PAUSED`), tuyệt đối không đọc nội dung tin nhắn hay bàn phím, sau đó cấp quyền `PACKAGE_USAGE_STATS` và bật danh sách loại trừ tự động các ứng dụng ngân hàng/mật khẩu.
2. **Bước 2 — Hoạt động tự động hoàn toàn trong nền (Zero-Effort Daily Tracking):**
   - Suốt ngày làm việc, người dùng học bài giảng trên Coursera, đọc tài liệu PDF, viết code trên VS Code và đôi lúc cầm điện thoại trả lời tin nhắn hoặc lướt mạng xã hội. Toàn bộ luồng sự kiện được chuẩn hóa định danh bất biến `event_uid`, khử AFK thông minh (không cắt nhầm lúc đang chăm chú xem video bài giảng không chạm chuột) và đồng bộ gia tăng (*Incremental Sync*).
3. **Bước 3 — Khám phá Bảng điều khiển Trí tuệ Cá nhân (Personal Intelligence Dashboard):**
   - Cuối ngày hoặc cuối tuần, người dùng mở Dashboard trực quan và quan sát ngay 4 chỉ số cốt lõi ở tầng Overview KPIs: **Tổng giờ Học & Lập trình ròng**, **Điểm Tập Trung Focus Score (0–100)**, **Phiên Deep Work dài nhất**, và **Tỷ lệ hoàn thành Mục tiêu Ngày/Tuần**.
   - Trên trục **Unified Cross-Device Timeline**, người dùng nhìn thấy trực quan dải thời gian hợp nhất giữa MacBook và Android, trong đó các đoạn vừa mở tài liệu trên máy tính vừa lướt mạng xã hội trên điện thoại được tô nổi bằng dải cảnh báo `Multitasking Overlap`.
   - Trên **Bản đồ nhiệt 7x24 (Study Heatmap)** và **Focus Score Simulator**, người dùng kéo thanh trượt giả lập ("Nếu tôi giảm 30 phút mạng xã hội buổi tối và tăng độ dài phiên tập trung trung bình từ 22 phút lên 40 phút thì Focus Score thay đổi ra sao?") để hiểu trực tiếp cơ chế toán học đằng sau điểm số.
4. **Bước 4 — Sửa nhãn 1-Click & Huấn luyện Cá nhân hóa (Human-in-the-Loop Active Learning):**
   - Nếu một tab Chrome có tiêu đề mơ hồ bị phân loại chưa chuẩn, người dùng chỉ cần nhấp 1 lần để đổi nhãn sang `Education` hoặc `Personal`. Sự kiện phản hồi được ghi vào bảng `classification_feedback`, lập tức ghi đè ưu tiên cho các lần xuất hiện sau và đưa vào tập huấn luyện lại mô hình NLP cá nhân hóa.

### 1.3. Lộ trình Tiến hóa Sản phẩm Dài hạn (V1.0 $\rightarrow$ V5.0)

Kiến trúc dữ liệu của LifeAnalytics được thiết kế mở rộng theo chiều ngang ngay từ ngày đầu tiên để tiến hóa qua 5 thế hệ sản phẩm mà không phải đập đi xây lại tầng lưu trữ:

- **V1.0 — Study & Deep Focus Analytics (MVP Trọng tâm — Tuần 1 đến Tuần 12):**
  Tập trung giải quyết sắc bén bài toán cốt lõi nhất của sinh viên & kỹ sư: đo lường chính xác thời gian Học tập / Lập trình thực tế trên Desktop + Android, khử nhiễu Smart AFK, hợp nhất đa thiết bị không trùng lặp, phân loại hoạt động 3 tầng, tính toán **Focus Score (0–100)** và cung cấp Dashboard phân tích hành vi chuyên sâu.
- **V2.0 — Holistic Productivity & Planned-vs-Actual Execution:**
  Tích hợp hai chiều với **Google Calendar API**, Notion, GitHub Commits và Linear/Jira. Hệ thống tính toán chỉ số **Schedule Adherence Ratio** (độ lệch giữa lịch học dự kiến trên Calendar và hành vi thực thi thực tế trên máy tính), đo chi phí chuyển đổi ngữ cảnh (*Context-Switching Cost*) giữa các dự án phần mềm.
- **V3.0 — Health, Sleep & Biometric Correlation:**
  Đồng bộ dữ liệu giấc ngủ, nhịp tim biến thiên (HRV), số bước chân và vận động từ **Google Health Connect** và **Apple HealthKit**, kết hợp check-in tâm trạng/năng lượng nhanh (1–5 điểm). Khai phá các quy luật tương quan trễ (*Time-Lagged Correlation*), ví dụ: chất lượng giấc ngủ đêm $t-1$ dưới 6.5 giờ ảnh hưởng như thế nào đến độ sụt giảm Focus Score vào chiều hôm sau $t$.
- **V4.0 — Personal Financial & Digital ROI Analytics:**
  Kết nối nhật ký chi tiêu cá nhân và danh mục gói thuê bao số (*Digital Subscriptions*). Cho phép tính toán **Chi phí thực trên mỗi giờ sử dụng hiệu quả (Cost per Effective Hour)** cho các khóa học, công cụ AI, dịch vụ giải trí, đồng thời phát hiện tương quan giữa trạng thái căng thẳng/thức khuya và hành vi mua sắm bộc phát.
- **V5.0 — Proactive Personal AI Assistant & Behavioral Digital Twin:**
  Xây dựng Trợ lý AI Cá nhân vận hành trên kho tri thức hành vi lịch sử 365 ngày (Local RAG + Time-Series Forecasting + Contextual Bandits), có khả năng dự báo sớm nguy cơ kiệt sức (*Burnout Early Warning*) và tự động đề xuất lịch học tối ưu cá nhân hóa sát với đồng hồ sinh học thật của người dùng.

---

## Chương 2: Ma Trận Toàn Diện 11 Nguồn Dữ Liệu & Kỹ Thuật Thu Thập Desktop qua ActivityWatch

### 2.0. Ma Trận Tổng Thể 11 Nguồn Dữ Liệu (11-Data-Source Matrix)

Để xây dựng bức tranh 360 độ về đời sống số và đời sống thực của người dùng mà không gây mệt mỏi vì nhập liệu thủ công (*Tracking Fatigue*), LifeAnalytics phân tầng rõ rệt 11 nguồn dữ liệu theo cơ chế thu thập, mức độ tự động hóa, kiểm soát quyền riêng tư và lộ trình ưu tiên:

| # | Nguồn dữ liệu (Data Source) | Tín hiệu thu thập cốt lõi (Key Telemetry Signals) | Cơ chế & Giao thức thu thập (Collection Mechanism) | Mức độ tự động hóa | Độ nhạy cảm & Xử lý Privacy | Ưu tiên lộ trình |
| :-: | :--- | :--- | :--- | :--- | :--- | :-: |
| **1** | **Desktop Agent (`ActivityWatch`)** | Tên ứng dụng (`app`), tiêu đề cửa sổ (`title`), trạng thái bàn phím/chuột (`afk` / `not-afk`), thời lượng (`duration_sec`) | Daemon nền `aw-server` (`localhost:5600/api/0`) + `aw-watcher-window` & `aw-watcher-afk` qua OS Accessibility API | **100% Tự động** (Passive Daemon) | **Cao** — Lọc danh sách đen ứng dụng nhạy cảm, cắt chuỗi PII/email/path mật trên `title` trước khi đồng bộ | **MVP (V1.0)** |
| **2** | **Android Usage Collector** | `packageName`, sự kiện chuyển trạng thái `ACTIVITY_RESUMED` / `ACTIVITY_PAUSED`, dấu thời gian mili-giây | Flutter + Kotlin `MethodChannel` gọi `UsageStatsManager.queryEvents()` + hàng đợi ngoại tuyến SQLite & `WorkManager` | **100% Tự động** (Sau khi cấp quyền 1 lần) | **Cao** — Loại trừ hoàn toàn app Ngân hàng, Ví điện tử, Trình quản lý mật khẩu ngay trên thiết bị | **MVP (V1.0)** |
| **3** | **Browser Extension (`aw-watcher-web`)** | Tên miền (`domain`), đường dẫn URL đã làm sạch, tiêu đề tab trình duyệt, trạng thái audible/incognito | WebExtension trên Chrome/Brave/Edge/Firefox đẩy heartbeat trực tiếp về `localhost:5600` | **100% Tự động** (Passive Extension) | **Rất cao** — Bỏ qua hoàn toàn cửa sổ Ẩn danh (*Incognito*), tước bỏ query token/OAuth/session khỏi URL | **MVP (V1.0)** |
| **4** | **VS Code Extension (`aw-watcher-vscode`)** | Tên workspace/project, tên file (basename), ngôn ngữ lập trình (`language`), nhánh Git | VS Code Extension API lắng nghe editor focus & gửi heartbeat về bucket `aw-watcher-vscode_*` | **100% Tự động** (Passive IDE Hook) | **Trung bình** — Chỉ lưu tên project và basename tệp tin, ẩn đường dẫn thư mục tuyệt đối chứa bí mật | **MVP (V1.0)** |
| **5** | **Study Classification & Feedback** | Nhãn phân loại 7 nhóm (`Education`, `Coding`, `Social Media`...) + bản ghi người dùng sửa nhãn (`classification_feedback`) | Pipeline ML 3 tầng tự động gán nhãn; UI Dashboard hỗ trợ 1-click override lưu vào PostgreSQL | **Bán tự động** (Auto-Label + Active Learning) | **Thấp** — Chỉ lưu vector đặc trưng/quy tắc ánh xạ thuộc sở hữu riêng của từng `user_id` | **MVP (V1.0)** |
| **6** | **User Goals (`user_goals`)** | Mục tiêu giờ học mỗi ngày/tuần, giới hạn tối đa mạng xã hội, mục tiêu chuỗi ngày liên tiếp (*streak*) | Form cấu hình mục tiêu trên Dashboard/Mobile App gọi REST API `/api/v1/goals` + CDC qua Debezium | **Chủ động cấu hình** (Thiết lập định kỳ) | **Thấp** — Dữ liệu cấu hình mục tiêu cá nhân lưu nội bộ | **MVP (V1.0)** |
| **7** | **Google Calendar API** | Khung giờ sự kiện đã lên lịch (`summary`, `start`, `end`, loại lịch Học tập/Họp/Thi cử) | OAuth 2.0 Read-Only (`calendar.events.readonly`) đồng bộ qua `syncToken` gia tăng | **95% Tự động** (Sau OAuth 1 lần) | **Trung bình** — Chỉ đọc khung giờ & nhóm lịch người dùng chọn, không ghi sửa lịch | **Phase 2 (V2.0)** |
| **8** | **Health / Sleep Telemetry** | Giờ đi ngủ, giờ thức dậy, tổng thời lượng ngủ, các pha ngủ (REM/Deep/Light), chỉ số phục hồi | Google Health Connect (Android) / Apple HealthKit (iOS) hoặc form xác nhận giờ ngủ buổi sáng | **Tự động** (Wearable) / **Bán tự động** | **Cao (Dữ liệu sức khỏe)** — Mã hóa chuẩn TLS/AES, không bao giờ chia sẻ cho bên thứ ba | **Phase 3 (V3.0)** |
| **9** | **Steps & Physical Activity** | Tổng số bước chân theo giờ/ngày, quãng đường di chuyển, số phút vận động thể chất | Cảm biến `TYPE_STEP_COUNTER` / Health Connect / HealthKit đồng bộ nền định kỳ | **100% Tự động** (Passive Sensor) | **Thấp – Trung bình** — Chỉ thu thập số đếm bước chân, tuyệt đối không thu thập tọa độ GPS vị trí | **Phase 3 (V3.0)** |
| **10** | **Mood & Energy Check-in** | Điểm năng lượng tinh thần (1–5), mức độ căng thẳng (1–5), thẻ ngữ cảnh ngắn (ví dụ: *Thi cử*, *Deadline*) | Micro-prompt 3 giây trên Dashboard/Mobile vào cuối buổi tối (tùy chọn không bắt buộc) | **Thủ công tối giản** (< 5 giây/lần) | **Cao** — Nhật ký cảm xúc riêng tư, hỗ trợ xóa vĩnh viễn tức thời | **Phase 3 (V3.0)** |
| **11** | **Personal Expenses** | Số tiền giao dịch, danh mục chi tiêu (Sách vở, Ăn uống, Khóa học, Giải trí), thời điểm phát sinh | Nhập nhanh qua mẫu CSV sao kê chuẩn hóa hoặc Quick-Entry Widget trên ứng dụng | **Bán tự động** (CSV Import / Quick Input) | **Rất cao** — Tuyệt đối không lưu số thẻ hay thông tin đăng nhập ngân hàng; ẩn danh hóa mã giao dịch | **Phase 4 (V4.0)** |

> [!IMPORTANT]
> **Nguyên tắc kỷ luật phạm vi MVP (Scope Discipline):** Trong 12 tuần đầu tiên (V1.0), đội ngũ 5 thành viên tập trung hoàn thiện xuất sắc **6 nguồn dữ liệu đầu tiên (#1 đến #6)**. Việc chuẩn hóa schema cơ sở dữ liệu và luồng sự kiện ngay từ V1.0 giúp các nguồn #7 đến #11 ở V2.0–V4.0 chỉ cần cắm thêm *Collector Adapter* mới vào cùng chuẩn sự kiện mà không phải thay đổi kiến trúc lõi.

---

### 2.4. Chuyên Sâu Kỹ Thuật Thu Thập Desktop qua ActivityWatch (`localhost:5600`)

### 3.1. Kiến trúc Nội tại của ActivityWatch (`localhost:5600`) và Hệ sinh thái Watchers

Thay vì tự viết lại daemon theo dõi cửa sổ cấp thấp cho từng hệ điều hành (vốn tốn hàng tháng xử lý lỗi rò rỉ bộ nhớ trên Win32 API, X11/Wayland và macOS Cocoa), LifeAnalytics đứng trên vai nền tảng mã nguồn mở kiểm chứng thực tế **ActivityWatch**. Kiến trúc tại máy trạm người dùng bao gồm:

1. **Local REST & Storage Server (`aw-server` / `aw-server-rust`):**
   Chạy hoàn toàn cục bộ tại địa chỉ `http://localhost:5600/api/0`, lắng nghe kết nối loopback (`127.0.0.1`), lưu trữ sự kiện thô vào cơ sở dữ liệu SQLite cục bộ. Không một byte dữ liệu nào rời khỏi máy tính nếu bộ đồng bộ của LifeAnalytics không được người dùng kích hoạt.
2. **Bốn tiến trình Watcher chuyên biệt:**
   - `aw-watcher-window`: Truy vấn hệ điều hành mỗi `poll_time = 1.0s` để lấy tên ứng dụng đang chiếm tiêu điểm (`app`) và tiêu đề cửa sổ (`title`).
   - `aw-watcher-afk`: Theo dõi thời gian nhàn rỗi kể từ lần nhấn phím hoặc di chuyển chuột cuối cùng (`HIDIdleTime` trên macOS). Khi thời gian nhàn rỗi vượt ngưỡng cấu hình (mặc định `timeout = 180s`), watcher chuyển trạng thái từ `not-afk` sang `afk` và lùi dấu thời gian bắt đầu về đúng thời điểm thao tác vật lý cuối cùng.
   - `aw-watcher-web`: Tiện ích mở rộng trình duyệt khắc phục hạn chế của `aw-watcher-window` (vốn chỉ thấy tên cửa sổ trình duyệt mà không biết rõ domain/URL của tab đang mở).
   - `aw-watcher-vscode`: Tiện ích trong Visual Studio Code ghi nhận chính xác dự án (`project`), tệp nguồn (`file`) và ngôn ngữ lập trình (`language`), phục vụ phân tích năng suất kỹ thuật sâu.

#### Cơ chế Gộp Nhịp Tim (Heartbeat Merging & `pulsetime`)
Một chi tiết kỹ thuật sống còn mà kỹ sư Data Engineering phải nắm vững khi tích hợp ActivityWatch là **giao thức Heartbeat**. Nếu cứ mỗi giây `aw-watcher-window` lại chèn một dòng mới vào SQLite, một ngày 10 tiếng làm việc sẽ sinh ra $36.000$ bản ghi thừa thãi cho mỗi watcher. Thay vào đó, ActivityWatch sử dụng tham số `pulsetime` (ví dụ `pulsetime = 2.0s` cho window watcher, `pulsetime = 180s + 10s` cho AFK watcher):
- Khi một heartbeat mới $e_{\text{new}}$ có cùng payload `data` với sự kiện gần nhất $e_{\text{last}}$ trong bucket, và khoảng cách $t_{\text{new}} - (t_{\text{last}} + d_{\text{last}}) \le \text{pulsetime}$, `aw-server` **không tạo bản ghi mới** mà **cập nhật tăng trường `duration`** của bản ghi $e_{\text{last}}$ ngay tại chỗ (*in-place mutation*)!
- **Hệ quả trực tiếp đối với Data Pipeline:** Nếu bộ thu thập kéo dữ liệu lúc `09:15:00` khi người dùng đang gõ code liên tục từ `09:00:00`, bản ghi nhận được có `start_ts = 09:00:00, duration = 900s`. Đến lần kéo tiếp theo lúc `09:30:00`, nếu người dùng vẫn chưa chuyển cửa sổ, chính bản ghi bắt đầu lúc `09:00:00` đó nay có `duration = 1800s`! Do đó, trong [`afk_cleaner.py`](./data_pipeline/cleaning/afk_cleaner.py), thuật toán khử trùng lặp bắt buộc phải hợp nhất theo khóa tổ hợp `(device, source, start_ts, app, title, url, is_afk)` và **giữ lại bản ghi có `end_ts` lớn nhất** thay vì chỉ khử trùng lặp ngây thơ.

### 3.2. Đặc thù Quyền Hệ thống trên macOS (TCC & Accessibility Permissions)

Trên macOS (Ventura / Sonoma / Sequoia), cơ chế bảo mật **TCC (Transparency, Consent, and Control)** kiểm soát nghiêm ngặt quyền truy cập thông tin cửa sổ liên tiến trình:
- Để đọc được tên ứng dụng đang mở (`NSWorkspace.shared.frontmostApplication`), macOS cho phép truy cập tiêu chuẩn. Tuy nhiên, để đọc được **tiêu đề cửa sổ chi tiết (`kAXTitleAttribute`)** thông qua Accessibility API (`AXUIElementCopyAttributeValue`), tiến trình `ActivityWatch.app` / `aw-watcher-window` bắt buộc phải được người dùng cấp quyền tường minh tại:
  `System Settings -> Privacy & Security -> Accessibility`.
- Nếu thiếu quyền này, `aw-watcher-window` sẽ trả về chuỗi rỗng hoặc `"unknown"` ở trường `title`, khiến mô hình phân loại mất ngữ cảnh. Vì vậy, tài liệu hướng dẫn cài đặt và bộ kiểm tra sức khỏe trên Dashboard của LifeAnalytics chủ động phát hiện tỷ lệ `title == ""` bất thường để nhắc người dùng bật quyền Accessibility ngay từ bước đầu.

### 3.3. Cấu trúc JSON Thô của ActivityWatch vs. Hợp đồng Sự kiện Chuẩn Hóa LifeAnalytics

Mỗi watcher của ActivityWatch trả về cấu trúc trường `data` không đồng nhất:

```json
// 1. Mẫu JSON thô từ bucket aw-watcher-window_<hostname>
{
  "id": 48291,
  "timestamp": "2026-05-10T09:00:00.000Z",
  "duration": 1420.5,
  "data": {
    "app": "Google Chrome",
    "title": "Apache Kafka Documentation - Google Chrome"
  }
}

// 2. Mẫu JSON thô từ bucket aw-watcher-afk_<hostname>
{
  "id": 19042,
  "timestamp": "2026-05-10T09:20:00.000Z",
  "duration": 1200.0,
  "data": {
    "status": "afk"
  }
}

// 3. Mẫu JSON thô từ bucket aw-watcher-vscode_<hostname>
{
  "id": 8831,
  "timestamp": "2026-05-10T10:00:00.000Z",
  "duration": 2150.2,
  "data": {
    "project": "LifeAnalytics",
    "file": "/Users/dev/LifeAnalytics/data_pipeline/fusion/interval_merger.py",
    "language": "python"
  }
}
```

Hàm `normalize_aw_event()` trong [`data_pipeline/collector/activitywatch_client.py`](./data_pipeline/collector/activitywatch_client.py) chuyển đổi mọi biến thể trên về **Hợp đồng Từ điển Chuẩn 10 Trường (Canonical 10-Field Event Contract)** thống nhất trên toàn nền tảng:

```json
{
  "event_uid": "9f84c2e1b70d4a5182e9a3c41f70b812",
  "source": "aw-watcher-vscode",
  "device": "macbook-pro-local",
  "start_ts": "2026-05-10T10:00:00+00:00",
  "end_ts": "2026-05-10T10:35:50.200000+00:00",
  "duration_sec": 2150.2,
  "app": "VS Code",
  "title": "LifeAnalytics — interval_merger.py — python",
  "url": null,
  "is_afk": false
}
```

Trong đó:
- `event_uid` được băm tất định bằng `SHA-256` (32 ký tự hex đầu, tương đương 128-bit entropy chống va chạm):
  $$\text{event\_uid} = \operatorname{SHA256}\big(\text{source} \parallel \text{"|"} \parallel \text{device} \parallel \text{"|"} \parallel \text{start\_ts} \parallel \text{"|"} \parallel \text{app} \parallel \text{"|"} \parallel \text{title} \parallel \text{"|"} \parallel \text{url} \parallel \text{"|"} \parallel \mathbb{I}[\text{is\_afk}]\big)_{[0:32]}$$
- Đường dẫn tệp cục bộ dài trong `aw-watcher-vscode` được rút gọn an toàn về `os.path.basename(file)` ngay tại bộ thu thập để tránh rò rỉ cấu trúc thư mục cá nhân trên máy người dùng.

### 3.4. Kiến trúc Đồng bộ Con trỏ Tăng dần (Incremental Time-Window Cursor) vs. Naive Full-Fetch

Một sai lầm phổ biến ở các đồ án sinh viên là gọi thẳng `GET /api/0/buckets/{id}/events` không kèm khung thời gian (*Naive Full-Fetch*) mỗi lần làm mới Dashboard. Hãy đặt phép tính định lượng sau 365 ngày sử dụng:
- Trung bình 1 người dùng sinh ra $\approx 1.200$ sự kiện thô/ngày trên 4 buckets $\implies 438.000$ sự kiện/năm ($\approx 110\text{ MB}$ JSON không nén mỗi lần truy vấn).
- Nếu đồng bộ mỗi 5 phút theo kiểu Full-Fetch ($288$ lần/ngày), lượng dữ liệu đọc lặp lại vô ích lên tới $31,6\text{ GB/ngày}$, gây nghẽn CPU/SQLite lock trên máy cá nhân.

Ngược lại, lớp `IncrementalCursor` và `ActivityWatchClient.sync_incremental()` trong [`activitywatch_client.py`](./data_pipeline/collector/activitywatch_client.py) triển khai cơ chế **Con trỏ Cửa sổ Trượt Có Gối Đầu An Toàn (Sliding Time-Window Cursor with Safety Lookback Overlap)**:
1. Lưu trữ dấu thời gian đồng bộ thành công cao nhất $W_b$ cho từng `bucket_id` $b$.
2. Ở chu kỳ đồng bộ kế tiếp tại thời điểm $T_{\text{now}}$, truy vấn đúng khoảng cửa sổ hẹp:
   $$[\text{start}, \text{end}] = [W_b - \Delta_{\text{lookback}}, \; T_{\text{now}}], \quad \text{với } \Delta_{\text{lookback}} = 60\text{ giây}$$
3. Khoảng gối đầu $\Delta_{\text{lookback}} = 60\text{s}$ đảm bảo không bao giờ bỏ sót các sự kiện đang mở hoặc vừa được `aw-server` kéo dài heartbeat ngay sát biên $W_b$, trong khi tầng khử trùng lặp phía sau đảm bảo tính **Idempotency (chạy lặp lại bao nhiêu lần kết quả vẫn bất biến)**. Độ phức tạp mỗi chu kỳ giảm từ $O(N_{\text{total}})$ xuống $O(\Delta N_{\text{window}}) \approx O(1)$, tiêu tốn chưa tới $5\text{ ms}$ và $< 15\text{ KB}$ payload mỗi lần gọi!
- **Xử lý Ngoại tuyến Mềm dẻo (Graceful Offline Handling):** Khi người dùng tắt ActivityWatch hoặc chạy pipeline kiểm thử trên máy chủ chưa bật daemon, `ActivityWatchClient` sử dụng `HTTPAdapter` với `Retry` (exponential backoff trên các mã lỗi tạm thời `429, 500, 502, 503, 504`) và trả về `SyncBatchResult(online=False, events=[])` sạch sẽ, tuyệt đối không làm sập ứng dụng hay tự bịa dữ liệu giả.

---

## Chương 3: Đại Số Khoảng Thời Gian — Làm Sạch Smart AFK & Hợp Nhất Đa Thiết Bị Sweep-Line O(N log N)

Đây là **trái tim toán học của phân hệ Data Engineering** do Thành viên 1 (Hưng) thiết kế và hiện thực hóa trong hai module [`data_pipeline/cleaning/afk_cleaner.py`](./data_pipeline/cleaning/afk_cleaner.py) và [`data_pipeline/fusion/interval_merger.py`](./data_pipeline/fusion/interval_merger.py). Chất lượng của mọi mô hình Machine Learning hay chỉ số Focus Score ở tầng trên phụ thuộc tuyệt đối vào tính chính xác của đại số khoảng thời gian (*Interval Algebra*) tại tầng này.

### 4.1. Chuẩn hóa Múi giờ (`UTC` $\leftrightarrow$ `Asia/Ho_Chi_Minh`) & Bài toán Ranh giới Nửa đêm

Mọi hệ thống thu thập phân tán đều đối mặt với xung đột dấu thời gian: ActivityWatch lưu chuỗi ISO-8601 theo chuẩn `UTC` (`Z`), trong khi Android `UsageStatsManager` trả về Unix Epoch mili-giây và thói quen sinh hoạt của người dùng Việt Nam vận hành theo múi giờ `Asia/Ho_Chi_Minh` (`UTC+07:00`).
- Nếu gom nhóm theo ngày `UTC` một cách máy móc, khung giờ học buổi sáng sớm từ `00:30` đến `06:59` giờ Việt Nam sẽ bị đẩy lùi sang ngày hôm trước (`17:30` – `23:59` UTC), còn phiên học khuya từ `23:30` đến `00:30` giờ Việt Nam lại bị xẻ đôi lệch thực tế.
- **Giải pháp chuẩn hóa kép trong `SmartAFKCleaner.normalize_event_timestamps()`:**
  1. Toàn bộ phép toán đại số giao/hiệu/hợp khoảng thời gian ($w \setminus a$, $w_1 \cup w_2$) được tính toán nghiêm ngặt trên trục thời gian tuyến tính bất biến **UTC** (tránh hoàn toàn lỗi nhảy giờ DST hoặc lệch offset).
  2. Mỗi khoảng thời gian sau khi cắt chuẩn được chiếu sang `ZoneInfo("Asia/Ho_Chi_Minh")` để gắn nhãn phân vùng `local_date` (`YYYY-MM-DD`), `local_start_ts` và `local_end_ts` phục vụ tổng hợp đúng chu kỳ sinh học địa phương.
  3. Mọi bản ghi vi phạm bất biến vật lý ($e \le s$, $\text{duration\_sec} \le 0$, hoặc sự kiện treo zombie vượt ngưỡng $\text{max\_single\_event\_sec} = 86.400\text{s}$ khi hệ điều hành ngủ đông lỗi) đều bị loại bỏ ngay ở cổng kiểm dịch đầu vào.

### 4.2. Mô hình Toán học của Phép Trừ Khoảng Thời Gian Smart AFK & Heuristics Học Tập Thụ Động

#### Định nghĩa bài toán
Giả sử trên cùng một thiết bị máy tính $d$, sau bước khử trùng lặp, ta có:
- Tập sự kiện cửa sổ tiền cảnh (*Foreground Events*): $W = \{w_1, w_2, \dots, w_n\}$, trong đó mỗi sự kiện $w_i = [s_i, e_i]$ đi kèm ngữ cảnh $\mathcal{C}(w_i) = (\text{app}_i, \text{title}_i, \text{url}_i)$.
- Tập khoảng thời gian nhàn rỗi phần cứng (*Raw AFK Intervals* từ `aw-watcher-afk` với `status == "afk"`): $A_{\text{raw}} = \{a_1, a_2, \dots, a_m\}$. Trước tiên, $A_{\text{raw}}$ được gộp thành tập các khoảng rời nhau đôi một (*disjoint sorted intervals*):
  $$A = \operatorname{Merge}(A_{\text{raw}}) = \{[\alpha_1, \beta_1], [\alpha_2, \beta_2], \dots, [\alpha_k, \beta_k]\}, \quad \text{với } \alpha_1 < \beta_1 < \alpha_2 < \beta_2 < \dots$$

#### Nghịch lý AFK Ngây thơ (Naive AFK Paradox)
Nếu áp dụng phép trừ tập hợp cứng nhắc $w_i \setminus \bigcup_{j=1}^k [\alpha_j, \beta_j]$ cho mọi sự kiện:
- Khi người dùng mở **VS Code** từ `09:00` đến `10:00` (60 phút) nhưng rời bàn đi pha cà phê từ `09:20` đến `09:40` (20 phút AFK), phép trừ cho ra $[09:00, 09:20] \cup [09:40, 10:00] = 40\text{ phút}$. Kết quả này **chính xác tuyệt đối** vì lập trình đòi hỏi tương tác bàn phím/chuột liên tục.
- Ngược lại, khi người dùng mở bài giảng **Coursera — Distributed Systems Lecture 3** hoặc đọc một bài báo khoa học `.pdf` trên **Preview / Zotero** từ `14:00` đến `15:00` (60 phút), tay cầm bút ghi chép vào sổ giấy suốt 20 phút (`14:15` – `14:35`) không chạm vào chuột, `aw-watcher-afk` vẫn phát sinh khoảng AFK `[14:15, 14:35]`. Nếu trừ bỏ 20 phút này, hệ thống sẽ **phạt oan chính những phiên học tập sâu chăm chú nhất**!
- Tuy nhiên, nếu miễn trừ vô điều kiện mọi khoảng AFK cho tab bài giảng, trường hợp người dùng mở video bài giảng rồi **ngủ quên suốt 3 tiếng** sẽ làm phồng ảo giờ học!

#### Công thức Cắt AFK Có Bảo Toàn Ngưỡng Học Thụ Động ($\tau_{\text{passive}}$)
Để giải quyết đồng thời cả hai thái cực, `SmartAFKCleaner` định nghĩa hàm phân lớp **Passive Learning Whitelist** $\phi(w) \in \{0, 1\}$ dựa trên 3 lớp tín hiệu (đồng thời loại trừ cứng các từ khóa giải trí ngắn `shorts`, `tiktok`, `reels`, `netflix`):
1. **Tên miền học thuật:** `coursera.org`, `edx.org`, `udemy.com`, `ocw.mit.edu`, `arxiv.org`, `scholar.google`, `docs.python.org`, `kafka.apache.org`, `postgresql.org`, v.v.
2. **Ứng dụng đọc tài liệu:** `Preview`, `Adobe Acrobat`, `Skim`, `Okular`, `Zotero`, `Anki`.
3. **Từ khóa học thuật trong tiêu đề/URL:** `lecture`, `tutorial`, `course`, `bài giảng`, `khóa học`, `giáo trình`, `.pdf`, `documentation`, `research paper`.

Với mỗi sự kiện tiền cảnh $w = [s_w, e_w]$ và mỗi khoảng AFK $[\alpha_j, \beta_j] \in A$ có phần giao khác rỗng $I_j = [s_w, e_w] \cap [\alpha_j, \beta_j] = [u_j, v_j]$ (với $u_j = \max(s_w, \alpha_j) < v_j = \min(e_w, \beta_j)$ và độ dài $\Delta_j = v_j - u_j$), **khoảng cắt AFK thực sự $C_j(w)$** được xác định bởi phương trình:

$$C_j(w) = \begin{cases} [u_j, v_j] & \text{nếu } \phi(w) = 0 \quad (\text{True AFK hoàn toàn — ví dụ đang mở IDE/Mạng xã hội}) \\[6pt] \emptyset & \text{nếu } \phi(w) = 1 \text{ và } \Delta_j \le \tau_{\text{passive}} \quad (\text{Bảo toàn 100\% học thụ động}) \\[6pt] [u_j + \tau_{\text{passive}}, \; v_j] & \text{nếu } \phi(w) = 1 \text{ và } \Delta_j > \tau_{\text{passive}} \quad (\text{Chỉ cắt phần dư vượt ngưỡng } \tau_{\text{passive}}) \end{cases}$$

Trong đó $\tau_{\text{passive}}$ là ngưỡng cửa sổ học thụ động tối đa có thể cấu hình (mặc định $\tau_{\text{passive}} = 1.800\text{s} = 30\text{ phút}$). Tập các mảnh hoạt động sạch còn lại của $w$ là:

$$\operatorname{Clean}(w) = [s_w, e_w] \setminus \bigcup_{j=1}^k C_j(w)$$

**Kiểm chứng trên 3 kịch bản chuẩn (đã xác thực tự động trong `test_pipeline.py`):**
- *Kịch bản A (Active Coding):* 60p VS Code (`[09:00, 10:00]`, $\phi=0$) + 20p AFK (`[09:20, 09:40]`) $\implies C_1 = [09:20, 09:40] \implies \operatorname{Clean}(w) = \{[09:00, 09:20], [09:40, 10:00]\}$, tổng thời gian ròng = **40 phút (2.400s)**.
- *Kịch bản B (Passive Lecture chuẩn):* 60p bài giảng Coursera (`[14:00, 15:00]`, $\phi=1$) + 20p không chạm chuột (`[14:15, 14:35]`, $\Delta = 1.200\text{s} \le 1.800\text{s}$) $\implies C_1 = \emptyset \implies$ bảo toàn trọn vẹn **60 phút (3.600s)** kèm cờ `is_passive_learning = True`.
- *Kịch bản C (Mở bài giảng rồi rời bàn quá lâu):* 60p bài giảng Coursera (`[14:00, 15:00]`, $\phi=1$) + 45p AFK (`[14:15, 15:00]`, $\Delta = 2.700\text{s} > 1.800\text{s}$) $\implies$ giữ lại 30p đầu `[14:15, 14:45]`, cắt bỏ phần dư `[14:45, 15:00]` (15p) $\implies$ thời gian ròng = **45 phút (2.700s)**.

### 4.3. Hợp Nhất Đa Thiết Bị bằng Thuật Toán Đường Quét $O(N \log N)$ (Sweep-Line Union & Temporal Join)

#### Bài toán Chồng lấp Đa thiết bị (The 60m + 20m $\neq$ 80m Problem)
Giả sử từ `12:00` đến `13:00` (60 phút), người dùng mở dự án Python trên **MacBook** (`Coding`). Trong khoảng `12:20` đến `12:40` (20 phút nằm gọn bên trong khung giờ trên), người dùng cầm điện thoại **Android** lướt **TikTok** (`Social Media`).
- Nếu cộng tổng thời lượng theo từng thiết bị (`SUM(duration_sec)`): $60 + 20 = 80\text{ phút}$ hoạt động chỉ trong 60 phút đồng hồ vật lý! Trong những ngày dùng song song nhiều thiết bị, tổng thời gian hoạt động trong ngày có thể vượt quá cả 24 giờ — làm sai lệch hoàn toàn mẫu số thống kê và Focus Score.

#### Thuật toán 1: Hợp Khoảng Thời Gian Đường Quét $O(N \log N)$ (`sweep_line_merge_intervals`)
Cho $N$ khoảng hoạt động sạch từ mọi thiết bị $\mathcal{I} = \{[s_1, e_1], \dots, [s_N, e_N]\}$:
1. **Bước sắp xếp:** Sắp xếp $\mathcal{I}$ theo thứ tự từ điển tăng dần của $(s_i, e_i)$ tốn độ phức tạp thời gian $O(N \log N)$.
2. **Bước quét tuyến tính:** Duyệt một lượt duy nhất $O(N)$ qua danh sách đã sắp xếp, duy trì khoảng đang mở $[S_{\text{cur}}, E_{\text{cur}}]$:
   - Nếu $s_i \le E_{\text{cur}}$ (chồng lấp hoặc tiếp xúc biên): cập nhật $E_{\text{cur}} \leftarrow \max(E_{\text{cur}}, e_i)$.
   - Nếu $s_i > E_{\text{cur}}$ (tách rời): chốt khoảng $[S_{\text{cur}}, E_{\text{cur}}]$ vào tập kết quả $\mathcal{U}$ và khởi tạo khoảng mới $[s_i, e_i]$.
3. **Tổng thời gian hoạt động đồng hồ thực (*Wall-Clock Active Time*):**
   $$T_{\text{wall\_clock}} = \sum_{[S_k, E_k] \in \mathcal{U}} (E_k - S_k)$$
   Với ví dụ 60p MacBook (`[12:00, 13:00]`) + 20p Android (`[12:20, 12:40]`), $\mathcal{U} = \{[12:00, 13:00]\}$ và $T_{\text{wall\_clock}} = \mathbf{3.600\text{s (60 phút)}}$, lượng trùng lặp bị khử là $T_{\text{overlap}} = 4.800 - 3.600 = \mathbf{1.200\text{s (20 phút)}}$.

#### Thuật toán 2: Phân Rã Lát Cắt Nguyên Tử & Kết Nối Thời Gian Đa Thiết Bị (`CrossDeviceIntervalMerger.fuse_events`)
Chỉ tính tổng $T_{\text{wall\_clock}} = 60\text{p}$ là chưa đủ, bởi chúng ta cần biết **chuyện gì đã xảy ra trong 20 phút chồng lấp `[12:20, 12:40]` đó**! Thay vì dùng vòng lặp lồng nhau $O(N^2)$ để so khớp từng cặp sự kiện Desktop – Mobile, `CrossDeviceIntervalMerger` sử dụng kỹ thuật **Nén Tọa Độ Điểm Biên kết hợp Hàng Đợi Ưu Tiên Min-Heap (Coordinate-Compressed Sweep-Line with Min-Heaps)** đạt độ phức tạp $O(N \log N)$:

1. Tập hợp toàn bộ các mốc tọa độ biên duy nhất $T = \operatorname{sort}\big(\{s_i\}_{i=1}^N \cup \{e_i\}_{i=1}^N\big) = (t_0, t_1, \dots, t_M)$ với $M < 2N$. Các khoảng sơ cấp $[t_r, t_{r+1})$ tạo thành một phân hoạch nguyên tử không giao nhau của trục thời gian.
2. Duy trì hai cấu trúc Min-Heap theo thời điểm kết thúc `end_dt`: `desktop_heap` (cho MacBook/PC) và `mobile_heap` (cho Android).
3. Tại mỗi lát cắt sơ cấp $[t_r, t_{r+1})$:
   - Đẩy mọi sự kiện có $s_i \le t_r < e_i$ vào heap tương ứng (mỗi sự kiện chỉ được `heappush` đúng 1 lần và `heappop` đúng 1 lần trên toàn hành trình quét $\implies O(N \log N)$).
   - **Giải quyết ưu tiên nội bộ thiết bị (*Intra-device Priority*):** Nếu trên cùng chiếc MacBook tại $[t_r, t_{r+1})$ có cả `aw-watcher-window` (`"Google Chrome"`) và `aw-watcher-web` (`"https://ocw.mit.edu/..."`), trọng số ưu tiên `SOURCE_PRIORITY` (`vscode: 40 > web: 35 > window: 20`) tự động chọn bản ghi giàu ngữ cảnh nhất mà không bao giờ tính gấp đôi thời gian của cùng một máy.
   - **Phát hiện Đa nhiệm Xao nhãng (`is_multitasking_overlap`):** Khi cả `desk_ev` và `mob_ev` cùng tồn tại trên $[t_r, t_{r+1})$, lát cắt được gắn cờ `is_cross_device_overlap = True`. Đặc biệt, gọi $\mathcal{P} = \{\text{Education}, \text{Coding}, \text{Productivity}\}$ là tập nhóm năng suất và $\mathcal{D} = \{\text{Social Media}, \text{Entertainment}\}$ là tập nhóm gây xao nhãng:
     $$\text{is\_multitasking\_overlap}(t_r, t_{r+1}) = \mathbb{I}\Big[\big(\operatorname{cat}(\text{desk}) \in \mathcal{P} \land \operatorname{cat}(\text{mob}) \in \mathcal{D}\big) \lor \big(\operatorname{cat}(\text{mob}) \in \mathcal{P} \land \operatorname{cat}(\text{desk}) \in \mathcal{D}\big)\Big]$$
   - Cuối cùng, các lát cắt sơ cấp liền kề có cùng trạng thái được **hàn liền (*Coalescing*)** lại thành chuỗi phân đoạn gọn nhẹ `timeline_segments` (`[12:00–12:20 Coding thuần]`, `[12:20–12:40 Coding + Mobile Social Media Overlap]`, `[12:40–13:00 Coding thuần]`).

### 4.4. Gom Cụm Phiên Tập Trung (`focus_sessions` Sessionization) & Đối Soát Dữ Liệu Đến Trễ (Watermarks)

1. **Thuật toán Sessionization với Ngưỡng Nghỉ Ngắn ($\tau_{\text{gap}} = 300\text{s}$):**
   Trong thực tế học tập, việc đứng dậy uống nước hoặc chuyển tài liệu trong 2–3 phút giữa hai chặng gõ code không làm mất trạng thái dòng chảy (*Flow State*). Hàm `build_focus_sessions()` nối hai phân đoạn năng suất liên tiếp $g_a, g_b$ vào cùng một `FocusSession` nếu khoảng trống giữa chúng thỏa mãn $s(g_b) - e(g_a) \le \tau_{\text{gap}}$ (mặc định 5 phút), đồng thời tách bạch 3 thước đo trung thực:
   - `wall_duration_sec`: Tổng độ rộng khung thời gian từ lúc bắt đầu đến lúc kết thúc phiên ($e_{\text{last}} - s_{\text{first}}$).
   - `net_focus_sec`: Tổng thời gian thực sự mở tác vụ năng suất (đã trừ khoảng nghỉ ngắn giữa giờ).
   - `pure_uninterrupted_focus_sec`: Thời gian tập trung tinh khiết sau khi đã khấu trừ thêm toàn bộ các lát cắt `multitasking_overlap_sec` vừa học vừa lướt điện thoại!

2. **Cơ chế Watermark cho Dữ liệu Đến Trễ (`reconcile_late_events`):**
   Điện thoại Android thường bật chế độ tiết kiệm pin hoặc ngắt Wi-Fi khi sinh viên lên giảng đường, khiến hàng đợi SQLite ngoại tuyến đẩy dữ liệu về máy chủ chậm hơn thực tế từ vài giờ đến 2 ngày. Pipeline định nghĩa đường biên **Watermark** $\omega(t) = T_{\text{watermark}} - \delta_{\text{lateness}}$ (mặc định $\delta_{\text{lateness}} = 72\text{ giờ}$):
   - Sự kiện có $e_i \ge T_{\text{watermark}}$: Xử lý luồng chuẩn (*On-time*).
   - Sự kiện có $\omega(t) \le e_i < T_{\text{watermark}}$: Chấp nhận là **Dữ liệu trễ hợp lệ (`late_accepted`)**, trích xuất tập ngày bị ảnh hưởng `reprocess_local_dates` và kích hoạt chạy lại (*Idempotent Partition Recompute*) tầng Silver & Gold cho đúng các ngày đó (nhờ khóa `UPSERT` trên `(user_id, metric_date)`).
   - Sự kiện quá cũ $e_i < \omega(t)$: Đưa vào vùng cách ly kiểm toán `quarantined_events` ở tầng Bronze để không làm xáo trộn báo cáo lịch sử đã khóa sổ mà chưa có lệnh backfill tường minh.

```mermaid
flowchart TD
    subgraph RawSources["1. Nguồn Sự Kiện Thô Đa Thiết Bị"]
        AW_WIN["aw-watcher-window & web & vscode (Desktop)"]
        AW_AFK["aw-watcher-afk (Trạng thái Idle Bàn phím/Chuột)"]
        MOB_US["Android UsageStatsManager (ACTIVITY_RESUMED/PAUSED)"]
    end

    subgraph CleaningEngine["2. SmartAFKCleaner (afk_cleaner.py)"]
        TZ["Chuẩn hóa UTC & Chiếu múi giờ Asia/Ho_Chi_Minh"]
        FILT["Lọc sự kiện lỗi (duration <= 0 hoặc > 86400s)"]
        DEDUP["Khử trùng lặp SHA-256 UID & Gộp Heartbeat kéo dài"]
        PASSIVE{"Kiểm tra Passive Learning Whitelist (Coursera / Bài giảng / PDF)?"}
        CAP["Bảo toàn tối đa tau_passive (30 phút), chỉ cắt phần dư True AFK"]
        SUB["Phép trừ tập hợp hoàn toàn: w \\ A_true (Active Coding/Web)"]
    end

    subgraph FusionEngine["3. CrossDeviceIntervalMerger (interval_merger.py)"]
        SWEEP["Sweep-Line Coordinate Compression O(N log N) + Min-Heaps"]
        PRIO["Giải quyết ưu tiên nội bộ máy (vscode > web > window)"]
        OVERLAP{"Chồng lấp Desktop Năng suất & Mobile Giải trí/MXH?"}
        TAG_MT["Gắn nhãn is_multitasking_overlap = True (Không cộng đúp giờ!)"]
        TAG_CLEAN["Ghi nhận phân đoạn đơn thiết bị / đa thiết bị chuẩn"]
        SESS["Sessionization: Gom cụm focus_sessions (Ngưỡng nghỉ <= 5 phút)"]
    end

    AW_WIN --> TZ
    AW_AFK --> TZ
    MOB_US --> TZ
    TZ --> FILT --> DEDUP --> PASSIVE
    PASSIVE -- "Có (Học thụ động)" --> CAP --> SWEEP
    PASSIVE -- "Không (Tương tác chủ động)" --> SUB --> SWEEP
    SWEEP --> PRIO --> OVERLAP
    OVERLAP -- "Có (60p Laptop + 20p ĐT)" --> TAG_MT --> SESS
    OVERLAP -- "Không" --> TAG_CLEAN --> SESS
```

```mermaid
sequenceDiagram
    autonumber
    participant AW as "ActivityWatch Daemon (localhost:5600)"
    participant MOB as "Flutter Android App (SQLite Queue)"
    participant API as "FastAPI Ingestion (/api/v1/events/ingest)"
    participant KFK as "Apache Kafka (activity.raw)"
    participant SLV as "Airflow Silver Engine (Cleaner + Merger)"
    participant GLD as "PostgreSQL / ClickHouse (Gold Metrics)"

    AW->>API: Đồng bộ cửa sổ trượt [W_b - 60s, T_now] kèm event_uid
    API->>API: Privacy Sanitizer (Cắt token URL, lọc app nhạy cảm)
    API->>KFK: Publish batch idempotent vào topic activity.raw
    Note over MOB: Thiết bị ngoại tuyến 6 giờ trên giảng đường
    KFK->>SLV: Tiêu thụ sự kiện Desktop đúng hạn (On-time)
    SLV->>GLD: Tính toán & UPSERT daily_metrics ngày D (lần 1)
    MOB-->>API: Kết nối lại Wi-Fi, xả hàng đợi SQLite (dữ liệu trễ 6h < 72h)
    API->>KFK: Publish sự kiện Android trễ kèm idempotency_key
    KFK->>SLV: Watermark Engine phát hiện late_accepted thuộc local_date = D
    SLV->>SLV: Tái hợp nhất Sweep-Line Desktop + Android cho phân vùng ngày D
    SLV->>GLD: Idempotent UPSERT cập nhật lại daily_metrics & multitasking_overlap ngày D
```

---

## Chương 4: Kiến Trúc Hệ Thống 5 Tầng Medallion Lakehouse, Chi Phí Hạ Tầng, Giá Trị CV & Playbook Thành Viên 1 (Hưng)

Để vừa chạy mượt mà với chi phí **0 VNĐ** trên một chiếc MacBook sinh viên (chế độ MVP), vừa sẵn sàng mở rộng lên kiến trúc **Data Lakehouse phân tán** phục vụ hàng nghìn người dùng (chế độ Production/Portfolio chuẩn doanh nghiệp), LifeAnalytics được thiết kế theo mô hình **5 Tầng Tách Biệt Trách Nhiệm (5-Layer Decoupled Architecture)**:

```mermaid
flowchart TB
    subgraph L1["Tầng 1: Nguồn Thu Thập Đa Nền Tảng (Data Sources Layer)"]
        S1["Desktop ActivityWatch (Window, AFK, Web, VS Code)"]
        S2["Android Collector (Flutter + Kotlin UsageStatsManager)"]
        S3["Tương tác Người dùng (User Goals & Classification Feedback)"]
        S4["Mở rộng V2-V4 (Google Calendar, Health Connect, Expenses)"]
    end

    subgraph L2["Tầng 2: Tiếp Nhận, Bảo Mật & Truyền Tải Sự Kiện (Ingestion & Streaming Layer)"]
        PRIV["Client & Edge Privacy Scrubber (Loại bỏ PII / OAuth Token / App Đen)"]
        FAPI["FastAPI Gateway (/api/v1/events/ingest - Idempotency Check)"]
        PG_OLTP["PostgreSQL 16 OLTP (users, user_goals, classification_feedback)"]
        DEB["Debezium CDC Connector (Đọc PostgreSQL WAL pgoutput)"]
        K_RAW["Kafka Topic: activity.raw"]
        K_CLN["Kafka Topic: activity.cleaned"]
        K_EVT["Kafka Topic: analytics.events"]
    end

    subgraph L3["Tầng 3: Lưu Trữ & Xử Lý Hồ Dữ Liệu Medallion (Storage & Processing Layer)"]
        BRZ["Bronze Layer: MinIO S3 Parquet (Bất biến, phân vùng dt=YYYY-MM-DD)"]
        AIR["Apache Airflow Orchestrator (medallion_pipeline_dag.py)"]
        SLV_S["Silver Layer: SmartAFKCleaner + CrossDeviceIntervalMerger (Parquet/Table)"]
        GLD_S["Gold Layer: PostgreSQL 16 (MVP) / ClickHouse ReplacingMergeTree (OLAP Scale)"]
    end

    subgraph L4["Tầng 4: Trí Tuệ Nhân Tạo & Phân Tích Hành Vi (Intelligence & ML Layer)"]
        CLS["3-Tier Activity Classifier (Regex -> TF-IDF+LogReg -> Multilingual MiniLM)"]
        FSC["Mathematical Focus Score Engine (0-100: 35% + 30% + 20% + 15%)"]
        CLU["Behavioral Models (K-Means Archetypes, Isolation Forest, Prophet)"]
        INS["Evidence-Grounded Insight Generator (Kiểm soát phi nhân quả)"]
    end

    subgraph L5["Tầng 5: Phục Vụ Tốc Độ Cao & Trực Quan Hóa (Serving & Application Layer)"]
        RDS["Redis 7 Cache (Sub-50ms Dashboard Query Cache)"]
        API_Q["FastAPI Analytics & Privacy API (/analytics, /export, /erase-user-data)"]
        UI["Personal Intelligence Dashboard (Streamlit MVP -> Next.js + Tailwind)"]
    end

    S1 & S2 & S4 --> PRIV --> FAPI --> K_RAW
    S3 --> FAPI --> PG_OLTP --> DEB --> K_EVT
    K_RAW --> BRZ --> AIR
    AIR --> SLV_S --> K_CLN
    SLV_S <--> CLS
    K_CLN --> FSC & CLU --> INS --> GLD_S
    K_EVT --> CLS & FSC
    GLD_S --> RDS & API_Q --> UI
```

### 5.1. Giải phẫu Kỹ thuật Từng Tầng & Quyết định Kiến trúc Trọng yếu

#### Tầng 1 & Tầng 2: Khi nào truyền thẳng Kafka (`Direct Event Streaming`), khi nào dùng `Debezium CDC`?
Một câu hỏi phỏng vấn kiến trúc kinh điển ở vị trí Senior/Junior Data Engineer là: *"Tại sao hệ thống vừa có Apache Kafka nhận sự kiện từ FastAPI, lại vừa nhắc đến Debezium Change Data Capture (CDC)? Dùng chung một cách có được không?"*. Trong LifeAnalytics, chúng tôi phân định rạch ròi theo **bản chất biến thiên của dữ liệu**:

| Đặc trưng kỹ thuật | Luồng Telemetry Hoạt động (`raw_events`) $\rightarrow$ **Direct Kafka Producer** | Dữ liệu Cấu hình & Nhãn Phản hồi (`user_goals`, `classification_feedback`) $\rightarrow$ **Debezium PostgreSQL CDC** |
| :--- | :--- | :--- |
| **Bản chất dữ liệu** | Chuỗi sự kiện bất biến chỉ ghi nối tiếp (*Append-only immutable time-series*), tần suất cao | Thực thể nghiệp vụ có trạng thái thay đổi (`INSERT`, `UPDATE` mục tiêu giờ học, đổi nhãn phân loại) trong giao dịch ACID |
| **Bài toán kỹ thuật** | Cần thông lượng ghi lô (*batch throughput*) cao, chống nghẽn cơ sở dữ liệu quan hệ khi hàng vạn heartbeat đổ về | Tránh **Lỗi Ghi Kép (Dual-Write Anti-Pattern)**: nếu code backend vừa `UPDATE PostgreSQL` vừa bắn tin nhắn lên Kafka mà mạng đứt ở giữa, DB và Pipeline ML sẽ lệch trạng thái vĩnh viễn! |
| **Giải pháp chuẩn** | FastAPI xác thực schema Pydantic + kiểm tra khóa trùng lặp ngắn hạn rồi đẩy thẳng vào topic **`activity.raw`** (hoặc ghi thẳng lô ở chế độ MVP tinh gọn) | Backend chỉ cần `COMMIT` giao dịch chuẩn vào PostgreSQL; **Debezium** đọc trực tiếp nhật ký giao dịch **Write-Ahead Log (`pgoutput`)** của PostgreSQL để phát sự kiện thay đổi đáng tin cậy 100% sang topic **`analytics.events`** kích hoạt huấn luyện lại mô hình ML và tính lại tỷ lệ hoàn thành mục tiêu! |

Ba topic chuẩn trên **Apache Kafka (chạy ở chế độ KRaft hiện đại — loại bỏ hoàn toàn gánh nặng vận hành ZooKeeper)**:
- `activity.raw` (Partition key: `user_id` để đảm bảo thứ tự thời gian cục bộ trên từng người dùng): Lưu toàn bộ sự kiện thô vừa qua cổng kiểm duyệt PII.
- `activity.cleaned` (Partition key: `user_id`): Lưu các phân đoạn đã qua `SmartAFKCleaner` và `CrossDeviceIntervalMerger`, sẵn sàng cho tầng ML tiêu thụ thời gian thực.
- `analytics.events` (Partition key: `user_id`): Kênh truyền sự kiện nghiệp vụ từ Debezium CDC (thay đổi `user_goals`, thêm mới `classification_feedback`) và thông báo hoàn tất tính điểm `Focus Score`.

#### Tầng 3: Hồ Dữ liệu Medallion (Bronze $\rightarrow$ Silver $\rightarrow$ Gold)
Được điều phối tự động bởi [`medallion_pipeline_dag.py`](./data_pipeline/airflow_dags/medallion_pipeline_dag.py) trên **Apache Airflow**:
- **Bronze Layer (Raw Immutable Landing — MinIO S3 Parquet):** Lưu trữ nguyên bản dữ liệu thô định dạng cột nén **Apache Parquet** theo cấu trúc phân vùng `s3://life-analytics/bronze/source={source}/dt={YYYY-MM-DD}/part-*.parquet`. Nếu phát hiện lỗi logic ở thuật toán làm sạch hay muốn huấn luyện lại mô hình NLP từ đầu sau 6 tháng, kỹ sư dữ liệu có thể **Replay toàn bộ lịch sử từ tầng Bronze** mà không mất một sự kiện gốc nào.
- **Silver Layer (Cleaned, Enriched & Cross-Device Fused):** Chứa các bảng chuẩn hóa `activity_events` (đã trừ Smart AFK, gắn nhãn phân loại 3 tầng, hợp nhất không trùng lặp giữa MacBook & Android) và `focus_sessions`. Ở quy mô 1–100 người dùng (< 50 triệu dòng), xử lý bằng **Pandas / Polars vector hóa** đạt tốc độ cực nhanh và tiết kiệm RAM; khi vượt ngưỡng hàng trăm triệu dòng, logic tương đương nâng cấp mượt sang **PySpark** đọc/ghi cùng định dạng Parquet trên MinIO.
- **Gold Layer (Curated Analytical Serving — PostgreSQL 16 $\rightarrow$ ClickHouse):** Chứa các bảng tổng hợp sẵn theo ngày/tuần (`daily_metrics`, `weekly_metrics`, `predictions`, `insights`). Trong giai đoạn MVP, **PostgreSQL 16** đóng vai trò kép (OLTP + Analytical Serving với phân vùng theo tháng `PARTITION BY RANGE (start_time)` và Composite B-Tree Index `(user_id, metric_date DESC)`), giúp kiến trúc gọn nhẹ. Khi mở rộng lên hàng chục nghìn người dùng cần truy vấn OLAP đa chiều trên hàng tỷ bản ghi, tầng Gold đồng bộ sang **ClickHouse** sử dụng engine `ReplacingMergeTree(updated_at)` để đạt tốc độ tổng hợp dưới 20 mili-giây.

#### Tầng 4 & Tầng 5: Trí tuệ Hành vi & Phục vụ Độ trễ Thấp
- Tầng 4 vận hành bộ phân loại 3 tầng, công thức toán học **Focus Score (0–100)**, phân cụm ngày sinh hoạt K-Means, phát hiện ngày bất thường Isolation Forest và bộ sinh nhận xét có kiểm chứng thống kê.
- Tầng 5 kết hợp **FastAPI**, bộ nhớ đệm **Redis 7** (lưu cache kết quả Dashboard ngày hiện tại với TTL thông minh, giảm độ trễ đọc xuống `< 15ms`) và giao diện **Streamlit** (cho MVP Tuần 4) tiến tới **Next.js + Tailwind CSS** (cho bản hoàn chỉnh Tuần 11–12).

### 5.2. Phân Tích Chi Phí Hạ Tầng Thực Tế (Infrastructure Cost Analysis)

Một ưu điểm vượt trội của thiết kế đa cấu hình Docker Compose (`mvp` profile vs `lakehouse` profile) trong LifeAnalytics là **chi phí khởi điểm bằng 0 tuyệt đối** cho nhóm sinh viên phát triển, và chi phí vận hành đám mây cực thấp khi triển khai thực tế:

| Hạng mục hạ tầng | Gói 0: Local MacBook MVP (`mvp` profile) | Gói 1: Lean Cloud VPS (Nhóm 5 người dùng thật 24/7) | Gói 2: Full Lakehouse VPS (`lakehouse` profile đầy đủ) |
| :--- | :--- | :--- | :--- |
| **Cấu hình phần cứng** | Chạy trực tiếp trên MacBook Air/Pro cá nhân (8GB – 16GB RAM) | Cloud VPS Linux (Hetzner / Vietnix / DigitalOcean): **2–4 vCPU, 4–8 GB RAM, 80 GB NVMe** | Cloud VPS Linux hoặc Dedicated Mini-Server: **4–8 vCPU, 16 GB RAM, 160 GB NVMe** |
| **Các dịch vụ kích hoạt** | ActivityWatch Local + PostgreSQL 16 + Redis 7 + FastAPI + Streamlit + Python Pipeline | PostgreSQL 16 + Redis 7 + FastAPI + Streamlit/Next.js + Cron/Lightweight Worker + Caddy HTTPS | Toàn bộ Gói 1 + **Apache Kafka (KRaft)** + **MinIO S3** + **Apache Airflow** + **Debezium** |
| **Mức tiêu thụ RAM thực tế** | $\approx 650\text{ MB} - 1,1\text{ GB RAM}$ | $\approx 1,4\text{ GB} - 2,2\text{ GB RAM}$ | $\approx 6,5\text{ GB} - 9,5\text{ GB RAM}$ |
| **Chi phí LLM / NLP** | **0 VNĐ** (Rule + TF-IDF + Local MiniLM đa ngữ chạy CPU) | **0 VNĐ** (Local NLP + Template thống kê; tùy chọn API miễn phí tầng thấp) | **0 – 50.000 VNĐ/tháng** (nếu bật tóm tắt tuần bằng LLM API giá rẻ) |
| **Tổng chi phí hàng tháng** | **0 VNĐ / tháng** | **150.000 – 280.000 VNĐ / tháng** ($\approx \$6 - \$11$) | **350.000 – 500.000 VNĐ / tháng** ($\approx \$14 - \$20$) |
| **Mục đích sử dụng tối ưu** | Phát triển, kiểm thử `pytest`, cá nhân tự theo dõi 100% ngoại tuyến | Phục vụ nhóm 5–50 sinh viên đồng bộ đa thiết bị Android + Laptop 24/7 | Demo phỏng vấn Data Engineering / System Design quy mô Lakehouse hoàn chỉnh |

### 5.3. Ma Trận Giá Trị Hồ Sơ Năng Lực (CV Value Matrix) Trên 9 Chuyên Ngành Kỹ Thuật

Khác với các đề tài CRUD quản lý bán hàng hay clone mạng xã hội đã bão hòa, **LifeAnalytics** sở hữu chiều sâu thuật toán và dữ liệu thực tế hiếm có, tạo ra điểm nhấn phỏng vấn đắt giá cho cả **9 vị trí tuyển dụng công nghệ**:

| # | Ngành / Vị trí ứng tuyển | Kỹ năng & Bằng chứng kỹ thuật đắt giá thể hiện trực tiếp qua dự án LifeAnalytics |
| :-: | :--- | :--- |
| **1** | **Data Engineering (DE)** | Thiết kế kiến trúc **Medallion Lakehouse (Bronze/Silver/Gold)** trên MinIO Parquet & Airflow; xử lý dữ liệu đến trễ bằng **Watermarks**; thuật toán **Sweep-Line Interval Union $O(N \log N)$**; phân tách rạch ròi **Kafka KRaft Streaming** và **Debezium WAL CDC**. |
| **2** | **Machine Learning Engineering (MLE)** | Xây dựng pipeline phân loại đa tầng chịu lỗi (*Graceful Fallback*), giải quyết bài toán **Cold-Start** khi người dùng mới chưa có dữ liệu nhãn, thiết kế vòng lặp **Active Learning** huấn luyện lại tự động từ `classification_feedback`. |
| **3** | **NLP / Applied AI Engineering** | Giải quyết bài toán nhập nhằng ngữ cảnh đa ngôn ngữ Việt–Anh trên tiêu đề cửa sổ ngắn (*Short-text Context Disambiguation*, ví dụ phân biệt mở ChatGPT/YouTube để học thuật toán hay giải trí) bằng TF-IDF n-gram & Multilingual Sentence Embeddings, kết hợp kiểm soát chống ảo giác LLM. |
| **4** | **Data Science & Behavioral Analytics** | Thiết kế chỉ số định lượng **Focus Score (0–100)** có phân tích độ nhạy, kiểm định giả thuyết thống kê phi tham số (**Spearman / Mann-Whitney U**), phân cụm kiểu ngày sinh hoạt (**K-Means**) và tách biệt nghiêm ngặt tương quan thống kê với quan hệ nhân quả (*Correlation $\neq$ Causation*). |
| **5** | **Backend Distributed Systems** | Thiết kế REST API **Idempotent Batch Ingestion** chịu tải đồng bộ chập chờn từ thiết bị di động bằng `idempotency_key`, xác thực JWT theo thiết bị, tối ưu bộ nhớ đệm **Redis** dưới 50ms và hiện thực hóa API quyền riêng tư chuẩn GDPR (`export` / `erase-user-data`). |
| **6** | **Database & Data Warehouse Architect** | Thiết kế lược đồ 12 bảng chuẩn hóa 3NF kết hợp bảng tổng hợp OLAP, ràng buộc toàn vẹn `CHECK`, phân vùng bảng theo tháng (`Range Partitioning`), đánh chỉ mục tổ hợp `(user_id, start_time DESC)` và lộ trình mở rộng sang cột **ClickHouse**. |
| **7** | **Mobile Systems Engineering (Flutter & Kotlin)** | Vượt qua giới hạn của framework đa nền tảng bằng cách viết **Native Kotlin `MethodChannel`** làm việc trực tiếp với Android `UsageStatsManager.queryEvents()`, tái tạo khoảng tiền cảnh từ `ACTIVITY_RESUMED`/`PAUSED`, lưu đệm ngoại tuyến SQLite và lập lịch tiết kiệm pin `WorkManager`. |
| **8** | **Frontend & Data Visualization** | Thiết kế bảng điều khiển phân tích mật độ thông tin cao (Unified Timeline, Bản đồ nhiệt 7x24, Công cụ giả lập tương tác thời gian thực Focus Score Simulator), chuyển đổi mượt từ nguyên mẫu **Streamlit** sang **React/Next.js**. |
| **9** | **DevOps, MLOps & Data Quality QA** | Đóng gói kiến trúc **Multi-profile Docker Compose** tối ưu tài nguyên RAM, thiết lập CI/CD **GitHub Actions** tự động kiểm tra lint (`ruff`) & kiểm thử bất biến dữ liệu (`pytest` đảm bảo tổng thời gian ngày $\le 86.400\text{s}$, 0% chồng lấp sau hợp nhất) và giám sát trôi dạt mô hình (*Model Drift*). |

---

### 5.4. Playbook Chi Tiết Cho Thành Viên 1 — Hưng (Team Lead & Data Engineering)

### 6.1. Sứ mệnh Vai trò & Phạm vi Sở hữu Kỹ thuật

Với tư cách **Team Lead kiêm Kỹ sư Dữ liệu Chính (Lead Data Engineer)**, **Hưng** chịu trách nhiệm kép:
1. **Kiến trúc sư trưởng toàn hệ thống:** Định hình hợp đồng dữ liệu chuẩn (*Canonical Event Contract*), điều phối tiến độ Sprint hàng tuần của 5 thành viên, chủ trì phiên duyệt thiết kế (*Architecture Decision Records*) và phê duyệt các nhánh tích hợp liên phân hệ (`feat/hung-*`).
2. **Chủ sở hữu trực tiếp phân hệ `data_pipeline/`:** Trực tiếp xây dựng bộ thu thập `ActivityWatchClient`, bộ làm sạch thông minh `SmartAFKCleaner`, bộ hợp nhất đa thiết bị `CrossDeviceIntervalMerger`, luồng điều phối `medallion_pipeline_dag.py` và bộ kiểm thử toán học khoảng thời gian `test_pipeline.py`.

### 6.2. Lộ trình Thực thi Chi tiết Tuần 1 – Tuần 12 của Hưng

| Giai đoạn | Mục tiêu Trọng tâm của Hưng | Đầu ra Kỹ thuật Cụ thể (Concrete Deliverables) | Tiêu chí Nghiệm thu (Definition of Done) |
| :--- | :--- | :--- | :--- |
| **Tuần 1** | Khởi tạo Kiến trúc & Chuẩn hóa Hợp đồng Dữ liệu | Chốt tài liệu Kiến trúc 5 tầng, chốt từ điển sự kiện chuẩn 10 trường (`event_uid` SHA-256) cùng Khánh & Quốc Việt; cài đặt thử nghiệm ActivityWatch + 4 watchers trên máy thật của cả nhóm 5 người. | 5/5 thành viên thu thập được JSON thật từ `localhost:5600/api/0`; thống nhất 100% JSON contract với Backend & Mobile. |
| **Tuần 2 – 3** | Xây dựng Collector & Bộ Làm Sạch Smart AFK | Hoàn thiện [`activitywatch_client.py`](./data_pipeline/collector/activitywatch_client.py) (con trỏ tăng dần `lookback_overlap_sec=60`, xử lý offline an toàn) và [`afk_cleaner.py`](./data_pipeline/cleaning/afk_cleaner.py) (chuẩn hóa `Asia/Ho_Chi_Minh`, khử trùng lặp heartbeat, cắt AFK bảo toàn Passive Learning). | Pass 100% unit test cắt 60p code - 20p AFK = 40p và bảo toàn 60p bài giảng Coursera có 20p không chạm chuột. |
| **Tuần 4** | Cột mốc MVP Local đầu tiên (End-to-End Desktop) | Tích hợp trực tiếp `ActivityWatchClient` + `SmartAFKCleaner` với bộ phân loại Tier-1 của Ming và Dashboard Streamlit của Hiếu để chạy luồng thật đầu tiên trên MacBook. | Demo trực tiếp Dashboard hiển thị đúng số giờ học/code thực tế trong ngày của cả 5 thành viên nhóm. |
| **Tuần 5 – 6** | Động cơ Hợp Nhất Đa Thiết Bị Sweep-Line $O(N \log N)$ | Hiện thực hóa [`interval_merger.py`](./data_pipeline/fusion/interval_merger.py): hợp nhất luồng sự kiện Desktop (MacBook) + Mobile (Android từ Quốc Việt), gắn nhãn `is_multitasking_overlap` và gom cụm `focus_sessions`. | Bất biến kiểm thử `60p MacBook + 20p Android trùng giờ = 60p wall-clock + 20p overlap` đạt độ chính xác tuyệt đối tới mili-giây. |
| **Tuần 7 – 8** | Kiến trúc Hồ Dữ Liệu Medallion & Xử lý Dữ liệu Trễ | Xây dựng [`medallion_pipeline_dag.py`](./data_pipeline/airflow_dags/medallion_pipeline_dag.py) trên Apache Airflow + MinIO Parquet (Bronze $\rightarrow$ Silver $\rightarrow$ Gold) và cơ chế `reconcile_late_events` (Watermark 72h). | Chạy thử nghiệm nạp bù dữ liệu Android ngoại tuyến đến trễ 12 giờ, hệ thống tự động tính toán lại đúng phân vùng `local_date` bị ảnh hưởng. |
| **Tuần 9 – 10** | Luồng Streaming Kafka KRaft & Debezium CDC | Phối hợp cùng Khánh và Hiếu cấu hình topic `activity.raw`, `activity.cleaned`, `analytics.events` trên Kafka KRaft và kết nối Debezium đọc WAL từ bảng `user_goals` & `classification_feedback`. | Thay đổi mục tiêu học tập hoặc sửa nhãn trên UI tự động phát sự kiện CDC kích hoạt cập nhật Silver/Gold không mất mát. |
| **Tuần 11 – 12** | Tối ưu Hiệu năng, Kiểm toán Chất lượng & Đóng gói | Đo kiểm hiệu năng (*Benchmark*) thuật toán Sweep-Line trên tập 365 ngày ($\approx 500.000$ khoảng thời gian), hoàn thiện tài liệu kiến trúc tổng thể, tổ chức buổi tổng duyệt Demo bảo vệ dự án của cả 5 thành viên. | Thời gian chạy hợp nhất 1 năm dữ liệu $< 2,5\text{ giây}$; 100% test `pytest` và `ruff` xanh trên GitHub Actions CI. |

### 6.3. Hợp đồng Giao tiếp Liên Phân hệ (Interface Contracts) của Hưng với 4 Thành viên

1. **Hợp đồng với Thành viên 2 — Ming (ML & NLP Engineer):**
   - **Chiều Hưng $\rightarrow$ Ming:** Tầng Silver cung cấp danh sách sự kiện sạch đã chuẩn hóa (`app`, `title`, `url`, `source`, `duration_sec`) để bộ `ActivityClassifier` của Ming gán nhãn `category` + `confidence`, đồng thời xuất bảng `focus_sessions` (`net_focus_sec`, `pure_uninterrupted_focus_sec`, `multitasking_overlap_sec`, `interruption_count`) và `daily_metrics` làm vector đầu vào chuẩn cho công thức **Focus Score** và mô hình phân cụm **K-Means**.
   - **Chiều Ming $\rightarrow$ Hưng:** Hàm callback `classifier_fn(event) -> str` cắm trực tiếp vào tham số `transform_silver_clean_and_fuse(..., classifier_fn=...)` trong [`medallion_pipeline_dag.py`](./data_pipeline/airflow_dags/medallion_pipeline_dag.py).
2. **Hợp đồng với Thành viên 3 — Khánh (Backend & Database Architect):**
   - **Chiều Hưng $\rightarrow$ Khánh:** Mọi bản ghi đẩy vào `/api/v1/events/ingest` hoặc ghi xuống PostgreSQL đều mang khóa tất định `event_uid` (ánh xạ 1-1 với cột `idempotency_key UNIQUE` của Khánh), đảm bảo chạy lại Airflow DAG nhiều lần không bao giờ sinh bản ghi trùng lặp. Tầng Gold xuất đúng cấu trúc cột của `daily_metrics` và `weekly_metrics` để `UPSERT` theo `(user_id, metric_date)`.
   - **Chiều Khánh $\rightarrow$ Hưng:** Cung cấp luồng sự kiện Debezium CDC từ bảng `classification_feedback` và `user_goals` qua topic `analytics.events`.
3. **Hợp đồng với Thành viên 4 — Quốc Việt (Mobile & Client Collector Engineer):**
   - **Chiều Quốc Việt $\rightarrow$ Hưng:** Ứng dụng Flutter/Kotlin trên Android chuẩn hóa các cặp `ACTIVITY_RESUMED` / `ACTIVITY_PAUSED` về đúng định dạng khoảng `[start_ts, end_ts]` UTC với `source = "android-usagestats"` và `device_type = "mobile"`, đồng thời đính kèm dấu thời gian tạo sự kiện thật để Watermark Engine của Hưng đối soát dữ liệu ngoại tuyến.
4. **Hợp đồng với Thành viên 5 — Hiếu (Frontend Dashboard, DevOps & QA):**
   - **Phối hợp hạ tầng & QA:** Hiếu mount trực tiếp thư mục `./data_pipeline/airflow_dags` vào container `airflow-standalone` trong `docker-compose.yml`, tích hợp `pytest data_pipeline/tests` vào `.github/workflows/ci.yml`, và tái sử dụng `ActivityWatchClient` + `SmartAFKCleaner` ngay trong chế độ kết nối trực tiếp của `dashboard/streamlit_app.py`.

### 6.4. Chỉ số Đo lường Thực tế & Mẫu Bullet Points Đưa Vào CV Cho Hưng

- **Các chỉ số kỹ thuật định lượng (Measurable Engineering KPIs):**
  - Giảm **> 99%** lưu lượng truy vấn lặp lại trên SQLite cục bộ của ActivityWatch nhờ cơ chế `IncrementalCursor` cửa sổ trượt 60s gối đầu so với truy vấn toàn bộ.
  - Khử **100%** sai số cộng đúp thời gian đa thiết bị bằng thuật toán đường quét $O(N \log N)$, xử lý $100.000$ khoảng thời gian chồng lấp trong **< 0,4 giây** trên Python thuần.
  - Bảo toàn chính xác các phiên học bài giảng/đọc PDF thụ động ($\le 30\text{ phút}$ không chạm chuột) trong khi loại bỏ triệt để thời gian rời bàn thực sự (*True AFK*).

- **Mẫu mô tả dự án chuẩn ATS cho CV (Tiếng Anh & Tiếng Việt):**
  > **Lead Data Engineer — LifeAnalytics (Personal Data Intelligence Platform)**
  > - *Architected an end-to-end Medallion Lakehouse pipeline (Apache Kafka KRaft, Airflow, MinIO Parquet, PostgreSQL) unifying passive telemetry across Desktop (`ActivityWatch`) and Android (`UsageStatsManager`) with strict local-first PII scrubbing.*
  > - *Engineered a Smart AFK Interval Subtraction engine (`UTC`/`Asia-Ho_Chi_Minh`) with Passive Learning heuristics and an $O(N \log N)$ Coordinate-Compressed Sweep-Line Merger, eliminating cross-device time double-counting while isolating multitasking distraction overlaps.*
  > - *Implemented SHA-256 idempotent ingestion cursors and 72-hour watermark reconciliation for offline mobile queues, achieving 100% deterministic replayability verified by automated `pytest` & GitHub Actions CI.*

---

# PHẦN II: TRÍ TUỆ NHÂN TẠO, XỬ LÝ NGÔN NGỮ TỰ NHIÊN & MÔ HÌNH HÓA HÀNH VI (DOMAIN 2 — MING)

> **Chủ sở hữu kỹ thuật:** Thành viên 2 — **Ming (Machine Learning & NLP Engineer)**
> **Phân hệ mã nguồn phụ trách:** `ml_engine/` (`classifier/activity_classifier.py`, `scoring/focus_score.py`, `analytics/behavioral_clustering.py`, `insights/insight_generator.py`, `tests/test_ml_engine.py`)
> **Nhánh phát triển Git:** `feat/ming-3tier-classifier`, `feat/ming-focus-score`, `feat/ming-behavioral-ml`, `feat/ming-grounded-insights`

---

## Chương 5: Hệ Thống Phân Loại Hoạt Động 3 Tầng (3-Tier Classification) & Học Chủ Động Cá Nhân Hóa (Active Learning)

### 1.1. Bài toán Cốt lõi: Sự nhập nhằng ngữ cảnh đa mục đích (The Multi-Intent Container Problem)

Trong các phần mềm theo dõi thời gian thế hệ cũ (như RescueTime truyền thống hoặc trình thống kê mặc định của hệ điều hành), việc gán nhãn hoạt động dựa thuần túy vào `app_name` hoặc `root_domain` dẫn đến sai số hệ thống nghiêm trọng (lên tới 30%–45% tổng thời gian hoạt động của sinh viên và kỹ sư phần mềm). Nguyên nhân xuất phát từ ba hiện tượng thực tế:

1. **Siêu ứng dụng trình duyệt (Browser Super-Container):** Một tiến trình `Google Chrome`, `Arc` hoặc `Safari` có thể chiếm 70% thời gian mở máy, nhưng bên trong chứa hàng chục tab mang bản chất đối lập: đọc tài liệu *Apache Kafka Documentation* (`Education`), giải bài *LeetCode* (`Coding`), xem *YouTube Shorts* (`Entertainment`), hoặc lướt *Facebook* (`Social Media`).
2. **Hội thoại AI & Nền tảng Video Đa Mục Đích (Multi-Intent AI & Video Wrappers):** Cùng một tên miền `chatgpt.com`, `claude.ai` hoặc `youtube.com`, ngữ nghĩa thực sự nằm hoàn toàn ở tiêu đề cửa sổ (`window_title`):
   - `"ChatGPT - Giải thích thuật toán quy hoạch động"` $\rightarrow$ **`Education`** (Học thuật / Nâng cao kiến thức).
   - `"ChatGPT - Lên kế hoạch du lịch lịch trình nghỉ dưỡng"` $\rightarrow$ **`Personal`** (Đời sống cá nhân).
   - `"YouTube - MIT 6.006 Introduction to Algorithms Lecture 1"` $\rightarrow$ **`Education`**.
   - `"YouTube - Highlight Chung kết Thể thao Điện tử"` $\rightarrow$ **`Entertainment`**.
3. **Ngôn ngữ Pha trộn Việt – Anh (Code-Switching Bilingual Telemetry):** Người dùng Việt Nam thường xuyên sử dụng tiêu đề pha trộn cả tiếng Việt có dấu, tiếng Việt viết tắt và thuật ngữ chuyên ngành tiếng Anh (ví dụ: `"Giáo trình Giải tích 1 - Ôn thi cuối kỳ.pdf"`, `"Fix bug authentication JWT trong FastAPI"`, `"Họp sprint planning tuần 4 trên Notion"`).

Để giải quyết triệt để bài toán này mà vẫn đảm bảo **chi phí suy luận bằng 0 VNĐ trên máy cá nhân**, **độ trễ dưới vài mili-giây**, và **khả năng thích nghi tức thì theo thói quen riêng của từng cá nhân**, `ml_engine/classifier/activity_classifier.py` thiết kế kiến trúc thác nước **4 lớp (Layer 0 Override + 3-Tier ML Cascade)** phân loại mọi sự kiện chuẩn hóa vào tập 7 nhãn chuẩn (`VALID_CATEGORIES`):

$$\mathcal{C} = \{\text{Education}, \text{Coding}, \text{Social Media}, \text{Entertainment}, \text{Personal}, \text{Productivity}, \text{Other}\}$$

### 1.2. Kiến trúc Luồng Suy luận Thác nước & Vòng lặp Active Learning

```mermaid
flowchart TD
    EV["Normalized Activity Event (app, title, url)"] --> L0{"Layer 0: FeedbackStore Lookup (classification_feedback)"}
    L0 -->|"Exact / Source Override Match"| OUT0["Return User Category (confidence = 1.00, tier = feedback_override)"]
    L0 -->|"No Override"| T1{"Tier 1: Deterministic Rule & Regex Matcher (<0.1ms)"}
    T1 -->|"Single-Purpose App / Domain / Path"| OUT1["Return Rule Category (confidence = 0.90..0.98, tier = tier1_rule)"]
    T1 -->|"Multi-Intent Host (ChatGPT, Claude, YouTube) or Unmatched"| T2["Tier 2: Bilingual Word + Char TF-IDF + LogisticRegression (~0.8ms)"]
    T2 --> GATE2{"Confidence >= Threshold? (0.78 Multi-Intent / 0.62 Standard)"}
    GATE2 -->|"Yes"| OUT2["Return Statistical NLP Category (tier = tier2_tfidf_lr)"]
    GATE2 -->|"No (Low Confidence / Semantic Ambiguity)"| T3["Tier 3: Multilingual Semantic Embeddings (MiniLM-L12-v2 Cosine Similarity)"]
    T3 --> GATE3{"Max Prototype Cosine >= tau_min (0.08)?"}
    GATE3 -->|"Yes"| OUT3["Return Prototype Category (tier = tier3_embedding)"]
    GATE3 -->|"No"| OUTF["Fallback Category: Other (Queue for Active Learning Review)"]
    OUT2 --> AL{"Uncertainty Audit (0.45 <= conf <= 0.65)"}
    OUT3 --> AL
    OUTF --> AL
    AL -->|"Surface Top Uncertain Items on Dashboard"| UI["User 1-Click Label Correction UI"]
    UI -->|"POST /api/v1/feedback"| DB["PostgreSQL: classification_feedback"]
    DB -->|"Immediate Cache Update"| L0
    DB -->|"Weighted Retraining (sample_weight = 3.5)"| T2
```

### 1.3. Thiết kế Chi tiết Từng Tầng Phân loại

#### Lớp 0 (Layer 0 — Priority Personalized Override): `FeedbackStore`
- **Nguyên lý bất biến sản phẩm:** Khi người dùng đã chủ động sửa nhãn một hoạt động (ví dụ: một nhóm Facebook học thuật `"CLB Nghiên cứu Học máy & Toán ứng dụng"` từ `Social Media` sang `Education`), hệ thống **không bao giờ được phép lặp lại sai lầm cũ**.
- **Cơ chế tra cứu $O(1)$:** `FeedbackStore` băm bộ ba chuẩn hóa `(app_norm, domain_norm, title_norm)` và khóa mức nguồn `(app_norm, domain_norm)` (chỉ áp dụng cấp nguồn khi `domain` không nằm trong tập `MULTI_INTENT_DOMAINS`). Nếu khớp, hệ thống trả về ngay nhãn của người dùng với `confidence = 1.0` và `tier = "feedback_override"` trước khi gọi bất kỳ mô hình nào.

#### Tầng 1 (Tier 1 — Deterministic Rule-based & Regex Engine): `RuleBasedMatcher`
Tầng 1 xử lý khoảng **65%–75% lưu lượng sự kiện hàng ngày** với độ trễ `< 0.1 ms/event` và độ chính xác gần tuyệt đối ($\text{Precision} > 98\%$) nhờ tập luật thứ tự ưu tiên chặt chẽ:

| Thứ tự | Trường kiểm tra | Ví dụ Mẫu khớp (Regex / Exact Domain) | Nhãn đầu ra | Độ tin cậy | Ghi chú Kỹ thuật |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | `domain` (Exact & Suffix) | `coursera.org`, `edx.org`, `udemy.com`, `arxiv.org`, `scholar.google.com`, `kafka.apache.org`, `docs.*`, `*.readthedocs.io` | `Education` | `0.94–0.98` | Bỏ qua nếu thuộc `MULTI_INTENT_DOMAINS` |
| **2** | `domain` (Dev & Repo) | `github.com`, `gitlab.com`, `leetcode.com`, `stackoverflow.com`, `localhost`, `127.0.0.1` | `Coding` | `0.93–0.98` | Bắt chính xác môi trường dev nội bộ |
| **3** | `domain` (Social) | `facebook.com`, `tiktok.com`, `instagram.com`, `threads.net`, `x.com`, `zalo.me` | `Social Media` | `0.94–0.98` | Chuyển sau Layer 0 để tôn trọng hội nhóm học tập đã override |
| **4** | `app` (Dedicated App) | `VS Code`, `Visual Studio Code`, `PyCharm`, `IntelliJ`, `Cursor`, `Terminal`, `iTerm2`, `Docker Desktop`, `DBeaver` | `Coding` | `0.98` | Ứng dụng đơn mục đích lập trình |
| **5** | `app` / `domain` (Work) | `Notion`, `Obsidian`, `Google Calendar`, `docs.google.com`, `Linear`, `Jira`, `Slack`, `Figma` | `Productivity` | `0.92–0.96` | Công cụ quản trị dự án & tài liệu |
| **6** | `url_path` | `/shorts/` trên YouTube $\rightarrow$ `Entertainment`; `/docs/`, `/documentation/`, `/reference/` $\rightarrow$ `Education` | `Entertainment` / `Education` | `0.93–0.94` | Phân tách YouTube Shorts khỏi bài giảng dài |
| **7** | **Multi-Intent Deferral Gate** | `chatgpt.com`, `claude.ai`, `gemini.google.com`, `youtube.com/watch`, hoặc `title` chứa `ChatGPT`/`Claude` | **Defer (`None`)** | — | **Chuyển bắt buộc xuống Tier 2 & Tier 3** để phân tích ngữ nghĩa tiêu đề |
| **8** | `title` (Bilingual Regex) | `\b(documentation\|giáo trình\|bài giảng\|ôn thi\|luận văn)\b` $\rightarrow$ `Education`; `\b\w+\.(py\|ts\|kt\|sql\|go)\b` $\rightarrow$ `Coding` | `Education` / `Coding` | `0.91–0.92` | Chỉ kích hoạt khi không nằm trong vùng nhập nhằng đa mục đích |

#### Tầng 2 (Tier 2 — Statistical Bilingual NLP): `TfidfLinearClassifier`
Khi Tầng 1 trả về `None` (các trang web mới, tài liệu PDF nội bộ, tiêu đề cửa sổ phức tạp), văn bản đặc trưng hợp nhất $x_{\text{text}} = \text{Compose}(\text{app}, \text{domain}, \text{path}, \text{cleaned\_title})$ (đã loại bỏ nhiễu tiền tố trình duyệt như `"Google Chrome"`, `"ChatGPT"`) được đưa vào đường ống học máy tuyến tính kết hợp song song hai không gian đặc trưng (`FeatureUnion`):

1. **Word N-gram Sublinear TF-IDF (`ngram_range=(1, 2)`):** Nắm bắt cụm từ ngữ nghĩa tiếng Việt và tiếng Anh (ví dụ: `"quy hoạch"`, `"hoạch động"`, `"binary search"`, `"du lịch"`, `"lịch họp"`). Trọng số TF dưới tuyến tính ngăn các tiêu đề dài lặp từ làm lệch phân phối:
   $$\text{tfidf}_{w}(t, d) = \left(1 + \ln \text{tf}(t, d)\right) \cdot \left(\ln \frac{1 + N}{1 + \text{df}(t)} + 1\right)$$
2. **Character Word-Boundary N-gram TF-IDF (`analyzer="char_wb"`, `ngram_range=(3, 5)`):** Cực kỳ lợi hại cho tiếng Việt và tên kỹ thuật — chống lỗi chính tả, bắt được hậu tố phần mở rộng tệp (`.ipynb`, `ocker`, `stapi` từ `FastAPI`) và từ ghép chuyên ngành chưa từng xuất hiện nguyên vẹn trong tập huấn luyện.
3. **Multinomial Logistic Regression (Softmax Linear Classifier) vs. Multinomial Naive Bayes:**
   - Vector ghép $\mathbf{v}(d) = [\mathbf{v}_{\text{word}}(d) \;\|\; \mathbf{v}_{\text{char}}(d)] \in \mathbb{R}^M$ (chuẩn hóa $L_2$) đi qua bộ phân loại Logistic Regression đa lớp tối ưu hàm mất mát Cross-Entropy có điều chuẩn $L_2$ và trọng số mẫu cá nhân hóa $s_i$:
     $$\mathcal{L}(\mathbf{W}, \mathbf{b}) = -\sum_{i=1}^{N} s_i \sum_{c \in \mathcal{C}} \mathbb{I}(y_i = c) \ln P(y = c \mid \mathbf{v}_i; \mathbf{W}, \mathbf{b}) + \frac{1}{2C} \|\mathbf{W}\|_F^2$$
     với xác suất hậu nghiệm được hiệu chỉnh tốt:
     $$P(y = c \mid \mathbf{v}) = \frac{\exp(\mathbf{w}_c^\top \mathbf{v} + b_c)}{\sum_{k \in \mathcal{C}} \exp(\mathbf{w}_k^\top \mathbf{v} + b_k)}$$
   - **Tại sao chọn Logistic Regression làm nòng cốt thay vì Multinomial Naive Bayes (MNB)?** Khi ghép đồng thời Word N-gram và Char N-gram (`FeatureUnion`), các đặc trưng chồng lấn mạnh (vi phạm giả định độc lập điều kiện của Naive Bayes), khiến MNB đẩy xác suất hậu nghiệm về cực trị giả $0.999$ hoặc $0.001$ (overconfident miscalibration), làm hỏng ngưỡng chuyển tầng (`confidence_threshold`). Ngược lại, Logistic Regression với phạt $L_2$ (`C = 2.5`, `class_weight = "balanced"`) xử lý tự nhiên các đặc trưng tương quan cao và cho phân phối xác suất mượt để đặt ngưỡng tin cậy $\tau_{\text{std}} = 0.62$ và ngưỡng đa mục đích $\tau_{\text{multi}} = 0.78$. (MNB vẫn được dùng làm baseline siêu nhẹ để benchmark tốc độ trong giai đoạn thực nghiệm).

#### Tầng 3 (Tier 3 — Multilingual Semantic Embeddings): `SemanticEmbeddingClassifier`
Khi một sự kiện thuộc ngữ cảnh đa mục đích hoặc dùng từ vựng hoàn toàn mới ngoài từ điển TF-IDF ($\max_c P_{\text{Tier2}}(c \mid \mathbf{v}) < \tau$), hệ thống chuyển sang không gian nhúng ngữ nghĩa dày đặc (Dense Semantic Vector Space):

- **Kiến trúc Mô hình Nhúng:** Sử dụng giao diện cắm-rút (`pluggable encoder`) tương thích trực tiếp với `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` ($\mathbb{R}^{384}$, hỗ trợ hơn 50 ngôn ngữ bao gồm tiếng Việt và tiếng Anh trong cùng một không gian hình học).
- **Tâm Cụm Nguyên mẫu Ngữ nghĩa (Bilingual Category Prototypes):** Mỗi nhãn $c \in \mathcal{C}$ được định nghĩa bởi tập câu neo song ngữ chuẩn $\mathcal{P}_c = \{p_{c,1}, \dots, p_{c,m_c}\}$. Tâm nguyên mẫu chuẩn hóa $L_2$ của lớp $c$ được tính trước và lưu cố định trong RAM:
  $$\boldsymbol{\mu}_c = \frac{\frac{1}{m_c} \sum_{j=1}^{m_c} \phi(p_{c,j})}{\left\|\frac{1}{m_c} \sum_{j=1}^{m_c} \phi(p_{c,j})\right\|_2}, \quad \text{với } \|\phi(x)\|_2 = 1$$
- **Độ tương đồng Cosine & Softmax Nhiệt độ (Temperature-Scaled Cosine Softmax):** Với truy vấn đầu vào $\mathbf{e} = \phi(x_{\text{text}})$, độ tương đồng ngữ nghĩa với lớp $c$ là $s_c = \boldsymbol{\mu}_c^\top \mathbf{e} \in [-1, 1]$. Xác suất phân lớp được chuẩn hóa qua nhiệt độ $\tau_{\text{temp}} = 0.12$:
  $$P_{\text{Tier3}}(y = c \mid x) = \frac{\exp(s_c / \tau_{\text{temp}})}{\sum_{k \in \mathcal{C}} \exp(s_k / \tau_{\text{temp}})}$$
  Nếu $\max_c s_c < \tau_{\min}$ (`0.08`), sự kiện được gán nhãn an toàn `Other` (`tier = "fallback_other"`) để tránh đoán mò.
- **Cơ chế Dự phòng Không phụ thuộc Mạng (Zero-Network Deterministic Concept-Subspace Fallback):** Trên máy tính cá nhân chưa tải trọng số PyTorch 470MB hoặc môi trường CI/CD gọn nhẹ, `SemanticEmbeddingClassifier` tự động khởi tạo không gian con khái niệm song ngữ (`concept_subspace_fallback`) chiếu văn bản lên tổ hợp nguyên mẫu từ vựng – ký tự đã chuẩn hóa $L_2$. Nhờ đó, hệ thống phân biệt chính xác `"ChatGPT - Giải thích thuật toán quy hoạch động"` $\rightarrow$ `Education` và `"ChatGPT - Lên kế hoạch du lịch lịch trình nghỉ dưỡng"` $\rightarrow$ `Personal` ngay cả khi chạy hoàn toàn ngoại tuyến với 0 MB GPU/VRAM.

### 1.4. Chiến lược Khởi động Lạnh (Cold-Start Strategy) & Chu trình Huấn luyện lại `classification_feedback`

1. **Ngày 0 (Zero User History):** Hệ thống vận hành ngay lập tức nhờ **Tier 1 Rules** + **Tier 2 được khởi tạo sẵn trên `DEFAULT_BILINGUAL_SEED_CORPUS`** (tập hạt giống ngữ nghĩa song ngữ cân bằng gồm các cụm mô tả hành vi tổng quát, hoàn toàn không chứa dữ liệu cá nhân giả lập) + **Tier 3 Category Prototypes**. Độ chính xác khởi điểm ước đạt Macro-F1 $\approx 0.80–0.84$.
2. **Ngày 1–14 (Active Uncertainty Sampling):** Mỗi cuối ngày, truy vấn chọn tối đa **3–5 nhóm tiêu đề chiếm thời lượng lớn nhất nhưng có độ bất định cao nhất** theo biên xác suất (Margin Sampling):
   $$\text{Margin}(x) = P(y_{(1)} \mid x) - P(y_{(2)} \mid x) < 0.20$$
   Người dùng chỉ mất < 10 giây trên Dashboard để xác nhận bằng 1 cú nhấp chuột.
3. **Cơ chế Huấn luyện lại Có Trọng số (`retrain_with_feedback`):**
   - Mỗi bản ghi lưu vào bảng PostgreSQL `classification_feedback` đồng bộ tức thì vào `FeedbackStore` (hiệu lực ngay ở mili-giây tiếp theo).
   - Định kỳ hàng đêm (hoặc ngay khi nhận phản hồi trong phiên local MVP), `TfidfLinearClassifier.retrain_with_feedback()` hợp nhất tập hạt giống gốc ($s_{\text{seed}} = 1.0$) với các mẫu người dùng đã hiệu chỉnh được khuếch đại trọng số ($s_{\text{feedback}} = 3.5$). Việc giữ tập hạt giống gốc với trọng số $1.0$ đóng vai trò **neo chống quên thảm khốc (anti-catastrophic-forgetting prior)**, trong khi $s_{\text{feedback}} = 3.5$ giúp từ vựng môn học/dự án riêng của người dùng chiếm ưu thế quyết định.

### 1.5. Bộ Chỉ số Đánh giá Chất lượng Phân loại (Evaluation Metrics & Latency SLA)

- **Macro-F1 Score (Chỉ số chính, mục tiêu $\ge 0.88$ sau 14 ngày phản hồi):** Khác với `Accuracy` dễ bị ảo tưởng khi một người dùng code `VS Code` suốt 6 tiếng/ngày (lớp `Coding` chiếm 75% số mẫu), `Macro-F1` tính trung bình không trọng số của $F_1$ trên cả 7 lớp:
  $$\text{Macro-F1} = \frac{1}{|\mathcal{C}|} \sum_{c \in \mathcal{C}} \frac{2 \cdot \text{Precision}_c \cdot \text{Recall}_c}{\text{Precision}_c + \text{Recall}_c}$$
- **Duration-Weighted Accuracy (Độ chính xác theo thời lượng thực, mục tiêu $\ge 93\%$):** Trọng số hóa từng sự kiện theo `duration_sec`, bởi việc phân loại sai một phiên học 90 phút nghiêm trọng gấp 90 lần một cửa sổ chuyển tiếp 1 phút.
- **Expected Calibration Error (ECE $\le 0.05$):** Đảm bảo xác suất đầu ra ở Tier 2 phản ánh trung thực độ tin cậy thực nghiệm để ngưỡng chuyển tầng hoạt động tối ưu.
- **Cam kết Độ trễ Suy luận (Latency SLA trên CPU Apple Silicon M1/M2):**
  - Layer 0 (`FeedbackStore` hash lookup): **$< 0.02\text{ ms/event}$**
  - Tier 1 (`RuleBasedMatcher` compiled regex): **$< 0.08\text{ ms/event}$**
  - Tier 2 (`TfidfLinearClassifier` sparse dot product): **$\approx 0.6\text{ – }1.2\text{ ms/event}$**
  - Tier 3 (`MiniLM-L12-v2` CPU batch 32 / ONNX quantized): **$\approx 8\text{ – }15\text{ ms/event}$** (chỉ kích hoạt cho ~5%–10% sự kiện nhập nhằng).

---

## Chương 6: Phân Tích Hành Vi Học Tập Dài Hạn (30–90 Ngày), Kiểm Định Thống Kê & Ma Trận Nhiệt 7x24

Khi dữ liệu sự kiện ở tầng Silver được làm sạch AFK, hợp nhất đa thiết bị và gán nhãn chính xác bởi hệ thống 3-Tier, nền tảng bước sang bài toán **Khoa học Dữ liệu Hành vi theo chiều dọc (Longitudinal Personal Behavioral Science)** trên chuỗi 30–90 ngày. Dưới đây là công thức hóa toán học và phương pháp kiểm định thống kê cho **7 câu hỏi hành vi cốt lõi** được hiện thực hóa trong `ml_engine/analytics/behavioral_clustering.py` và `ml_engine/insights/insight_generator.py`.

### 2.1. Giải quyết 7 Câu hỏi Nghiên cứu Hành vi Cốt lõi

#### Câu hỏi 1: Khung giờ vàng tập trung (Peak Study Windows — Người dùng học tập hiệu quả nhất vào khung giờ nào trong ngày?)
- **Công thức hóa:** Gọi $M_{w, h}$ là tổng số phút hoạt động ròng (`is_afk = False`) thuộc tập nhãn học thuật $\mathcal{C}_{\text{study}} = \{\text{Education}, \text{Coding}\}$ tại thứ $w \in \{0,\dots,6\}$ và giờ $h \in \{0,\dots,23\}$ trên cửa sổ $D$ ngày. Mật độ tập trung theo giờ là $H_h = \sum_{w=0}^6 M_{w, h}$. Khung giờ vàng liên tiếp độ dài $k$ giờ (mặc định $k = 2$ giờ cho một ca Deep Work chuẩn) là:
  $$h^* = \arg\max_{h \in \{0,\dots,24-k\}} \sum_{u=h}^{h+k-1} H_u$$
- **Giá trị hành động:** Không chỉ đếm tổng số phút, hệ thống còn tính **Mật độ Tinh khiết Chú ý (Hourly Focus Purity)** $P_h = \frac{H_h}{H_h + S_h + \epsilon}$ (với $S_h$ là số phút mạng xã hội/giải trí trong cùng giờ $h$) để phân biệt khung giờ *"ngồi lâu nhưng hay lướt mạng"* với khung giờ *"Deep Work thực chất"*.

#### Câu hỏi 2: Thời gian Trung bình tới khi Xao nhãng (Mean Time-to-Distraction — MTTD)
- **Công thức hóa:** Duyệt chuỗi sự kiện theo thứ tự thời gian trong ngày. Một chuỗi liên tiếp các sự kiện thuộc $\mathcal{C}_{\text{prod}} = \{\text{Education}, \text{Coding}, \text{Productivity}\}$ có tổng thời lượng $\tau_j$ (phút) kết thúc ngay khi xuất hiện sự kiện thuộc $\mathcal{C}_{\text{dist}} = \{\text{Social Media}, \text{Entertainment}\}$ tạo thành một quan sát thời gian sống sót trước xao nhãng $\tau_j$. Trên $K$ lần chuyển dịch xao nhãng:
  $$\text{MTTD} = \frac{1}{K} \sum_{j=1}^{K} \tau_j, \qquad \text{Median-TTD} = \text{Median}(\{\tau_1, \dots, \tau_K\})$$
- **Ý nghĩa nhận thức:** Do phân phối thời gian tập trung thường lệch phải mạnh (nhiều lần đứt quãng sau 4–6 phút và vài phiên dài 50 phút), việc báo cáo song song cả `MTTD` và `Median-TTD` giúp người dùng đặt độ dài chu kỳ Pomodoro thực tế (ví dụ: nếu `Median-TTD = 18 phút`, nên bắt đầu bằng Pomodoro `20 phút` để xây dựng cơ bắp chú ý trước khi nâng lên `45 phút`).

#### Câu hỏi 3: Phân bố Độ dài Phiên Tập trung (Focus Session Distribution & Flow State Ratio)
- **Công thức hóa:** Tập các phiên `focus_sessions` có thời lượng $\{d_1, \dots, d_m\}$ (phút) được phân tầng thành 4 vùng nhận thức dựa trên nghiên cứu của Gloria Mark (UC Irvine — mất trung bình ~23 phút để đạt trạng thái tập trung sâu sau gián đoạn):
  1. **Phân mảnh vi mô (Micro-Fragmented):** $d_i < 15\text{ phút}$
  2. **Tập trung Nông / Pomodoro Ngắn:** $15 \le d_i < 30\text{ phút}$
  3. **Trạng thái Dòng chảy (Deep Flow Zone):** $30 \le d_i < 60\text{ phút}$
  4. **Đỉnh nhịp sinh học Ultradian (Ultradian Deep Work):** $d_i \ge 60\text{ phút}$
- **Chỉ số Độ bền Phiên có Trọng số Thời lượng (Length-Biased Session Continuity $\tilde{L}$):** Thay vì dùng trung bình cộng đơn thuần $\bar{d} = \frac{1}{m}\sum d_i$ (vốn bị kéo tụt bất công nếu trong ngày có hai phiên tra cứu tài liệu nhanh 2 phút bên cạnh hai phiên học sâu 60 phút: $\bar{d} = 31$ phút), chúng tôi định nghĩa độ dài liên tục hiệu dụng theo kỳ vọng trọng số thời lượng:
  $$\tilde{L} = \frac{\sum_{i=1}^{m} d_i^2}{\sum_{i=1}^{m} d_i}$$
  Với ví dụ `[60, 60, 2, 2]`, $\tilde{L} = \frac{3600 + 3600 + 4 + 4}{124} = 58.13\text{ phút}$ — phản ánh chính xác rằng 96.8% thời gian học trong ngày của người dùng diễn ra trong các khối Deep Work 60 phút!

#### Câu hỏi 4: Nhịp điệu Ngày trong tuần vs. Cuối tuần (Weekday vs. Weekend Behavioral Pattern)
- **Công thức hóa:** Phân tách vector thời lượng học hàng ngày thành nhóm ngày trong tuần $G_{\text{wd}} = \{T_t : \text{weekday}(t) \in \{0..4\}\}$ và cuối tuần $G_{\text{we}} = \{T_t : \text{weekday}(t) \in \{5, 6\}\}$. Tính **Hệ số Sụt giảm Cuối tuần (Weekend Drop-off Ratio)**:
  $$\Delta_{\text{weekend}} = \frac{\text{Median}(G_{\text{we}}) - \text{Median}(G_{\text{wd}})}{\max(1, \text{Median}(G_{\text{wd}}))}$$
  Đồng thời áp dụng kiểm định phi tham số **Mann-Whitney U** giữa $G_{\text{wd}}$ và $G_{\text{we}}$ để xác định sự khác biệt là quy luật ổn định ($p < 0.05$) hay chỉ do ngẫu nhiên vài tuần đầu.

#### Câu hỏi 5: Kiểm định Tương quan Mạng xã hội vs. Thời lượng Học tập (Social Media vs. Study Time Correlation)
- **Tại sao bắt buộc dùng Tương quan hạng Spearman ($\rho_s$) & Kiểm định Mann-Whitney U thay vì Pearson ($r$)?**
  Dữ liệu hành vi thực tế không tuân theo phân phối chuẩn hai chiều (Bivariate Normal): có những ngày nghỉ ốm 0 phút học hoặc ngày cận thi 600 phút học (ngoại lai mạnh), và quan hệ giữa mạng xã hội $S_t$ với thời gian học $T_t$ thường đơn điệu phi tuyến (dùng mạng xã hội 15–30 phút giải lao hầu như không ảnh hưởng thời gian học, nhưng vượt ngưỡng 120 phút thì chèn ép quỹ thời gian nghiêm trọng).
  - **Hệ số tương quan hạng Spearman ($\rho_s$):** Chuyển chuỗi $(S_1,\dots,S_n)$ và $(T_1,\dots,T_n)$ sang hạng trung bình đồng hạng $R(S_t), R(T_t)$:
    $$\rho_s = \frac{\sum_{t=1}^{n} \left(R(S_t) - \bar{R}_S\right)\left(R(T_t) - \bar{R}_T\right)}{\sqrt{\sum_{t=1}^{n}\left(R(S_t) - \bar{R}_S\right)^2 \sum_{t=1}^{n}\left(R(T_t) - \bar{R}_T\right)^2}} \in [-1, 1]$$
    Kiểm định ý nghĩa thống kê hai phía qua thống kê tiệm cận Student-$t$ với $n - 2$ bậc tự do:
    $$t_{\text{stat}} = \rho_s \sqrt{\frac{n - 2}{1 - \rho_s^2}}, \qquad p\text{-value} = 2 \cdot P\left(|T_{n-2}| \ge |t_{\text{stat}}|\right)$$
  - **Kiểm định Mann-Whitney U Phân nhóm Trung vị:** Chia tập ngày quan sát thành nhóm ngày dùng mạng xã hội cao $A = \{T_t : S_t > \text{Median}(S)\}$ ($n_1$ ngày) và nhóm thấp $B = \{T_t : S_t \le \text{Median}(S)\}$ ($n_2$ ngày):
    $$U_1 = R_1 - \frac{n_1(n_1 + 1)}{2}, \qquad z = \frac{U_1 - \frac{n_1 n_2}{2}}{\sqrt{\frac{n_1 n_2 (n_1 + n_2 + 1)}{12}}}$$
  - **Quy tắc Minh bạch Khoa học:** Hệ thống chỉ kết luận có mối liên hệ có ý nghĩa thống kê khi $n \ge 7$ (khuyến nghị $n \ge 14$), $|\rho_s| \ge 0.30$ và $p < 0.05$, đồng thời đính kèm cảnh báo bắt buộc về biến nhiễu tiềm ẩn (ví dụ: ngày mệt mỏi hoặc áp lực tâm lý có thể đồng thời làm giảm thời gian học và tăng lướt mạng xã hội).

#### Câu hỏi 6: Phân tích Độ dốc Xu hướng Dài hạn (Longitudinal Trend Slope Analysis)
- **Công thức hóa:** Trên cửa sổ $n \in \{14, 30, 90\}$ ngày gần nhất, ước lượng tốc độ cải thiện phong độ $\beta_1$ (phút/ngày) bằng hồi quy bình phương tối thiểu thông thường (OLS):
  $$\beta_1 = \frac{\sum_{t=0}^{n-1} (t - \bar{t})(T_t - \bar{T})}{\sum_{t=0}^{n-1} (t - \bar{t})^2}$$
  Kết hợp đường trung bình trượt mũ kép $\text{EWMA}_7(t)$ (ngắn hạn) cắt lên trên $\text{EWMA}_{30}(t)$ (dài hạn) để phát hiện sớm tín hiệu bứt phá phong độ (Momentum Crossover) hoặc cảnh báo suy giảm kéo dài ($\beta_1 < -3.0\text{ phút/ngày}$ trong 14 ngày liên tiếp).

#### Câu hỏi 7: Độ nhất quán Hoàn thành Mục tiêu & Khả năng Phục hồi Chuỗi (Goal Consistency & Markov Recovery)
- **Công thức hóa:** Gọi $I_t = \mathbb{I}(T_t \ge G_t) \in \{0, 1\}$ là biến chỉ báo đạt mục tiêu ngày $t$. Bên cạnh tỷ lệ hoàn thành $\bar{I} = \frac{1}{n}\sum I_t$ và hệ số biến thiên $CV = \frac{\sigma_T}{\mu_T}$, hệ thống ước lượng **Xác suất Phục hồi Bậc 1 (Bounce-Back Resilience Probability)**:
  $$P_{\text{recover}} = P(I_t = 1 \mid I_{t-1} = 0) = \frac{\sum_{t=2}^{n} \mathbb{I}(I_{t-1} = 0 \land I_t = 1)}{\sum_{t=2}^{n} \mathbb{I}(I_{t-1} = 0)}$$
  Chỉ số $P_{\text{recover}}$ cao ($\ge 0.65$) chứng tỏ người dùng không rơi vào hiệu ứng tâm lý *"bỏ cuộc dây chuyền"* sau một ngày trễ kế hoạch.

### 2.2. Đặc tả Kỹ thuật Ma trận Nhiệt Học tập $7 \times 24$ (7x24 Study Heatmap Specification)

Một lỗi kỹ thuật phổ biến khi xây dựng biểu đồ nhiệt theo giờ là gán toàn bộ thời lượng của một sự kiện vào giờ bắt đầu `start_ts.hour`. Nếu người dùng học liên tục từ `19:30` đến `21:15` (105 phút), cách làm ngây thơ sẽ ghi khống `105 phút` vào ô `19:00` (vượt quá giới hạn vật lý 60 phút của một giờ!) và ghi `0 phút` cho ô `20:00` và `21:00`.

Trong `StudyHeatmapAggregator.compute_heatmap()`, thuật toán **Chia cắt Ranh giới Giờ & Nửa đêm Chính xác (Exact Cross-Hour Boundary Splitting)** hoạt động như sau:
1. Chuyển đổi mọi mốc `start_ts` và `end_ts` sang múi giờ địa phương của người dùng (`ZoneInfo("Asia/Ho_Chi_Minh")`), loại bỏ các bản ghi `is_afk == True` hoặc không thuộc `STUDY_CATEGORIES`.
2. Khởi tạo con trỏ `cursor = start_dt`. Chừng nào `cursor < end_dt`:
   - Xác định mốc đầu giờ kế tiếp: `next_hour = cursor.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)`.
   - Điểm cắt đoạn hiện tại: `segment_end = min(end_dt, next_hour)`.
   - Cộng chính xác số phút `(segment_end - cursor).total_seconds() / 60.0` vào ô `grid_minutes[cursor.weekday(), cursor.hour]`.
   - Dịch chuyển `cursor = segment_end` (tự động lật sang ngày kế tiếp `weekday + 1` và giờ `0` nếu phiên học kéo qua `00:00` nửa đêm!).
3. **Bảo toàn bất biến toán học:** Mỗi ô `(w, h)` trong một ngày đơn lẻ luôn bị chặn chặt trong $[0, 60]$ phút, và tổng toàn bộ 168 ô $\sum_{w=0}^6 \sum_{h=0}^{23} M_{w, h}$ bằng chính xác 100% tổng thời lượng các sự kiện đầu vào tới từng mili-giây.


---

## Chương 7: Hệ Sinh Thái 10 Mô Hình Học Máy & Trí Tuệ Nhân Tạo Cốt Lõi trong LifeAnalytics

LifeAnalytics không nhồi nhét mô hình một cách hình thức; mỗi thuật toán trong hệ sinh thái 10 mô hình dưới đây giải quyết một bài toán quyết định riêng biệt dọc theo vòng đời dữ liệu cá nhân — từ phân loại sự kiện thời gian thực, khám phá cấu trúc thói quen ẩn, phát hiện bất thường, dự báo chuỗi thời gian đến khuyến nghị lịch trình và diễn giải ngôn ngữ tự nhiên an toàn.

```mermaid
flowchart LR
    SILVER["Silver Events & Sessions (Cleaned & Merged)"] --> M3["3. Logistic Regression + TF-IDF (Tier 2)"]
    SILVER --> M9["9. Multilingual MiniLM Embeddings (Tier 3)"]
    M3 --> GOLD["Gold Daily & Weekly Feature Store"]
    M9 --> GOLD
    GOLD --> M1["1. K-Means (Day Archetypes)"]
    GOLD --> M2["2. DBSCAN (Session Habit Clusters)"]
    GOLD --> M6["6. Isolation Forest (Burnout / Binge Anomalies)"]
    GOLD --> M4["4. Random Forest (Distraction Risk & Importance)"]
    GOLD --> M5["5. XGBoost (Next-Day Study & Goal Prediction)"]
    GOLD --> M7["7. Prophet / SARIMA (7-14d Focus Forecasting)"]
    M5 --> M8["8. Contextual Bandit / Recommender (Optimal Study Schedule)"]
    M7 --> M8
    M1 --> M10["10. Grounded LLM / Statistical Narrator (Non-Causal Insights)"]
    M6 --> M10
    M8 --> M10
```

### 3.1. Phân tích Kỹ thuật Chi tiết Từng Mô hình

#### Mô hình 1: K-Means Clustering — Phân cụm Nguyên mẫu Ngày Hành vi (`DayArchetypeClusterer`)
- **Đặc trưng đầu vào ($\mathbf{x}_t \in \mathbb{R}^6$):** `[productive_minutes, leisure_minutes, social_media_minutes, avg_focus_session_minutes, context_switches, focus_score]` được chuẩn hóa Z-score (`StandardScaler`: $\tilde{x}_{t,j} = \frac{x_{t,j} - \mu_j}{\sigma_j}$) để ngăn các biến có biên độ hàng trăm phút lấn át số lần chuyển ngữ cảnh.
- **Hàm mục tiêu / Đầu ra:** Cực tiểu hóa tổng bình phương khoảng cách nội cụm (Within-Cluster Sum of Squares — WCSS):
  $$\min_{\{\mathcal{S}_k\}_{k=1}^K} \sum_{k=1}^{K} \sum_{\tilde{\mathbf{x}}_t \in \mathcal{S}_k} \|\tilde{\mathbf{x}}_t - \boldsymbol{\mu}_k\|_2^2$$
  Sau khi hội tụ (`n_init=10`), tâm cụm được biến đổi ngược $\boldsymbol{\mu}_k^{\text{orig}} = \text{Scaler}^{-1}(\boldsymbol{\mu}_k)$ và tự động gán nhãn ngữ nghĩa thông qua chỉ số thống trị tập trung $D_k = \mu_{\text{prod},k} - 0.90\mu_{\text{leisure},k} + 1.50\mu_{\text{session},k} - 1.00\mu_{\text{switch},k}$ thành các nguyên mẫu: **`High-Study`**, **`Balanced`**, **`High-Entertainment`**, và **`Light-Activity`** ($K=4$).
- **Lý do lựa chọn:** Nhanh ($O(N \cdot K \cdot d \cdot I)$), tâm cụm có tính giải thích trực quan tuyệt vời cho người dùng cuối trên biểu đồ Radar. Chọn $K \in \{2, 3, 4\}$ tự động qua hệ số **Silhouette Score**.
- **Ngưỡng Cold-Start:** Tối thiểu **14 ngày** (ổn định cao từ **30 ngày**). Dưới 14 ngày dùng phân ngưỡng quy tắc theo tỷ lệ hoàn thành mục tiêu.
- **Cạm bẫy & Khắc phục:** (1) *Hoán vị nhãn ngẫu nhiên (Label Switching)* giữa các lần chạy lại $\rightarrow$ Khắc phục triệt để bằng hàm định danh tâm cụm tất định `_interpret_centroids()`. (2) *Nhạy cảm với ngày ngoại lai cực đoan* $\rightarrow$ Lọc hoặc winsorize tại bách phân vị 99% trước khi fit tâm cụm.

#### Mô hình 2: DBSCAN — Phân cụm Mật độ Phiên Tập trung & Khám phá Thói quen Tự nhiên
- **Đặc trưng đầu vào ($\mathbf{z}_i \in \mathbb{R}^3$ cho mỗi phiên `focus_session`):** `[\sin(2\pi m_i / 1440), \cos(2\pi m_i / 1440), \text{scaled\_duration}_i]`, trong đó $m_i \in [0, 1440)$ là phút bắt đầu trong ngày được mã hóa lượng giác vòng tròn để `23:50` và `00:10` nằm sát cạnh nhau trong không gian Euclid!
- **Hàm mục tiêu / Đầu ra:** Gom cụm các vùng mật độ cao có ít nhất `min_samples` phiên trong bán kính $\varepsilon$, gán nhãn `-1` cho các phiên rời rạc ngẫu nhiên.
- **Lý do lựa chọn:** Khác với K-Means ép mọi phiên phải thuộc về một cụm hình cầu, DBSCAN không cần biết trước người dùng có 1, 2 hay 3 ca học cố định mỗi ngày, đồng thời tự động tách các phiên học ngẫu hứng bất thường thành nhiễu (`noise = -1`).
- **Ngưỡng Cold-Start:** Tối thiểu **21 ngày** (~60–100 phiên tập trung).
- **Cạm bẫy & Khắc phục:** Nhạy cảm với siêu tham số $(\varepsilon, \text{min\_samples})$ khi mật độ phiên giữa các người dùng khác nhau $\rightarrow$ Tự động ước lượng $\varepsilon$ từ điểm gãy (knee point) của đồ thị khoảng cách láng giềng gần nhất thứ $k$ ($k$-distance graph, với $k = 5$).

#### Mô hình 3: Multinomial Logistic Regression (+ Word/Char TF-IDF) — Phân loại Hoạt động Tầng 2 (`TfidfLinearClassifier`)
- **Đặc trưng đầu vào:** Vector thưa ghép `FeatureUnion` giữa Word N-gram `(1, 2)` và Character Word-Boundary N-gram `(3, 5)` với `sublinear_tf=True` trên chuỗi ngữ cảnh hợp nhất `(app, domain, url_path, cleaned_title)`.
- **Hàm mục tiêu / Đầu ra:** Phân phối xác suất hậu nghiệm trên 7 lớp hoạt động $\hat{\mathbf{p}} \in \Delta^6$, tối ưu Cross-Entropy có điều chuẩn $L_2$ (`C=2.5`, `class_weight="balanced"`) và trọng số mẫu học chủ động `sample_weight = 3.5` cho dữ liệu phản hồi người dùng.
- **Lý do lựa chọn:** Suy luận dưới `1 ms` trên CPU, dung lượng lưu trữ mô hình `< 2 MB`, xác suất đầu ra được hiệu chỉnh tốt để làm cổng điều phối (`confidence gate`) sang Tầng 3, huấn luyện lại toàn cục dưới `150 ms`.
- **Ngưỡng Cold-Start:** **Ngày 0** (nhờ tập hạt giống song ngữ gốc `DEFAULT_BILINGUAL_SEED_CORPUS`), cá nhân hóa mạnh chỉ sau **10–20 mẫu feedback**.
- **Cạm bẫy & Khắc phục:** Hiện tượng trôi từ vựng khi sinh viên sang học kỳ mới (môn học mới) $\rightarrow$ Cơ chế Active Learning phát hiện biên xác suất thấp và cập nhật `FeedbackStore` + huấn luyện lại hàng đêm.

#### Mô hình 4: Random Forest (Classifier & Regressor) — Dự báo Nguy cơ Xao nhãng Phiên & Phân tích Tầm quan trọng Đặc trưng
- **Đặc trưng đầu vào ($\mathbf{x}_{\text{session}} \in \mathbb{R}^{10}$):** Giờ trong ngày (mã hóa $\sin/\cos$), thứ trong tuần, thời lượng đã học tích lũy từ sáng, thời gian nghỉ kể từ phiên trước, số lần chuyển tab trong 15 phút đầu phiên, tỷ lệ pin/thiết bị di động mở song song, điểm Focus trung bình 3 ngày gần nhất, thời lượng ngủ đêm trước (V3.0).
- **Hàm mục tiêu / Đầu ra:** Xác suất phiên học hiện tại bị đứt gãy sớm dưới 20 phút $P(\text{PrematureBreak} = 1 \mid \mathbf{x}_{\text{session}})$ cùng vector tầm quan trọng đặc trưng hoán vị (Permutation / Gini Feature Importance).
- **Lý do lựa chọn:** Tổ hợp Bagging của hàng trăm cây quyết định không cần chuẩn hóa tuyến tính, nắm bắt xuất sắc tương tác bậc cao (ví dụ: *"sau 22:30 VÀ đã học > 4 tiếng từ sáng VÀ điện thoại đang hoạt động $\rightarrow$ nguy cơ xao nhãng 84%"*), chống quá khớp (overfitting) cực tốt khi kích thước mẫu vừa phải ($N = 100\text{–}300$ phiên).
- **Ngưỡng Cold-Start:** Tối thiểu **14–21 ngày** (~50+ phiên tập trung).
- **Cạm bẫy & Khắc phục:** Gini importance thiên vị các biến liên tục nhiều giá trị $\rightarrow$ Sử dụng **Permutation Importance** trên tập kiểm định theo thời gian (Time-based Split) để xếp hạng yếu tố gây mất tập trung trung thực.

#### Mô hình 5: XGBoost (Extreme Gradient Boosting) — Dự báo Hiệu suất Ngày Kế tiếp & Xác suất Đạt Mục tiêu Tuần
- **Đặc trưng đầu vào ($\mathbf{x}_t \in \mathbb{R}^{14}$ — Tabular Lagged Features):** `study_min_lag1`, `study_min_lag2`, `study_min_lag7` (cùng thứ tuần trước), `rolling_mean_7d`, `rolling_std_7d`, `social_min_lag1`, `late_night_screen_after_23h_lag1`, `focus_score_lag1`, `streak_length`, `calendar_busy_minutes_tomorrow`, `remaining_weekly_goal_deficit`, `is_weekend_tomorrow`.
- **Hàm mục tiêu / Đầu ra:** Tối ưu hàm mục tiêu tăng cường gradient bậc hai (Second-order Taylor expansion với phạt phức tạp cây $\Omega(f_m) = \gamma T + \frac{1}{2}\lambda \|\mathbf{w}\|^2$):
  - Hồi quy Huber / Squared Error dự báo $\hat{T}_{\text{study}, t+1}$ (lưu vào bảng `predictions`).
  - Phân loại nhị phân Logistic dự báo xác suất hoàn thành mục tiêu tuần $P(\text{WeeklyGoalMet} = 1)$ vào ngày Thứ Năm để cảnh báo sớm nếu người dùng có nguy cơ hụt KPI tuần.
- **Lý do lựa chọn:** Đạt độ chính xác đầu bảng (State-of-the-Art) trên dữ liệu bảng có cấu trúc (Tabular Time-Series Features), xử lý tự nhiên giá trị khuyết (`missing values` khi người dùng chưa kết nối Google Calendar hoặc dữ liệu giấc ngủ).
- **Ngưỡng Cold-Start:** Tối thiểu **30 ngày** cho mô hình cá nhân (có thể khởi tạo trước từ ngày 14 bằng mô hình Ridge tuyến tính đơn giản).
- **Cạm bẫy & Khắc phục:** (1) *Rò rỉ dữ liệu tương lai (Data Leakage)* nếu dùng K-Fold ngẫu nhiên $\rightarrow$ Bắt buộc dùng **`TimeSeriesSplit` (Expanding Window Validation)**. (2) *Quá khớp trên chuỗi ngắn* $\rightarrow$ Giới hạn `max_depth = 3`, `min_child_weight = 5`, `subsample = 0.8`, `early_stopping_rounds = 15`.

#### Mô hình 6: Isolation Forest — Phát hiện Ngày Hành vi Bất thường (`BehavioralAnomalyDetector`)
- **Đặc trưng đầu vào:** Ma trận hành vi hàng ngày $\mathbf{X} \in \mathbb{R}^{N \times 6}$ (`productive_minutes`, `leisure_minutes`, `social_media_minutes`, `avg_focus_session_minutes`, `context_switches`, `focus_score`).
- **Hàm mục tiêu / Đầu ra:** Chia cắt không gian ngẫu nhiên bằng rừng cây cô lập (`n_estimators = 150`); điểm bất thường $s(\mathbf{x}, n) = 2^{-\frac{E(h(\mathbf{x}))}{c(n)}}$ tiến sát $1.0$ khi điểm dữ liệu bị cô lập chỉ sau rất ít nhát cắt. Kết hợp giải thích hậu nghiệm bằng **Robust MAD Z-Score**:
  $$z_{\text{robust}, j} = \frac{x_j - \text{Median}(X_{\cdot, j})}{1.4826 \cdot \text{MAD}(X_{\cdot, j})}$$
  để chỉ đích danh chiều lệch chuẩn lớn nhất (`dominant_feature`, ví dụ: `"social_media_minutes"` tăng vọt $+4.8\sigma$ hoặc `"productive_minutes"` sụt giảm đột ngột).
- **Lý do lựa chọn:** Hoàn toàn không giám sát (Unsupervised), độ phức tạp tuyến tính, không giả định phân phối chuẩn đa chiều (vượt trội hơn Elliptic Envelope / Mahalanobis distance trên dữ liệu hành vi lệch).
- **Ngưỡng Cold-Start:** Hoạt động cơ bản từ **10–14 ngày**, tin cậy cao từ **30 ngày** (`contamination = 0.08..0.10`).
- **Cạm bẫy & Khắc phục:** Đánh dấu nhầm ngày nghỉ lễ chủ động là bất thường tiêu cực $\rightarrow$ Đối chiếu lịch Google Calendar / cờ nghỉ phép trước khi phát cảnh báo Burnout.

#### Mô hình 7: Time Series Forecasting (Prophet / SARIMA) — Dự báo Quỹ đạo Học tập Đa Tầng Mùa vụ
- **Đặc trưng đầu vào:** Chuỗi thời gian đơn biến/đa biến theo ngày $\{(t, y_t)\}_{t=1}^N$ với $y_t$ là `study_minutes` hoặc `focus_score`, kèm biến ngoại sinh nhị phân kỳ thi / ngày lễ (`exogenous holiday/exam regressors`).
- **Hàm mục tiêu / Đầu ra:** Mô hình cộng tính phân rã (Prophet):
  $$y(t) = g(t) + s_{\text{weekly}}(t) + h_{\text{events}}(t) + \epsilon_t$$
  trong đó $g(t)$ là xu hướng tuyến tính từng khúc có điểm gãy tự động (`changepoints`), $s_{\text{weekly}}(t) = \sum_{m=1}^3 \left(a_m \cos\frac{2\pi m t}{7} + b_m \sin\frac{2\pi m t}{7}\right)$ là chuỗi Fourier chu kỳ 7 ngày, và khoảng dự báo bất định 80%/95% cho 7–14 ngày kế tiếp (hoặc $\text{SARIMA}(1,1,1)(1,1,0)_7$ cho chuỗi ngắn ổn định).
- **Lý do lựa chọn:** Giải thích tách bạch cho người dùng biết sự thay đổi tuần này là do *nhịp mùa vụ cuối tuần tự nhiên* ($s_{\text{weekly}}$) hay do *thay đổi xu hướng dài hạn thực sự* ($g(t)$), chịu đựng cực tốt các ngày khuyết dữ liệu (quên bật máy).
- **Ngưỡng Cold-Start:** Tối thiểu **21–28 ngày** (3–4 chu kỳ tuần đầy đủ để ước lượng $s_{\text{weekly}}$).
- **Cạm bẫy & Khắc phục:** Dự báo âm ở cận dưới khoảng tin cậy khi phương sai lớn $\rightarrow$ Áp dụng biến đổi $\log(1 + y_t)$ hoặc ngưỡng sàn vật lý $[0, 1440]$ phút.

#### Mô hình 8: Personalized Schedule Recommendation System — Hệ Gợi ý Khung giờ Học tập Tối ưu (Contextual Utility & Bandit)
- **Đặc trưng đầu vào:** Ma trận xác suất thành công lịch sử theo từng khe giờ $P(\text{DeepFocus} \mid w, h)$ từ Heatmap $7 \times 24$, danh sách khe trống thực tế từ Google Calendar $\mathcal{F}_{\text{free}}$, độ khó & thời lượng ước tính của mục tiêu trong `user_goals`, và mức mệt mỏi tích lũy trong ngày.
- **Hàm mục tiêu / Đầu ra:** Xếp hạng và đề xuất Top-3 khung giờ học tối ưu trong ngày tiếp theo bằng hàm hữu dụng có thưởng khám phá **Upper Confidence Bound (Contextual UCB)**:
  $$\text{Score}(w, h) = \hat{\mu}_{\text{purity}}(w, h) + \beta \sqrt{\frac{\ln N_{\text{total}}}{1 + n_{w, h}}} - \gamma \cdot \text{FatiguePenalty}(h)$$
- **Lý do lựa chọn:** Nếu chỉ gợi ý mãi khung giờ cũ (Pure Exploitation), hệ thống không bao giờ phát hiện ra người dùng thực chất học sáng sớm `06:30–08:00` còn hiệu quả hơn tối muộn; thành phần khám phá $\beta \sqrt{\frac{\ln N}{1 + n_{w,h}}}$ nhẹ nhàng đề xuất thử nghiệm các khe giờ trống tiềm năng rồi cập nhật hậu nghiệm từ kết quả thực tế!
- **Ngưỡng Cold-Start:** Hoạt động từ **7 ngày** (kết hợp prior sinh học chuẩn `08:00–11:00` và `19:30–21:30`).
- **Cạm bẫy & Khắc phục:** Gợi ý trùng lịch họp đột xuất $\rightarrow$ Ràng buộc cứng `hard_filter` loại bỏ mọi khe giờ giao thoa với sự kiện `busy` trên Google Calendar trước khi chấm điểm.

#### Mô hình 9: Multilingual NLP Embeddings (`paraphrase-multilingual-MiniLM-L12-v2`) — Phân giải Ngữ nghĩa Đa Ngôn ngữ Tầng 3
- **Đặc trưng đầu vào:** Chuỗi văn bản tiêu đề và đường dẫn đã làm sạch PII (`_compose_feature_text`), độ dài tối đa 128 WordPiece tokens tiếng Việt + tiếng Anh.
- **Hàm mục tiêu / Đầu ra:** Vector nhúng chuẩn hóa $\mathbf{e} \in \mathbb{S}^{383}$ ($\|\mathbf{e}\|_2 = 1$), so khớp tích vô hướng Cosine với ma trận tâm nguyên mẫu $\mathbf{P} \in \mathbb{R}^{7 \times 384}$ để phân giải ngữ cảnh đa mục đích.
- **Lý do lựa chọn:** Kiến trúc Siamese Transformer chưng cất (12 lớp, 384 chiều) căn chỉnh không gian câu đa ngôn ngữ xuất sắc — câu tiếng Việt `"giải thích thuật toán quy hoạch động"` và câu tiếng Anh `"dynamic programming algorithm lecture"` nằm gần nhau trong cùng một lân cận hình học mà không cần dịch máy trung gian!
- **Ngưỡng Cold-Start:** **Zero-shot ngay từ Ngày 0** không cần dữ liệu gán nhãn của người dùng.
- **Cạm bẫy & Khắc phục:** Chi phí khởi tạo RAM (~450 MB nếu chạy PyTorch nguyên bản) $\rightarrow$ Đóng gói tùy chọn lượng tử hóa **ONNX Runtime INT8 (~115 MB)** cho bản Production và tích hợp sẵn **`concept_subspace_fallback`** không tốn RAM cho chế độ siêu nhẹ.

#### Mô hình 10: Grounded LLM Insight Narration Engine — Tổng hợp Nhận định Ngôn ngữ Tự nhiên Chống Ảo giác & Phi Nhân quả (`InsightGenerator`)
- **Đặc trưng đầu vào:** **Chỉ nhận JSON thống kê tổng hợp đã kiểm chứng** (`spearman_rho`, `p_value`, `sample_size_days`, `peak_2h_window`, `median_study_when_high_social`, `slope_minutes_per_day`) — tuyệt đối **không gửi log thô hay URL riêng tư** ra mô hình ngôn ngữ bên ngoài.
- **Hàm mục tiêu / Đầu ra:** Bản tin phân tích ngắn gọn 3–4 câu tiếng Việt tự nhiên lưu vào bảng `insights`, giúp người dùng hiểu ngay ý nghĩa thực tiễn của các con số thống kê.
- **Lý do lựa chọn & Hàng rào An toàn Kép (Dual Safety Guardrails):**
  1. **Deterministic Template-First Architecture:** Trong 90% trường hợp chuẩn, `InsightGenerator.generate_from_summaries()` sinh câu nhận định bằng khung mẫu thống kê tất định (0 đồng chi phí API, 0% rủi ro bịa số liệu, độ trễ `< 1 ms`).
  2. **Post-Generation Causal & Numeric Guardrail (`validate_and_enforce_non_causality`):** Khi bật chế độ diễn giải mở rộng qua LLM (Local Ollama Qwen/Llama hoặc Cloud API opt-in), bộ hậu kiểm quét biểu thức chính quy cấm tuyệt đối mọi khẳng định nhân quả ngụy biện (`"gây ra"`, `"là nguyên nhân trực tiếp"`, `"directly causes"`, `"proves that"`) và bắt buộc đính kèm tuyên bố chuẩn khoa học dữ liệu: *"Mối tương quan thống kê không đồng nghĩa với quan hệ nhân quả (Correlation != Causation)"*.

### 3.2. Bảng Ma trận Tổng hợp 10 Mô hình Học máy trong LifeAnalytics

| # | Mô hình | Bài toán Phục vụ | Loại Học máy | Dữ liệu Tối thiểu (Cold-Start) | Tần suất Chạy | Nơi Lưu Đầu ra |
| :-: | :--- | :--- | :--- | :---: | :--- | :--- |
| **1** | **K-Means** | Phân cụm nguyên mẫu ngày (`High-Study`, `Balanced`, `High-Entertainment`) | Unsupervised Clustering | 14 ngày | Hàng tuần / Batch đêm | `daily_metrics` / `insights` |
| **2** | **DBSCAN** | Khám phá cụm thói quen phiên học theo khung giờ vòng tròn | Density Clustering | 21 ngày | Hàng tuần | `insights` |
| **3** | **Logistic Regression + TF-IDF** | Phân loại hoạt động Tầng 2 + Học chủ động có trọng số | Supervised Linear NLP | **0 ngày** (Seed) | Real-time (`<1 ms`) | `activity_events` |
| **4** | **Random Forest** | Dự báo nguy cơ đứt gãy phiên sớm & Xếp hạng yếu tố gây xao nhãng | Supervised Bagging | 14–21 ngày | Đầu phiên / Hàng ngày | `predictions` / `insights` |
| **5** | **XGBoost** | Dự báo số phút học ngày mai & Xác suất đạt KPI tuần | Gradient Boosted Trees | 30 ngày | Batch mỗi đêm `00:15` | `predictions` |
| **6** | **Isolation Forest** | Phát hiện ngày bất thường (Burnout / Binge-scroll) + MAD Z-score | Unsupervised Anomaly | 10–14 ngày | Batch mỗi đêm `00:15` | `insights` |
| **7** | **Prophet / SARIMA** | Dự báo xu hướng & mùa vụ tuần cho 7–14 ngày kế tiếp | Time-Series Forecasting | 21–28 ngày | Hàng ngày / Hàng tuần | `predictions` |
| **8** | **Contextual UCB Recommender** | Gợi ý Top-3 khung giờ vàng học tập khớp lịch trống | Contextual Bandit / Ranking | 7 ngày | Mỗi sáng `06:00` | `predictions` / UI |
| **9** | **Multilingual MiniLM-L12-v2** | Phân giải ngữ nghĩa đa mục đích (ChatGPT / YouTube / Chrome) | Pretrained Transformer | **0 ngày** (Zero-shot) | On-demand Tier 3 | `activity_events` |
| **10** | **Grounded Insight Narrator** | Chuyển hóa JSON thống kê thành lời khuyên phi nhân quả | Deterministic + Guarded LLM | 3–7 ngày | Sau mỗi batch Gold | `insights` |

---

## Chương 8: Đặc Tả Toán Học Chỉ Số Tập Trung Focus Score (0–100) & Playbook Thành Viên 2 (Ming)

Chỉ số **Focus Score** ($\in [0, 100]$) trong `ml_engine/scoring/focus_score.py` là thước đo định lượng trung tâm của nền tảng LifeAnalytics. Thay vì chấm điểm cảm tính hay chỉ đếm thô số giờ mở máy (vốn khuyến khích lối học đối phó ngồi lỳ trước màn hình nhưng chuyển tab liên tục), công thức Focus Score tổng hợp có trọng số **4 trụ cột hành vi độc lập** với các hàm chuẩn hóa trơn, đơn điệu chặt và bị chặn toán học.

### 4.1. Công thức Tổng hợp & Phân rã 4 Thành phần (35% · 30% · 20% · 15%)

$$\text{FocusScore} = \text{clip}_{[0, 100]}\Big(w_1 S_{\text{goal}} + w_2 S_{\text{continuity}} + w_3 S_{\text{purity}} + w_4 S_{\text{completion}}\Big)$$

Với bộ trọng số chuẩn mặc định $\mathbf{w}_0 = (w_1, w_2, w_3, w_4) = (0.35,\; 0.30,\; 0.20,\; 0.15)$, thỏa mãn $\sum_{i=1}^4 w_i = 1.0$:

#### 1. Thành phần 1 ($w_1 = 35\%$): Tỷ lệ Đạt Mục tiêu Thời lượng Học tập / Làm việc ($S_{\text{goal}}$)
Gọi $T_{\text{study}} \ge 0$ là tổng số phút hoạt động thực ròng (đã trừ Smart AFK và hợp nhất đa thiết bị) thuộc nhóm năng suất, và $G_{\text{study}} > 0$ là mục tiêu phút hàng ngày người dùng đặt ra (mặc định $240\text{ phút} = 4\text{ giờ}$):

$$S_{\text{goal}} = 100 \cdot \min\left(1.0,\; \frac{\max(0, T_{\text{study}})}{G_{\text{study}}}\right) \in [0, 100]$$

- **Tính chất:** Tuyến tính trực quan trên miền $[0, G_{\text{study}}]$ và bão hòa tại $100$ khi $T_{\text{study}} \ge G_{\text{study}}$ nhằm **chống khuyến khích học quá tải gây kiệt sức (Anti-Burnout Cap)** — người dùng đặt mục tiêu 4 giờ và hoàn thành trọn vẹn 4 giờ chất lượng cao xứng đáng nhận trọn 100/100 ở trụ cột kỷ luật thời lượng mà không bị ép thức khuya cày 10 giờ.

#### 2. Thành phần 2 ($w_2 = 30\%$): Độ Bền Phiên Tập trung Sâu ($S_{\text{continuity}}$)
Gọi $\{d_1, \dots, d_m\}$ là danh sách độ dài (phút) của các phiên tập trung trong ngày. Độ dài liên tục hiệu dụng có trọng số thời lượng là $\tilde{L} = \frac{\sum_{i=1}^m d_i^2}{\sum_{i=1}^m d_i}$ (hoặc trung bình phiên $\bar{L}$ khi đầu vào ở dạng tổng hợp). Với mốc tham chiếu trạng thái dòng chảy chuẩn $L_{\text{ref}} = 45\text{ phút}$, hàm bão hòa mũ được định nghĩa:

$$S_{\text{continuity}}(\tilde{L}) = 100 \cdot \left(1 - \exp\left(-\frac{\ln 5}{L_{\text{ref}}} \cdot \max(0, \tilde{L})\right)\right) = 100 \cdot \left(1 - 5^{-\tilde{L} / 45}\right) \in [0, 100)$$

- **Các điểm mốc hiệu chuẩn nhận thức:**
  - $\tilde{L} = 0\text{ phút} \implies S_{\text{continuity}} = 0.00$
  - $\tilde{L} = 15\text{ phút} \implies S_{\text{continuity}} = 41.52$ (phân mảnh ngắn)
  - $\tilde{L} = 25\text{ phút} \implies S_{\text{continuity}} = 59.10$ (1 chu kỳ Pomodoro cơ bản)
  - $\tilde{L} = 45\text{ phút} \implies S_{\text{continuity}} = 80.00$ (chuẩn tiết học đại học / Deep Work)
  - $\tilde{L} = 90\text{ phút} \implies S_{\text{continuity}} = 96.00$ (đỉnh chu kỳ sinh học Ultradian 90 phút)

#### 3. Thành phần 3 ($w_3 = 20\%$): Độ Tinh khiết Chú ý — Phạt Chuyển Ngữ cảnh & Đa nhiệm Chồng lấn ($S_{\text{purity}}$)
Gọi $N_{\text{switch}} \ge 0$ là số lần chuyển sang ứng dụng gây xao nhãng, $T_{\text{social}} \ge 0$ là số phút mạng xã hội, và $T_{\text{overlap}} \ge 0$ là số phút đa nhiệm chồng lấn đa thiết bị (ví dụ: vừa mở IDE trên laptop vừa lướt điện thoại — do module `interval_merger.py` của Hưng gắn cờ `is_multitasking_overlap`). Định nghĩa 3 cường độ nhiễu chuẩn hóa:

$$\lambda_{\text{switch}} = \frac{N_{\text{switch}}}{\max\left(1.0,\; \frac{T_{\text{study}} + T_{\text{social}}}{60}\right)}, \qquad \rho_{\text{social}} = \frac{T_{\text{social}}}{\max(60.0,\; T_{\text{study}} + T_{\text{social}})}, \qquad \rho_{\text{overlap}} = \frac{T_{\text{overlap}}}{\max(30.0,\; T_{\text{study}})}$$

Chỉ số gánh nặng xao nhãng tổng hợp $D$ và điểm tinh khiết suy giảm mũ:

$$D = \alpha_s \lambda_{\text{switch}} + \alpha_d \rho_{\text{social}} + \alpha_m \rho_{\text{overlap}}, \qquad S_{\text{purity}} = 100 \cdot \exp(-D) \in (0, 100]$$

với hệ số phạt đã hiệu chuẩn $(\alpha_s, \alpha_d, \alpha_m) = (0.06,\; 1.20,\; 1.50)$. Lưu ý $\alpha_m = 1.50 > \alpha_d = 1.20$: việc lướt mạng xã hội **ngay trong lúc đang học** ($T_{\text{overlap}}$) bị phạt nặng hơn đáng kể so với việc dùng mạng xã hội vào giờ nghỉ giải lao tách biệt hoàn toàn khỏi ca học!

#### 4. Thành phần 4 ($w_4 = 15\%$): Tỷ lệ Hoàn thành Đầu việc Mục tiêu Ngày ($S_{\text{completion}}$)
Với $K_{\text{done}}$ đầu việc hoàn thành trên tổng số $K_{\text{total}}$ đầu việc cam kết trong bảng `user_goals`:

$$S_{\text{completion}} = \begin{cases} 100 \cdot \text{clip}_{[0, 1]}\left(\dfrac{K_{\text{done}}}{K_{\text{total}}}\right) & \text{nếu } K_{\text{total}} > 0 \\ S_{\text{goal}} & \text{nếu } K_{\text{total}} = 0 \text{ (Fallback công bằng khi người dùng chỉ đặt mục tiêu số giờ)} \end{cases}$$

#### Phân hạng Định tính Tiếng Việt Chuẩn hóa (`QUALITATIVE_BANDS`)
- **`[80.0, 100.0]` — `Xuất sắc`:** Kỷ luật cao, phiên học liền mạch $\ge 45$ phút, hầu như không bị phân mảnh đa thiết bị.
- **`[65.0, 80.0)` — `Khá tốt`:** Đạt phần lớn mục tiêu, duy trì nhịp Pomodoro tốt, xao nhãng trong ngưỡng kiểm soát.
- **`[45.0, 65.0)` — `Trung bình`:** Có nỗ lực học tập nhưng phiên ngắn hoặc chịu ảnh hưởng rõ rệt từ chuyển đổi ngữ cảnh.
- **`[0.0, 45.0)` — `Cần cải thiện`:** Hụt sâu mục tiêu thời lượng hoặc bị xao nhãng dày đặc chiếm quyền chú ý.

### 4.2. Phân tích Độ nhạy Đạo hàm Riêng (Sensitivity Analysis)

Lấy đạo hàm riêng của $\text{FocusScore}$ theo các biến hành vi chính (trên miền chưa bão hòa $0 < T_{\text{study}} < G_{\text{study}}$ và $K_{\text{total}} > 0$):

1. **Độ nhạy theo thời lượng học $\frac{\partial \text{FocusScore}}{\partial T_{\text{study}}} > 0$:**
   $$\frac{\partial \text{FocusScore}}{\partial T_{\text{study}}} = \frac{35}{G_{\text{study}}} + 0.20 \cdot S_{\text{purity}} \cdot \left(-\frac{\partial D}{\partial T_{\text{study}}}\right) > 0$$
   Với $G_{\text{study}} = 240\text{ phút}$, mỗi **30 phút** học ròng tăng thêm đóng góp trực tiếp $+4.38$ điểm ở trụ cột mục tiêu, cộng thêm phần thưởng gián tiếp do làm giảm tỷ trọng lấn át của mạng xã hội $\rho_{\text{social}}$.
2. **Độ nhạy theo độ dài phiên tập trung $\frac{\partial \text{FocusScore}}{\partial \tilde{L}} > 0$:**
   $$\frac{\partial \text{FocusScore}}{\partial \tilde{L}} = 30 \cdot \frac{\ln 5}{45} \cdot 5^{-\tilde{L}/45} \approx 1.073 \cdot 5^{-\tilde{L}/45} > 0$$
   Đạo hàm dương nghiêm ngặt và giảm dần biên tế: nâng độ dài phiên từ `10 phút` lên `30 phút` giúp tổng điểm nhảy vọt **$+11.6$ điểm**, khuyến khích mạnh mẽ người dùng gộp các mảnh vụn thời gian thành khối tập trung sâu, trong khi từ `75 phút` lên `95 phút` chỉ tăng nhẹ $+1.4$ điểm để người dùng chủ động đứng dậy nghỉ giải lao bảo vệ mắt.
3. **Độ nhạy phạt gián đoạn $\frac{\partial \text{FocusScore}}{\partial N_{\text{switch}}} < 0$ và $\frac{\partial \text{FocusScore}}{\partial T_{\text{overlap}}} < 0$:**
   $$\frac{\partial \text{FocusScore}}{\partial N_{\text{switch}}} = -0.20 \cdot \frac{0.06}{H_{\text{active}}} \cdot S_{\text{purity}} < 0, \qquad \frac{\partial \text{FocusScore}}{\partial T_{\text{overlap}}} = -0.20 \cdot \frac{1.50}{\max(30, T_{\text{study}})} \cdot S_{\text{purity}} < 0$$
   Chứng minh chặt chẽ tính **đơn điệu ngược nghiêm ngặt** đối với mọi hành vi gây nhiễu chú ý.

### 4.3. Bảng Mô phỏng Số học Thực tế (Worked Simulator Scenarios)

Bảng dưới đây đối chiếu kết quả tính toán chính xác từ hàm `compute_focus_score()` trên 3 kịch bản điển hình (cùng mục tiêu $G_{\text{study}} = 240\text{ phút} = 4\text{ giờ}$, $K_{\text{total}} = 4$ đầu việc):

| Chỉ số Đầu vào / Đầu ra | Kịch bản A: Ngày Ôn thi Deep Work | Kịch bản B: Ngồi bàn học lâu nhưng Đa nhiệm Điện thoại | Kịch bản C: Ngày Xao nhãng Cao |
| :--- | :---: | :---: | :---: |
| `study_minutes` ($T_{\text{study}}$) | `250 phút` | `210 phút` | `60 phút` |
| `avg_focus_session_minutes` ($\tilde{L}$) | `55 phút` | `16 phút` | `9 phút` |
| `context_switches` ($N_{\text{switch}}$) | `3 lần` | `28 lần` | `42 lần` |
| `social_media_minutes` ($T_{\text{social}}$) | `15 phút` | `95 phút` | `210 phút` |
| `multitasking_overlap_minutes` ($T_{\text{overlap}}$) | `0 phút` | `45 phút` | `30 phút` |
| `completed_goals` ($K_{\text{done}} / K_{\text{total}}$) | `4 / 4` | `2 / 4` | `1 / 4` |
| **1. $S_{\text{goal}}$ ($\times 0.35$)** | `100.00` $\rightarrow$ **`35.00`** | `87.50` $\rightarrow$ **`30.63`** | `25.00` $\rightarrow$ **`8.75`** |
| **2. $S_{\text{continuity}}$ ($\times 0.30$)** | `86.01` $\rightarrow$ **`25.80`** | `43.55` $\rightarrow$ **`13.07`** | `27.52` $\rightarrow$ **`8.26`** |
| **3. $S_{\text{purity}}$ ($\times 0.20$)** | `89.76` $\rightarrow$ **`17.95`** | `35.82` $\rightarrow$ **`7.16`** | `12.69` $\rightarrow$ **`2.54`** |
| **4. $S_{\text{completion}}$ ($\times 0.15$)** | `100.00` $\rightarrow$ **`15.00`** | `50.00` $\rightarrow$ **`7.50`** | `25.00` $\rightarrow$ **`3.75`** |
| **Tổng điểm `FocusScore`** | **`93.75 / 100`** | **`58.36 / 100`** | **`23.30 / 100`** |
| **Phân hạng (`qualitative_band`)** | **`Xuất sắc`** | **`Trung bình`** | **`Cần cải thiện`** |

> **Nhận xét đắt giá từ Kịch bản B:** Dù người dùng ngồi học tới `210 phút` (đạt 87.5% mục tiêu thời lượng), việc liên tục cầm điện thoại xen kẽ (`45 phút overlap`, `28 lần chuyển ngữ cảnh`, phiên trung bình chỉ `16 phút`) kéo `FocusScore` xuống đúng mức **`58.36 (Trung bình)`**. Một ứng dụng đếm giờ thông thường sẽ khen ngợi nhầm ngày này, trong khi LifeAnalytics chỉ ra chính xác gốc rễ thất thoát hiệu suất nằm ở $S_{\text{continuity}}$ và $S_{\text{purity}}$!

### 4.4. Lộ trình Tiến hóa từ Trọng số Chuyên gia sang Trọng số Cá nhân hóa Học từ Phản hồi (`PersonalizedFocusWeightFitter`)

Ở giai đoạn đầu, bộ trọng số tiên nghiệm $\mathbf{w}_0 = (0.35, 0.30, 0.20, 0.15)^\top$ cung cấp chuẩn tham chiếu chung vững chắc. Khi người dùng tùy chọn đánh giá mức độ hài lòng hiệu suất cuối ngày $y_t \in \{1,\dots,5\}$ (được quy đổi tuyến tính sang $[0, 100]$) trong ít nhất $N \ge 5$ ngày, lớp `PersonalizedFocusWeightFitter` giải bài toán **Hồi quy Ridge Co rút Bayes chiếu lên Đơn hình Bị chặn (Bayesian-Shrunk Bounded Simplex Regression)**:

$$\hat{\mathbf{w}} = \Pi_{\Delta_{\min}} \left( \arg\min_{\mathbf{w} \in \mathbb{R}^4} \|\mathbf{X}\mathbf{w} - \mathbf{y}\|_2^2 + \lambda \|\mathbf{w} - \mathbf{w}_0\|_2^2 \right)$$

trong đó:
1. Nghiệm giải tích chưa ràng buộc: $\mathbf{w}_{\text{ridge}} = (\mathbf{X}^\top \mathbf{X} + \lambda \mathbf{I}_4)^{-1} (\mathbf{X}^\top \mathbf{y} + \lambda \mathbf{w}_0)$. Khi số ngày $N$ còn nhỏ, thành phần $\lambda \mathbf{w}_0$ giữ trọng số bám sát chuẩn chuyên gia để tránh nhiễu; khi $N \to 60+$ ngày, dữ liệu cá nhân $\mathbf{X}^\top \mathbf{X}$ chiếm ưu thế (ví dụ: một nghiên cứu sinh viết luận văn cần phiên dài liên tục sẽ tự động dịch chuyển $w_2$ từ `0.30` lên `0.45`).
2. Phép chiếu Euclid đóng $\Pi_{\Delta_{\min}}$ chiếu $\mathbf{w}_{\text{ridge}}$ lên đơn hình $\Delta_{\min} = \{\mathbf{w} \in \mathbb{R}^4 : \sum_{i=1}^4 w_i = 1,\; w_i \ge 0.05\}$ với độ phức tạp $O(D \log D)$, đảm bảo tuyệt đối mọi trọng số luôn dương ($\ge 5\%$), tổng bằng $100\%$, và bảo toàn toàn bộ các định lý đơn điệu của `FocusScore`!

---

### 4.5. Playbook Chi Tiết Cho Thành Viên 2 — Ming (Machine Learning & NLP Engineer)

### 5.1. Sứ mệnh, Phạm vi Sở hữu & Tiêu chuẩn Kỹ thuật

- **Vai trò:** Kỹ sư Học máy, Xử lý Ngôn ngữ Tự nhiên & Khoa học Hành vi (Machine Learning & NLP Engineer).
- **Thư mục sở hữu độc quyền:** `/ml_engine/` (`classifier/`, `scoring/`, `analytics/`, `insights/`, `tests/`).
- **Quy ước nhánh Git:** `feat/ming-tier1-rules`, `feat/ming-tfidf-active-learning`, `feat/ming-minilm-embeddings`, `feat/ming-focus-score`, `feat/ming-clustering-anomaly`, `feat/ming-noncausal-insights`.
- **Nguyên tắc vàng:** (1) Mọi mô hình phải có baseline tất định chạy được ở Ngày 0 (Zero Cold-Start Crash); (2) Không bao giờ sinh dữ liệu người dùng giả lập; (3) Không bao giờ đưa ra tuyên bố nhân quả khi chỉ có bằng chứng tương quan quan sát.

### 5.2. Lộ trình Thực thi Chi tiết Tuần 1 – Tuần 12 (Sprint Deliverables)

| Giai đoạn | Hạng mục Bàn giao Cụ thể của Ming (`ml_engine/`) | Tiêu chí Nghiệm thu Định lượng (DoD) |
| :--- | :--- | :--- |
| **Tuần 1** | Thiết kế taxonomy 7 nhãn chuẩn; xây dựng `RuleBasedMatcher` (Tier 1) bao phủ > 50 tên miền/ứng dụng học thuật, lập trình, mạng xã hội phổ biến tại Việt Nam; định nghĩa cổng `is_multi_intent_context`. | Độ trễ Tier 1 `< 0.1 ms/event`; Precision trên tập kiểm thử luật đạt `>= 98%`. |
| **Tuần 2–3** | Hiện thực hóa `TfidfLinearClassifier` (Word + Char_wb TF-IDF + LogisticRegression) và `FeedbackStore`; hoàn thiện hàm toán học `FocusScoreCalculator` (35/30/20/15) kèm kiểm thử tính đơn điệu. | `pytest ml_engine/tests/test_ml_engine.py` đạt 100% xanh; `FocusScore` đảm bảo bất biến `[0, 100]`. |
| **Tuần 4 (MVP)** | Tích hợp `ActivityClassifier` vào luồng Silver của Hưng và tích hợp `compute_focus_score` vào Simulator trên Streamlit Dashboard của Hiếu; ra mắt MVP chạy thực tế trên MacBook cá nhân. | Phân loại trực tiếp dữ liệu ActivityWatch thật trên máy thành viên nhóm với Duration-Weighted Accuracy `>= 90%`. |
| **Tuần 5–6** | Tích hợp Tier 3 `SemanticEmbeddingClassifier` (`paraphrase-multilingual-MiniLM-L12-v2` + ONNX INT8 + `concept_subspace_fallback`); kết nối API `/api/v1/feedback` với Khánh để khép kín vòng lặp Active Learning. | Phân giải chính xác các ca đa mục đích `ChatGPT` / `YouTube` / `Chrome`; thời gian retrain Tier 2 `< 200 ms`. |
| **Tuần 7–8** | Xây dựng `StudyHeatmapAggregator` ($7 \times 24$ chia cắt chính xác ranh giới giờ), `BehavioralStatsAnalyzer` (Spearman $\rho$, Mann-Whitney U, OLS Slope, MTTD) và `DayArchetypeClusterer` (K-Means + Silhouette). | Tổng phút trên ma trận $7 \times 24$ khớp 100% đến từng giây với chuỗi sự kiện gốc; Silhouette Score kiểm thử `> 0.50`. |
| **Tuần 9–10** | Phát triển `BehavioralAnomalyDetector` (Isolation Forest + MAD Z-score), mô hình dự báo XGBoost / Prophet cho `predictions`, và `PersonalizedFocusWeightFitter`. | Hoàn thành kiểm định `TimeSeriesSplit` không rò rỉ dữ liệu tương lai; MAE dự báo khung giờ giảm `>= 15%` so với trung bình trượt. |
| **Tuần 11–12** | Hoàn thiện `InsightGenerator` + bộ lọc hậu kiểm chống suy diễn nhân quả `validate_and_enforce_non_causality`; đóng gói Model Registry, giám sát trôi dữ liệu (Confidence Drift) cùng Hiếu và viết báo cáo kỹ thuật. | 100% Insight xuất ra có kèm bằng chứng thống kê $(N, \rho, p)$ và tuyên bố `Correlation != Causation`; 0 lỗi `ruff` & `pytest`. |

### 5.3. Hợp đồng Giao tiếp Liên Thành viên (Cross-Functional Interface Contracts)

1. **Hợp đồng Pipeline & MLOps với Thành viên 1 — Hưng (`data_pipeline/`):**
   - **Đầu vào Ming nhận từ Silver Layer của Hưng:** Dict sự kiện chuẩn hóa `{"event_uid", "app", "title", "url", "start_ts", "end_ts", "duration_sec", "is_afk", "is_multitasking_overlap"}`.
   - **Đầu ra Ming trả lại qua `ActivityClassifier.classify_event(event)`:** Bổ sung 4 trường chuẩn `category`, `classification_confidence`, `classification_tier`, `classification_explanation` trước khi Hưng tổng hợp lên tầng Gold.
   - **Model Artifact Handoff:** Trọng số Tier 2 (`joblib` + SHA-256 checksum + metadata phiên bản schema) được lưu tại bucket MinIO `s3://lifeanalytics-models/classifier/v{semver}/` để Airflow DAG của Hưng nạp bất biến và có thể rollback tức thì trong 1 bước.

2. **Hợp đồng Database & API Schema với Thành viên 3 — Khánh (`backend/`):**
   - **Bảng `classification_feedback`:** Khánh cung cấp endpoint `POST /api/v1/feedback` ghi nhận `(user_id, app_name, window_title_scrubbed, url_domain, predicted_category, corrected_category)` — lưu ý văn bản đã đi qua bộ lọc `privacy.py` của Khánh trước khi Ming đưa vào huấn luyện lại!
   - **Bảng `predictions` & `insights`:** Ming xuất JSONB chuẩn hóa từ `InsightCard.to_dict()` và `FocusScoreResult.to_dict()` khớp trực tiếp với Pydantic v2 response schema của Khánh tại `GET /api/v1/analytics/daily`.

3. **Hợp đồng Ngữ cảnh Thiết bị với Thành viên 4 — Quốc Việt (`clients/`):**
   - Quốc Việt ánh xạ `packageName` trên Android (ví dụ `com.zhiliaoapp.musically` $\rightarrow$ `TikTok`, `org.coursera.android` $\rightarrow$ `Coursera`) sang tên ứng dụng sạch trước khi đồng bộ, giúp `RuleBasedMatcher` của Ming dùng chung một bộ luật thống nhất cho cả Desktop và Mobile.

4. **Hợp đồng Dashboard, Simulator & QA/Drift với Thành viên 5 — Hiếu (`dashboard/` & CI/CD):**
   - Hiếu gọi trực tiếp `compute_focus_score(...)` và `StudyHeatmapAggregator` để hiển thị tab **Focus Score Simulator** và biểu đồ nhiệt $7 \times 24$.
   - Ming và Hiếu phối hợp thiết lập cảnh báo **ML Confidence Drift**: nếu tỷ lệ sự kiện rơi xuống `fallback_other` trong tuần vượt ngưỡng `> 18%`, hệ thống tự động gắn cờ cần bổ sung luật Tier 1 hoặc kích hoạt nhắc nhở Active Learning.

### 5.4. Điểm nhấn Giá trị Hồ sơ Năng lực (Measurable CV / Resume Impact cho Ming)

Các thành quả kỹ thuật thực chất trong dự án này giúp Ming sở hữu những gạch đầu dòng ấn tượng, định lượng rõ ràng khi ứng tuyển vị trí **Machine Learning Engineer / Applied NLP Scientist / Data Scientist**:

- **Tiếng Việt (CV Việt Nam):**
  - *Thiết kế & triển khai kiến trúc phân loại hoạt động đa tầng **3-Tier Hybrid NLP Cascade** (Regex Rules $\rightarrow$ Word+Char TF-IDF + Logistic Regression $\rightarrow$ Multilingual MiniLM-L12-v2 Semantic Embeddings) kết hợp vòng lặp **Active Learning** từ phản hồi người dùng, xử lý hiệu quả bài toán nhập nhằng ngữ cảnh đa mục đích (ChatGPT/YouTube/Browser) với độ trễ trung bình `< 1.5 ms/sự kiện` trên CPU.*
  - *Xây dựng công thức toán học **Focus Score (0–100)** có chứng minh tính đơn điệu & bị chặn cùng bộ tối ưu hóa trọng số cá nhân hóa **Bayesian-Shrunk Bounded Simplex Regression**, kết hợp phân cụm K-Means, Isolation Forest (Robust MAD Z-score) và hệ sinh nhận định thống kê phi nhân quả (`Correlation != Causation`).*
- **English (International Tech Resume):**
  - *Architected a latency-aware **3-Tier Bilingual Activity Classification & Active Learning Engine** (`<0.1ms` rule engine, `~0.8ms` word/char-ngram TF-IDF + calibrated Logistic Regression, and `MiniLM-L12-v2` semantic prototype disambiguation), resolving multi-intent wrapper ambiguity across browser and AI-assistant workflows.*
  - *Formulated a bounded, strictly monotonic **4-pillar Behavioral Focus Score** with personalized weight adaptation via Bayesian-shrunk Euclidean simplex projection, alongside unsupervised day-archetype K-Means clustering, Isolation Forest anomaly attribution, and hallucination-guarded non-causal statistical insight generation.*

---

# PHẦN III: KIẾN TRÚC CƠ SỞ DỮ LIỆU 12 BẢNG, FASTAPI BACKEND & BẢO MẬT PRIVACY-FIRST (DOMAIN 3 — KHÁNH)

> **Phụ trách chuyên môn:** Thành viên 3 — **Khánh (Backend & Database Architect)**
> **Mã nguồn thực thi trong Repository:**
> - DDL PostgreSQL 16 (12 bảng cốt lõi): [`backend/sql/schema.sql`](./backend/sql/schema.sql)
> - Hợp đồng dữ liệu Pydantic v2: [`backend/app/schemas.py`](./backend/app/schemas.py)
> - Bộ lọc PII & Local-First Sanitizer: [`backend/app/privacy.py`](./backend/app/privacy.py)
> - Dịch vụ FastAPI Ingestion, Serving & GDPR/Play Store API: [`backend/app/main.py`](./backend/app/main.py)
> - Bộ kiểm thử tự động Pytest: [`backend/tests/test_backend.py`](./backend/tests/test_backend.py)

---

## Chương 9: Kiến Trúc Cơ Sở Dữ Liệu Toàn Diện (12 Bảng PostgreSQL 16, Idempotency & OLTP vs. OLAP ClickHouse)

Trong hệ thống **LifeAnalytics – Personal Data Intelligence Platform**, tầng cơ sở dữ liệu đóng vai trò là "nguồn sự thật duy nhất" (*Single Source of Truth*) kết nối dữ liệu hành vi đa thiết bị (MacBook, Windows/Linux, Android, Browser, VS Code) với tầng phân tích học máy và giao diện trực quan hóa. Khác với các ứng dụng CRUD truyền thống, dữ liệu hành vi cá nhân mang đặc trưng của **chuỗi thời gian khoảng (*Interval Time-Series*)** với tần suất ghi bất đối xứng (ghi theo lô offline-first từ thiết bị, đọc truy vấn tổng hợp độ trễ thấp < 50ms trên Dashboard).

### 3.1.1. Sơ đồ Thực thể Kết hợp (ERD) — 12 Bảng Cốt lõi

Toàn bộ lược đồ PostgreSQL 16 trong [`backend/sql/schema.sql`](./backend/sql/schema.sql) được chuẩn hóa xoay quanh 4 phân nhóm nghiệp vụ:
1. **Nhóm Định danh & Thiết bị (*Identity & Collectors*):** `users`, `devices`.
2. **Nhóm Danh mục & Tiếp nhận Sự kiện (*Taxonomy & Event Store*):** `activity_categories`, `raw_events`, `activity_events`, `focus_sessions`.
3. **Nhóm Học chủ động & Mục tiêu (*Active Learning & Goals — CDC Synced*):** `classification_feedback`, `user_goals`.
4. **Nhóm Gold Serving & Trí tuệ Hành vi (*Gold Metrics & Intelligence*):** `daily_metrics`, `weekly_metrics`, `predictions`, `insights`.

```mermaid
erDiagram
    users ||--o{ devices : "registers"
    users ||--o{ raw_events : "generates"
    users ||--o{ activity_events : "owns"
    users ||--o{ focus_sessions : "achieves"
    users ||--o{ classification_feedback : "submits"
    users ||--o{ daily_metrics : "summarizes_day"
    users ||--o{ weekly_metrics : "summarizes_week"
    users ||--o{ user_goals : "configures"
    users ||--o{ predictions : "receives_forecast"
    users ||--o{ insights : "receives_insight"

    devices ||--o{ raw_events : "emits"
    devices ||--o{ activity_events : "originates"
    devices ||--o{ focus_sessions : "hosts_primary"

    raw_events ||--o| activity_events : "normalizes_to"
    focus_sessions ||--o{ activity_events : "groups"

    activity_categories ||--o{ activity_events : "classifies"
    activity_categories ||--o{ focus_sessions : "categorizes"
    activity_categories ||--o{ classification_feedback : "corrects_to"
    activity_categories ||--o{ user_goals : "targets"

    activity_events ||--o{ classification_feedback : "overridden_by"

    users {
        uuid user_id PK
        varchar external_subject_id UK
        varchar timezone
        varchar locale
        boolean privacy_sync_enabled
        timestamptz tracking_paused_until
        jsonb excluded_apps
        varchar consent_version
        timestamptz consented_at
        timestamptz created_at
        timestamptz updated_at
        timestamptz deleted_at
    }

    devices {
        uuid device_id PK
        uuid user_id FK
        varchar device_fingerprint_hash
        varchar device_name
        varchar platform
        varchar collector_type
        varchar collector_version
        varchar os_version
        varchar device_token_hash UK
        boolean is_active
        timestamptz last_sync_cursor
        timestamptz last_seen_at
        timestamptz created_at
    }

    activity_categories {
        smallserial category_id PK
        varchar slug UK
        varchar display_name UK
        varchar display_name_vi
        numeric productivity_weight
        boolean is_productive
        boolean is_distraction
        char color_hex
        boolean is_system
        timestamptz created_at
    }

    raw_events {
        bigserial raw_event_id PK
        uuid user_id FK
        uuid device_id FK
        varchar idempotency_key UK
        varchar source
        timestamptz start_time
        timestamptz end_time
        float8 duration_sec
        varchar app_name
        text sanitized_title
        text sanitized_url
        varchar domain
        boolean is_afk
        boolean privacy_scrubbed
        jsonb payload_metadata
        varchar processed_status
        timestamptz ingested_at
    }

    focus_sessions {
        uuid session_id PK
        uuid user_id FK
        uuid primary_device_id FK
        smallint primary_category_id FK
        varchar idempotency_key UK
        timestamptz start_time
        timestamptz end_time
        float8 duration_sec
        int4 interruption_count
        float8 multitasking_overlap_sec
        boolean deep_focus_qualified
        numeric session_quality_score
        timestamptz created_at
    }

    activity_events {
        bigserial activity_event_id PK
        uuid user_id FK
        uuid device_id FK
        int8 raw_event_id FK
        uuid session_id FK
        varchar idempotency_key UK
        timestamptz start_time
        timestamptz end_time
        float8 duration_sec
        float8 effective_duration_sec
        varchar app_name
        text sanitized_title
        varchar domain
        smallint category_id FK
        smallint classification_tier
        numeric classification_confidence
        boolean is_passive_learning
        boolean is_multitasking_overlap
        uuid overlap_with_device_id FK
        timestamptz created_at
    }

    classification_feedback {
        bigserial feedback_id PK
        uuid user_id FK
        int8 activity_event_id FK
        varchar idempotency_key UK
        varchar app_name
        varchar domain
        varchar title_pattern
        smallint previous_category_id FK
        smallint corrected_category_id FK
        boolean apply_as_permanent_rule
        varchar used_in_model_version
        timestamptz created_at
    }

    daily_metrics {
        bigserial daily_metric_id PK
        uuid user_id FK
        date metric_date
        varchar timezone
        float8 total_active_sec
        float8 education_sec
        float8 coding_sec
        float8 productivity_sec
        float8 social_media_sec
        float8 entertainment_sec
        float8 personal_sec
        float8 other_sec
        float8 desktop_active_sec
        float8 mobile_active_sec
        float8 multitasking_overlap_sec
        int4 focus_session_count
        float8 avg_focus_session_sec
        float8 longest_focus_session_sec
        int4 context_switch_count
        smallint peak_study_hour
        numeric goal_completion_ratio
        numeric focus_score
        varchar focus_band
        varchar day_archetype
        boolean is_anomaly
        timestamptz computed_at
    }

    weekly_metrics {
        bigserial weekly_metric_id PK
        uuid user_id FK
        date week_start_date
        date week_end_date
        float8 total_active_sec
        float8 productive_sec
        float8 distraction_sec
        numeric avg_daily_focus_score
        numeric study_trend_slope
        numeric consistency_score
        smallint goals_met_days
        jsonb top_productive_apps
        jsonb top_distraction_apps
        jsonb heatmap_7x24
        timestamptz computed_at
    }

    user_goals {
        uuid goal_id PK
        uuid user_id FK
        smallint category_id FK
        varchar goal_type
        varchar title
        float8 target_value
        varchar unit
        date start_date
        date end_date
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    predictions {
        bigserial prediction_id PK
        uuid user_id FK
        date target_date
        varchar prediction_type
        float8 predicted_value
        float8 confidence_lower
        float8 confidence_upper
        varchar model_name
        varchar model_version
        jsonb feature_snapshot
        timestamptz created_at
    }

    insights {
        uuid insight_id PK
        uuid user_id FK
        timestamptz start_time
        timestamptz end_time
        varchar insight_category
        varchar severity
        varchar title
        text summary_text
        jsonb statistical_evidence
        boolean non_causal_disclaimer
        boolean is_read
        timestamptz created_at
    }
```

### 3.1.2. Từ điển Dữ liệu Chi tiết (Table-by-Table Schema Dictionary)

Bảng tổng hợp dưới đây đặc tả chi tiết khóa chính (PK), khóa ngoại (FK), ràng buộc toàn vẹn (`CHECK`, `UNIQUE`) và chiến lược đánh chỉ mục (`INDEX`) cho cả 12 bảng trong [`backend/sql/schema.sql`](./backend/sql/schema.sql):

| STT | Tên bảng | Tầng dữ liệu | Khóa chính (PK) | Ràng buộc toàn vẹn & Bất biến cốt lõi (`CHECK` / `UNIQUE`) | Chỉ mục hiệu năng cao (`INDEX`) | Vai trò kiến trúc |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | `users` | OLTP Core | `user_id UUID` (`gen_random_uuid()`) | `privacy_sync_enabled DEFAULT FALSE` (Opt-in đồng bộ đám mây); `excluded_apps JSONB`; lưu vết `consent_version`, `consented_at`. | PK B-Tree `user_id`; Unique `external_subject_id` | Gốc định danh ẩn danh; không bắt buộc lưu email/SĐT cá nhân (tuân thủ Local-First). |
| **2** | `devices` | OLTP Core | `device_id UUID` | `FK user_id ON DELETE CASCADE`; `UNIQUE (user_id, device_fingerprint_hash)`; `CHECK platform`, `CHECK collector_type`; chỉ lưu `device_token_hash` (SHA-256). | `(user_id, is_active)`; Unique `device_token_hash` | Quản lý từng trình thu thập (MacBook ActivityWatch, Android UsageStats, Browser, VS Code) và con trỏ `last_sync_cursor`. |
| **3** | `activity_categories` | Reference Lookup | `category_id SMALLSERIAL` | `UNIQUE (slug)`, `UNIQUE (display_name)`; `CHECK productivity_weight BETWEEN -1.00 AND 1.00`; `color_hex ~ '^#[0-9A-Fa-f]{6}$'`. | Unique `slug` | Bảng duy nhất được seed sẵn 7 danh mục chuẩn (`Education`, `Coding`, `Productivity`, `Personal`, `Entertainment`, `Social Media`, `Other`). |
| **4** | `raw_events` | Bronze / OLTP Landing | `raw_event_id BIGSERIAL` | `UNIQUE (idempotency_key)`; `CHECK (end_time >= start_time)`; `CHECK (duration_sec >= 0)`; `CHECK (privacy_scrubbed = TRUE)`. | `(user_id, start_time DESC)`; `(device_id, start_time DESC)`; Partial `(processed_status, ingested_at) WHERE processed_status = 'pending'` | Hứng sự kiện thô đã qua bộ lọc PII từ các thiết bị; chống trùng lặp tuyệt đối khi mạng chập chờn. |
| **5** | `focus_sessions` | Silver Session | `session_id UUID` | `UNIQUE (idempotency_key)`; `CHECK (end_time >= start_time)`; `CHECK (duration_sec >= 0)`; `CHECK (interruption_count >= 0)`. | `(user_id, start_time DESC)` | Lưu các phiên làm việc sâu (*Deep Focus*) sau bước gom cụm Sessionization của tầng Data Fusion. |
| **6** | `activity_events` | Silver Normalized | `activity_event_id BIGSERIAL` | `UNIQUE (idempotency_key)`; `CHECK (end_time >= start_time)`; `CHECK (0 <= effective_duration_sec <= duration_sec)`; `CHECK (classification_tier IN (0,1,2,3))`. | `(user_id, start_time DESC)`; `(user_id, category_id, start_time DESC)` | Sự kiện chuẩn hóa sau khi trừ AFK thông minh, hợp nhất đa thiết bị (*Sweep-line Fusion*) và gán nhãn ML 3 tầng. |
| **7** | `classification_feedback` | Active Learning (CDC) | `feedback_id BIGSERIAL` | `UNIQUE (idempotency_key)`; `FK previous_category_id`, `FK corrected_category_id`; `apply_as_permanent_rule BOOLEAN`. | `(user_id, created_at DESC)` | Ghi nhận phản hồi sửa nhãn của người dùng để ưu tiên luật cá nhân hóa (Tier 0) và huấn luyện lại mô hình NLP. |
| **8** | `daily_metrics` | Gold Serving | `daily_metric_id BIGSERIAL` | `UNIQUE (user_id, metric_date)`; `CHECK (0 <= total_active_sec <= 86400)`; `CHECK (0 <= focus_score <= 100)`; `CHECK focus_band`. | `(user_id, metric_date DESC)` | Tổng hợp sẵn mọi chỉ số ngày, thời lượng 7 danh mục, chồng lấp đa nhiệm và điểm **Focus Score** để Dashboard đọc < 10ms. |
| **9** | `weekly_metrics` | Gold Serving | `weekly_metric_id BIGSERIAL` | `UNIQUE (user_id, week_start_date)`; `CHECK (week_end_date >= week_start_date)`; `CHECK (0 <= goals_met_days <= 7)`; `heatmap_7x24 JSONB`. | `(user_id, week_start_date DESC)` | Tổng hợp theo tuần chuẩn ISO, hệ số góc xu hướng học tập (`study_trend_slope`) và ma trận nhiệt `7x24`. |
| **10** | `user_goals` | User Config (CDC) | `goal_id UUID` | `CHECK (target_value >= 0)`; `CHECK (end_date IS NULL OR end_date >= start_date)`; `CHECK goal_type`, `CHECK unit`. | `(user_id, is_active)` | Lưu mục tiêu học tập/giới hạn giải trí của người dùng; đồng bộ tức thời sang pipeline tính điểm qua Debezium CDC. |
| **11** | `predictions` | Gold ML Forecast | `prediction_id BIGSERIAL` | `UNIQUE (user_id, target_date, prediction_type, model_version)`; `CHECK (confidence_upper >= confidence_lower)`. | `(user_id, target_date DESC)` | Lưu kết quả dự báo chuỗi thời gian (Prophet/SARIMA), xác suất trượt mục tiêu (XGBoost) và khung giờ học tối ưu. |
| **12** | `insights` | Gold Intelligence | `insight_id UUID` | `CHECK (end_time >= start_time)`; **`CHECK (non_causal_disclaimer = TRUE)`**; `statistical_evidence JSONB`. | `(user_id, start_time DESC)` | Lưu các thẻ nhận định hành vi kèm bằng chứng thống kê (`p-value`, `Spearman r`) và khóa cứng cảnh báo phi nhân quả ở mức DB. |

> [!IMPORTANT]
> **Tại sao lựa chọn `UUID` kết hợp `BIGSERIAL` thay vì dùng một kiểu khóa duy nhất?**
> - Các thực thể biên phân tán hoặc hiển thị qua URL/API công khai (`users`, `devices`, `focus_sessions`, `user_goals`, `insights`) sử dụng **`UUID v4`** (`16 bytes`) để ngăn chặn lỗ hổng **IDOR (*Insecure Direct Object Reference / Enumeration Attack*)** và cho phép client sinh khóa ngoại tuyến không xung đột.
> - Các bảng sự kiện tần suất cao (`raw_events`, `activity_events`, `daily_metrics`) sử dụng **`BIGSERIAL` (`BIGINT`, `8 bytes`)** làm khóa chính vật lý giúp giảm **50% kích thước nút lá B-Tree**, hạn chế phân mảnh trang nhớ (*B-Tree page splits*) khi ghi tuần tự và tăng tỷ lệ trúng bộ đệm `shared_buffers` trong PostgreSQL.

### 3.1.3. Thiết kế Tính Lũy đẳng (*Idempotency*) cho Đồng bộ Đa thiết bị Offline-First

Trong môi trường thực tế, sinh viên và kỹ sư thường gập màn hình MacBook trên giảng đường hoặc dùng điện thoại Android trong vùng mất sóng Wi-Fi. Khi có mạng trở lại, hàng đợi cục bộ (`SQLite Offline Sync Queue` của Quốc Việt hoặc `ActivityWatch Sync Worker` của Hưng) sẽ đẩy các lô sự kiện lên `/api/v1/events/ingest`. Nếu kết nối đứt ở tầng TCP sau khi server đã commit nhưng trước khi client nhận HTTP `200 OK`, client buộc phải gửi lại lô đó (*At-Least-Once Delivery*).

Để nâng cấp từ *At-Least-Once* lên **Exactly-Once Persistence** mà không cần giao thức khóa phân tán nặng nề (2PC), LifeAnalytics thiết kế khóa lũy đẳng tất định (**Deterministic `idempotency_key`**):

$$\text{idempotency\_key} = \text{SHA256}\Big(\texttt{device\_id} \;\|\; \texttt{":"} \;\|\; \texttt{source} \;\|\; \texttt{":"} \;\|\; \lfloor t_{\text{start\_utc\_ms}} \rfloor \;\|\; \texttt{":"} \;\|\; \lfloor t_{\text{end\_utc\_ms}} \rfloor \;\|\; \texttt{":"} \;\|\; \texttt{app\_name}\Big)$$

Cơ chế xử lý ở tầng PostgreSQL và FastAPI hoạt động theo 3 lớp bảo vệ:
1. **Khử trùng trong cùng một Lô (*Intra-batch Deduplication*):** Trong [`backend/app/main.py`](./backend/app/main.py), vòng lặp xử lý lô kiểm tra tập khóa đã ghi nhận ngay trong giao dịch hiện hành; bản ghi lặp lại trong cùng mảng `events[]` được gắn cờ `status = "duplicate_ignored"` mà không làm hỏng toàn bộ lô.
2. **Khử trùng xuyên Lô ở mức Cơ sở dữ liệu (*Cross-batch Atomic Upsert*):** Câu lệnh SQL sử dụng mệnh đề nguyên tử của PostgreSQL:
   ```sql
   INSERT INTO raw_events (
       user_id, device_id, idempotency_key, source,
       start_time, end_time, duration_sec, app_name,
       sanitized_title, sanitized_url, domain, is_afk, privacy_scrubbed, payload_metadata
   )
   VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, TRUE, $13)
   ON CONFLICT (idempotency_key) DO NOTHING
   RETURNING raw_event_id;
   ```
   Nếu `RETURNING` rỗng, backend nhận diện ngay đây là bản ghi retry từ lần đồng bộ trước, tăng bộ đếm `duplicate_count` và vẫn trả về HTTP `200 OK` để client an tâm xóa sự kiện khỏi hàng đợi SQLite cục bộ.
3. **Bảo vệ Lệch đồng hồ (*Clock-Skew Guard*):** Mọi mốc thời gian đều chuyển đổi về `UTC` (`TIMESTAMPTZ`) ngay tại biên Pydantic v2 (`_ensure_utc_datetime` trong [`backend/app/schemas.py`](./backend/app/schemas.py)); các sự kiện vi phạm tiên đề nhân quả thời gian (`end_time < start_time`) bị chặn ngay với mã HTTP `422 Unprocessable Entity` ở mức validation và `CHECK (end_time >= start_time)` ở mức vật lý.

### 3.1.4. Chiến lược Phân vùng Bảng theo Tháng (*Declarative Monthly Partitioning*)

Một người dùng tích cực phát sinh trung bình $1.500 - 3.500$ sự kiện cửa sổ/tab mỗi ngày trên MacBook + Android, tương đương $\approx 90.000$ bản ghi/ngáng/người. Ở quy mô MVP cá nhân hoặc nhóm nhỏ ($1 - 50$ người dùng, $< 5$ triệu dòng/năm), bảng chuẩn với chỉ mục B-Tree `(user_id, start_time DESC)` đạt tốc độ truy vấn $< 3\text{ ms}$ và giữ nguyên được ràng buộc `idempotency_key UNIQUE` toàn cục.

Khi hệ thống mở rộng lên quy mô SaaS ($1.000+$ người dùng, $> 10 - 50$ triệu bản ghi/tháng), việc giữ toàn bộ lịch sử trong một heap duy nhất gây phình chỉ mục B-Tree và làm chậm tiến trình `AUTOVACUUM`. Khi đó, `raw_events` và `activity_events` được nâng cấp sang **PostgreSQL 16 Declarative Range Partitioning theo tháng trên cột `start_time`** kết hợp tiện ích mở rộng `pg_partman`:

- **Quy tắc khóa duy nhất trên bảng phân vùng PostgreSQL:** PostgreSQL bắt buộc mọi ràng buộc `UNIQUE` trên bảng phân vùng phải bao gồm cột phân vùng. Do `idempotency_key` đã hàm chứa thành phần $t_{\text{start\_utc\_ms}}$, tổ hợp `UNIQUE (idempotency_key, start_time)` bảo toàn tính duy nhất toán học 100% đồng thời cho phép PostgreSQL thực hiện **Partition Pruning** (chỉ quét đúng phân vùng tháng `activity_events_y2026m05` khi Dashboard truy vấn tháng 05/2026).
- **Quản trị vòng đời dữ liệu (*Hot / Warm / Cold Tiering*):**
  - **Hot (0–3 tháng gần nhất):** Nằm trên SSD NVMe trong PostgreSQL phân vùng tháng với chỉ mục `(user_id, start_time DESC)` phục vụ truy vấn chi tiết từng phiên.
  - **Warm/Cold (> 3–6 tháng):** Xuất sang định dạng cột nén ZSTD Parquet trên MinIO (`Bronze/Silver Lake`), sau đó thực thi `ALTER TABLE raw_events DETACH PARTITION ...` mà **không gây khóa bảng (*Zero Table Lock*)** hay tạo rác `dead tuples` như lệnh `DELETE` truyền thống.

### 3.1.5. Ma trận Quyết định OLTP vs OLAP: Khi nào nâng cấp Gold Layer từ PostgreSQL sang ClickHouse?

Một sai lầm phổ biến trong các đồ án kỹ thuật là đưa ClickHouse vào ngay từ ngày đầu tiên khi chỉ có vài chục nghìn dòng dữ liệu, gây tốn RAM vô ích trên máy cá nhân 8GB/16GB. Ngược lại, dùng PostgreSQL cho các phép quét phân tích hàng trăm triệu dòng sẽ làm nghẽn CPU. LifeAnalytics thiết lập ranh giới kiến trúc định lượng rõ ràng:

| Tiêu chí kỹ thuật | PostgreSQL 16 (MVP & Giai đoạn 1) | ClickHouse OLAP (Giai đoạn Mở rộng Quy mô lớn) |
| :--- | :--- | :--- |
| **Mô hình lưu trữ vật lý** | Lưu trữ theo dòng (*Row-oriented Heap Tuple*, trang 8KB) | Lưu trữ theo cột nén (*Columnar Storage*, nén LZ4/ZSTD tỷ lệ $8\times - 15\times$) |
| ** Khối lượng dữ liệu tối ưu** | $< 20\text{ triệu}$ bản ghi `activity_events` ($\le 500$ người dùng tích cực) | $> 50\text{ triệu} - 10\text{ tỷ}$ bản ghi; lịch sử đa năm hàng chục nghìn người dùng |
| **Đặc trưng truy vấn mạnh nhất** | Ghi giao dịch ACID, `ON CONFLICT` idempotent, cập nhật `user_goals`, truy vấn điểm theo `user_id` | Quét tổng hợp ma trận nhiệt `7x24` trên 90–365 ngày, phân vị `quantileTDigest(0.95)`, phân tích đoàn hệ (*Cohort*) |
| **Cơ chế chống trùng lặp** | Khóa cứng tức thời qua B-Tree `UNIQUE (idempotency_key)` | Khử trùng bất đồng bộ khi gộp phân đoạn qua `ReplacingMergeTree(ingested_at)` + `FINAL` hoặc `AggregatingMergeTree` |
| **Chi phí tài nguyên RAM tối thiểu** | $\approx 150\text{ MB} - 512\text{ MB}$ (chạy mượt trên MacBook M1 8GB) | $\approx 2\text{ GB} - 4\text{ GB}$ RAM riêng cho ClickHouse Server |
| **Ngưỡng kích hoạt chuyển đổi (*Migration Trigger*)** | Giữ nguyên khi độ trễ p95 của API `/analytics/*` $< 50\text{ ms}$ và dung lượng bảng $< 25\text{ GB}$ | Kích hoạt bổ sung ClickHouse làm nhánh đọc OLAP song song khi độ trễ p95 vượt $200\text{ ms}$ trên truy vấn 90 ngày hoặc tổng sự kiện cán mốc **50 triệu dòng** |

---

## Chương 10: Thiết Kế Tầng Tiếp Nhận & Truy Vấn FastAPI, Redis Sub-50ms & Kafka / Debezium CDC

Tầng Backend được hiện thực hóa bằng **FastAPI + Pydantic v2** trong [`backend/app/main.py`](./backend/app/main.py) và [`backend/app/schemas.py`](./backend/app/schemas.py), đóng vai trò cổng kiểm soát bảo mật, chuẩn hóa hợp đồng dữ liệu và điều phối luồng đọc/ghi tốc độ cao.

### 3.2.1. Đặc tả Hợp đồng REST API (*API Contract Specification*)

Mọi endpoint tuân thủ chuẩn phiên bản hóa `/api/v1/*`, xác thực kiểu nghiêm ngặt với `ConfigDict(extra="forbid")` (chặn hoàn toàn lỗi*Mass Assignment* từ các trường lạ) và hỗ trợ `AliasChoices` để tương thích liền mạch giữa quy ước đặt tên của Desktop Collector (`event_uid`, `start_ts`, `end_ts`, `app`, `title`) lẫn Mobile Flutter Collector (`idempotency_key`, `start_time`, `end_time`, `app_name`, `window_title`).

| Phương thức & Endpoint | Mã HTTP | Mô hình Request / Query | Mô hình Response | Đặc tả Nghiệp vụ & Bất biến Kỹ thuật |
| :--- | :---: | :--- | :--- | :--- |
| `GET /health` | `200` | Không | `HealthResponse` | Kiểm tra trạng thái sống (Liveness/Readiness probe cho Docker/K8s), loại storage backend và xác nhận 7 danh mục chuẩn đã nạp. |
| `GET /api/v1/categories` | `200` | Không | `list[CategoryDict]` | Trả về bảng danh mục chuẩn hệ thống kèm trọng số năng suất `[-1.0, +1.0]` và mã màu hiển thị trên Dashboard. |
| `POST /api/v1/devices/register` | `201` | `DeviceRegisterRequest` | `DeviceRegisterResponse` | Đăng ký hoặc làm mới metadata thiết bị thu thập một cách lũy đẳng theo cặp `(user_id, device_fingerprint_hash)`. |
| `POST /api/v1/events/ingest` | `200` | `BatchEventIngestRequest` (`1..1000` sự kiện/lô) | `BatchEventIngestResponse` | Quét `PrivacySanitizer` từng sự kiện $\rightarrow$ loại bỏ app nhạy cảm (`excluded_sensitive_app`) $\rightarrow$ khử trùng `idempotency_key` (`duplicate_ignored`) $\rightarrow$ lưu sự kiện sạch (`inserted`). |
| `POST /api/v1/feedback` | `201` | `ClassificationFeedbackRequest` | `ClassificationFeedbackResponse` | Ghi nhận phản hồi sửa nhãn phân loại của người dùng; nếu `apply_as_permanent_rule = true`, kích hoạt luật ưu tiên Tier 0 tức thì. |
| `GET /api/v1/feedback` | `200` | `?user_id=<uuid>` | `list[FeedbackRecord]` | Truy xuất lịch sử nhãn do người dùng hiệu chỉnh phục vụ kiểm tra và huấn luyện tăng cường (*Incremental Retraining*). |
| `POST /api/v1/goals` | `201` | `UserGoalCreateRequest` | `UserGoalResponse` | Khởi tạo mục tiêu cá nhân (VD: tối thiểu 4 giờ học/ngày hoặc tối đa 1 giờ mạng xã hội/ngày); kiểm tra `end_date >= start_date`. |
| `GET /api/v1/goals` | `200` | `?user_id=<uuid>&active_only=true` | `list[UserGoalResponse]` | Lấy danh sách mục tiêu đang hiệu lực để tính thành phần 35% và 15% trong công thức **Focus Score**. |
| `GET /api/v1/analytics/daily` | `200` | `?user_id=<uuid>&metric_date=YYYY-MM-DD&timezone_name=Asia/Ho_Chi_Minh` | `DailyMetricsResponse` | Hợp nhất khoảng thời gian bằng thuật toán *Sweep-line* $O(N \log N)$ theo múi giờ địa phương, tách chồng lấp Desktop–Mobile và tính chi tiết 4 trụ cột **Focus Score (0–100)**. |
| `GET /api/v1/privacy/export` | `200` | `?user_id=<uuid>` | `PrivacyExportResponse` | Xuất toàn bộ dữ liệu thuộc quyền sở hữu của người dùng ra định dạng JSON chuẩn hóa (tuân thủ GDPR Điều 20 — *Data Portability*). |
| `POST /api/v1/privacy/erase-user-data` | `200` | `PrivacyEraseRequest` (`confirmation_phrase="ERASE_ALL_MY_DATA"`) | `PrivacyEraseResponse` | Xóa trắng toàn bộ dữ liệu người dùng xuyên suốt các bảng và trả về biên nhận `erasure_receipt_id` (tuân thủ GDPR Điều 17 & Google Play Data Safety). |

**Ví dụ cấu trúc JSON chuẩn của Lô Tiếp nhận & Kết quả Khử trùng (`/api/v1/events/ingest`):**

```json
{
  "request_contract": {
    "user_id": "00000000-0000-4000-8000-000000000001",
    "device_id": "00000000-0000-4000-8000-000000000002",
    "platform": "macos",
    "excluded_apps": ["internal-vault"],
    "events": [
      {
        "idempotency_key": "sha256_deterministic_interval_key_001",
        "source": "aw-watcher-web",
        "start_time": "2026-05-10T02:00:00Z",
        "end_time": "2026-05-10T02:45:00Z",
        "app_name": "Google Chrome",
        "window_title": "Apache Kafka Documentation",
        "url": "https://kafka.apache.org/documentation/?access_token=<SENSITIVE_OAUTH_TOKEN>"
      }
    ]
  },
  "response_contract": {
    "user_id": "00000000-0000-4000-8000-000000000001",
    "device_id": "00000000-0000-4000-8000-000000000002",
    "received_count": 1,
    "inserted_count": 1,
    "duplicate_count": 0,
    "excluded_count": 0,
    "results": [
      {
        "idempotency_key": "sha256_deterministic_interval_key_001",
        "status": "inserted",
        "category_slug": "education",
        "sanitized_title": "Apache Kafka Documentation",
        "sanitized_url": "https://kafka.apache.org/documentation/?access_token=%5BREDACTED_TOKEN%5D",
        "domain": "kafka.apache.org",
        "redactions_applied": ["url_query_secret"]
      }
    ]
  }
}
```

### 3.2.2. Kiến trúc Xác thực Kép: JWT Người dùng & Per-Device Scoped Token

Hệ thống phân tách rạch ròi quyền hạn giữa **tác vụ đọc/quản trị của người dùng trên Dashboard** và **tác vụ đẩy sự kiện nền của từng thiết bị thu thập**:

1. **Chế độ Local-First (Mặc định trên máy cá nhân `127.0.0.1`):** Chỉ ràng buộc socket trên giao diện loopback nội bộ, cho phép chạy hoàn toàn ngoại tuyến với chi phí $0\text{ VNĐ}$ mà không cần đăng ký tài khoản đám mây.
2. **JWT Access + Refresh Token (Cho Dashboard Web & Quản trị quyền riêng tư khi bật Cloud Sync):**
   - **Access Token (TTL = 15 phút, ký số `EdDSA` / `RS256`):** Cấp quyền truy cập `/api/v1/analytics/*`, `/api/v1/goals`, `/api/v1/feedback`, `/api/v1/privacy/*`. Payload chỉ chứa `sub = user_id` và `scope = ["dashboard:read", "goals:write", "privacy:manage"]`.
   - **Refresh Token (TTL = 30 ngày, xoay vòng *Token Rotation*):** Lưu dưới dạng `HttpOnly; Secure; SameSite=Strict` cookie.
3. **Per-Device Ingestion Token (`la_dev_<random_256bit>` — Cho Collector chạy nền):**
   - Khi người dùng ghép nối thiết bị mới qua `/api/v1/devices/register`, hệ thống sinh một khóa ngẫu nhiên mật mã học 256-bit trả về **một lần duy nhất** cho thiết bị lưu vào **macOS Keychain** hoặc **Android Keystore (`EncryptedSharedPreferences`)**.
   - Trên cơ sở dữ liệu PostgreSQL (`devices.device_token_hash`), backend **chỉ lưu giá trị băm `SHA-256`**, tuyệt đối không lưu plaintext token.
   - **Nguyên lý Đặc quyền Tối thiểu (*Least Privilege*):** Device Token chỉ có duy nhất quyền `events:ingest` gắn cứng với đúng cặp `(user_id, device_id)` của nó — một Device Token bị lộ **không thể** dùng để đọc lịch sử hoạt động, xuất dữ liệu `/privacy/export` hay xóa tài khoản! Nếu thất lạc điện thoại, người dùng chỉ cần thu hồi `is_active = FALSE` trên dòng `device_id` đó mà không làm gián đoạn MacBook đang chạy.

### 3.2.3. Chiến lược Bộ đệm Redis 7 cho Truy vấn Dashboard Dưới 50ms (*Sub-50ms Reads*)

Khi người dùng mở Dashboard sáng sớm hoặc chuyển đổi qua lại giữa các tab Ngày / Tuần / Heatmap, việc tính toán lại hợp nhất khoảng thời gian từ hàng chục nghìn bản ghi sẽ gây lãng phí CPU. Redis 7 được triển khai theo mô hình **Cache-Aside kết hợp Event-Driven Write Invalidation**:

| Không gian khóa Redis (`Key Pattern`) | Cấu trúc dữ liệu | TTL Chính sách | Cơ chế Làm mới / Vô hiệu hóa (*Invalidation*) |
| :--- | :--- | :--- | :--- |
| `la:v1:daily:{user_id}:{YYYY-MM-DD}` | Chuỗi JSON nén (`DailyMetricsResponse`) | **90 giây** nếu `date == today`; **24 giờ** cho ngày quá khứ đã chốt sổ | Xóa khóa (`DEL`) ngay khi worker Gold Layer cập nhật `daily_metrics` hoặc khi người dùng gửi `/api/v1/feedback`, `/api/v1/goals`. |
| `la:v1:weekly:{user_id}:{ISO_YEAR}-W{WW}` | Chuỗi JSON (`WeeklyMetricsResponse`) | **5 phút** (tuần hiện tại) / **48 giờ** (tuần cũ) | Vô hiệu hóa khi bất kỳ ngày nào thuộc tuần đó nhận dữ liệu muộn (*Late-arriving sync*). |
| `la:v1:rules:{user_id}` | Redis `HASH` (`app_or_domain -> category_slug`) | **1 giờ** | Cập nhật tức thời (`HSET`) khi người dùng đánh dấu `apply_as_permanent_rule = true` tại `/api/v1/feedback`, giúp phân loại Tier 0 đạt độ trễ $< 0.5\text{ ms}$. |
| `la:v1:ratelimit:ingest:{device_id}` | Sliding Window Counter (`ZSET` / `INCR` + `EXPIRE`) | **60 giây** (Giới hạn 60 request / phút / thiết bị) | Tự động hết hạn theo cửa sổ trượt, bảo vệ FastAPI và PostgreSQL khỏi lỗi vòng lặp vô hạn từ client. |

### 3.2.4. Tích hợp Apache Kafka Producer & Đồng bộ Debezium CDC (*Dual-Write Elimination*)

Trong kiến trúc Lakehouse đầy đủ (`docker-compose --profile lakehouse`), tầng FastAPI phối hợp cùng **Apache Kafka (chế độ KRaft không cần ZooKeeper)** và **Debezium Change Data Capture (CDC)** theo hai luồng chuyên biệt nhằm triệt tiêu hoàn toàn bài toán **Ghi kép bất nhất (*Dual-Write Anti-Pattern*)**:

```mermaid
sequenceDiagram
    autonumber
    participant Client as "Client Collector (MacBook / Android)"
    participant API as "FastAPI Gateway (Port 8000)"
    participant Sanitizer as "PrivacySanitizer (PII Scrubber)"
    participant PG as "PostgreSQL 16 (OLTP + WAL pgoutput)"
    participant Redis as "Redis 7 Cache (Sub-50ms)"
    participant Debezium as "Debezium Connect (CDC Stream)"
    participant Kafka as "Apache Kafka (KRaft Topics)"
    participant Pipeline as "Silver/Gold & ML Workers (Hưng & Ming)"

    Client->>API: "POST /api/v1/events/ingest (Batch + idempotency_key)"
    API->>Sanitizer: "Scrub URL tokens, emails, paths & check excluded_apps"
    Sanitizer-->>API: "SanitizedEventResult (Zero raw PII)"
    API->>PG: "INSERT INTO raw_events ON CONFLICT (idempotency_key) DO NOTHING"
    PG-->>API: "Inserted raw_event_ids"
    API->>Kafka: "Async produce sanitized events -> topic activity.raw (key=user_id)"
    API-->>Client: "200 OK (inserted_count, duplicate_count, excluded_count)"

    Note over Client,Pipeline: "Luồng CDC cho Cấu hình Mục tiêu & Phản hồi Nhãn (Không Dual-Write)"
    Client->>API: "POST /api/v1/feedback or POST /api/v1/goals"
    API->>PG: "ACID Transaction COMMIT (classification_feedback / user_goals)"
    API->>Redis: "Invalidate la:v1:daily:{user_id}:* & HSET la:v1:rules:{user_id}"
    API-->>Client: "201 Created"
    PG-->>Debezium: "Stream WAL logical replication (pgoutput)"
    Debezium->>Kafka: "Publish CDC event -> cdc.public.classification_feedback / user_goals"
    Kafka-->>Pipeline: "Trigger ML incremental retraining & Focus Score recomputation"
```

**Lý giải kỹ thuật vì sao phân tách Direct Kafka Producer và Debezium CDC:**
1. **Luồng Sự kiện Hành vi (`activity.raw`):** Có thông lượng lớn nhất. FastAPI ghi lũy đẳng vào `raw_events` (kèm cờ `processed_status = 'pending'`) và đẩy bất đồng bộ sang topic `activity.raw` với **Partition Key = `user_id`** để đảm bảo mọi sự kiện của cùng một người dùng luôn nằm trên cùng một Kafka Partition theo đúng thứ tự thời gian. Nếu broker Kafka tạm ngưng, cột `processed_status = 'pending'` (có partial index siêu nhẹ) đóng vai trò **Transactional Outbox** giúp tiến trình phục hồi đẩy bù 100% sự kiện mà không mất mát.
2. **Luồng Thay đổi Trạng thái Nghiệp vụ (`user_goals` & `classification_feedback`):** Đây là các bảng có tần suất ghi thấp nhưng yêu cầu **tính nhất quán trạng thái tuyệt đối** giữa PostgreSQL, bộ phân loại ML của Ming và bộ tính Focus Score của Hưng. Nếu code ứng dụng tự vừa `COMMIT` vào PostgreSQL vừa gọi `kafka.send()` (Dual-Write), một sự cố mạng giữa hai lệnh sẽ khiến PostgreSQL có mục tiêu mới nhưng Pipeline tính điểm vẫn giữ mục tiêu cũ! Sử dụng **Debezium đọc trực tiếp nhật ký giao dịch WAL (`wal_level = logical`, plugin `pgoutput`)** của PostgreSQL đảm bảo 100% mọi thay đổi `INSERT / UPDATE / DELETE` trên `user_goals` và `classification_feedback` đều được phát thành sự kiện chuẩn hóa lên Kafka một cách nguyên tử.

---

## Chương 11: Kỹ Thuật Bảo Mật Quyền Riêng Tư Privacy-First, Tuân Thủ GDPR / Google Play & Playbook Thành Viên 3 (Khánh)

Khác với phần mềm giám sát nhân viên (*Bossware / Employee Surveillance*), **LifeAnalytics** được xây dựng bởi người học và dành cho chính người học. Nếu người dùng lo ngại dữ liệu cửa sổ làm việc, tài khoản ngân hàng hay token cá nhân bị rò rỉ, sản phẩm sẽ thất bại ngay từ bước cài đặt. Do đó, **Privacy-by-Design** và **Local-First** được đặt làm tiên đề kiến trúc không thể thỏa hiệp.

### 3.3.1. Kiến trúc Local-First & Cam kết "Zero-Keylogging / Zero-Screenshot"

1. **Nguyên tắc Local-First mặc định:** Toàn bộ dữ liệu thu thập gốc từ ActivityWatch (`localhost:5600`) và Android SQLite nằm hoàn toàn trên ổ cứng thiết bị của người dùng. Cờ `users.privacy_sync_enabled` mặc định là `FALSE` — không một gói tin nào rời khỏi thiết bị trừ khi người dùng chủ động bật tính năng đồng bộ đa thiết bị.
2. **Cam kết Kiến trúc "5 KHÔNG" (Có thể kiểm chứng trực tiếp qua mã nguồn mở):**
   - **KHÔNG Keylogging:** Không bao giờ đăng ký hook bàn phím (`CGEventTap` phím gõ trên macOS hay `AccessibilityService` đọc text nhập liệu trên Android).
   - **KHÔNG Chụp màn hình / Ghi âm / Camera:** Không bao giờ gọi API chụp pixel màn hình, đọc bộ nhớ tạm (`Clipboard`) hay truy cập micro/camera.
   - **KHÔNG Đọc Nội dung Trang web / Tin nhắn:** Trình thu thập chỉ đọc metadata cấp hệ điều hành gồm `(app_name, window_title, url_origin_path, start_time, end_time)`. Nội dung DOM trang web, nội dung file code hay nội dung khung chat hoàn toàn nằm ngoài phạm vi truy cập.
   - **KHÔNG Bán dữ liệu hoặc Chia sẻ cho Mạng Quảng cáo:** Không tích hợp bất kỳ SDK quảng cáo (AdMob, Meta Pixel) hay trình theo dõi bên thứ ba nào.
   - **KHÔNG Đưa thông tin định danh vào LLM:** Khi sinh nhận định ngôn ngữ tự nhiên (nếu người dùng bật tùy chọn LLM), chỉ có **các con số thống kê tổng hợp vô danh** (VD: `{"study_hours": 4.2, "peak_hour": 21, "spearman_r": -0.41}`) được đưa vào prompt, tuyệt đối không gửi tiêu đề cửa sổ hay lịch sử ứng dụng.

### 3.3.2. Quy tắc Khử thông tin Nhạy cảm Đa tầng (*Client & Server PII Scrubbing Rules*)

Mô-đun [`backend/app/privacy.py`](./backend/app/privacy.py) thực thi bộ lọc bảo mật tất định (và quy tắc tương đương được nhân bản ngay trên Dart/Python Collector phía thiết bị trước khi dữ liệu chạm đĩa hoặc mạng):

| Lớp Rủi ro Rò rỉ | Ví dụ Dữ liệu Thô Nguy hiểm | Quy tắc Xử lý trong `PrivacySanitizer` | Kết quả Lưu trữ An toàn |
| :--- | :--- | :--- | :--- |
| **1. Ứng dụng tài chính, mật khẩu & duyệt web ẩn danh** | `1Password 8`, `Bitwarden`, `Vietcombank`, `MoMo`, `Chrome - (Incognito)` | Khớp danh sách cấm mặc định (`DEFAULT_BLACKLISTED_APP_PATTERNS`), `PRIVATE_WINDOW_MARKERS` và `excluded_apps` cá nhân $\rightarrow$ **Hủy ghi nhận toàn bộ nội dung** | `is_excluded = True`, `sanitized_title = None`, `sanitized_url = None`, `domain = None` |
| **2. Token OAuth, API Key & Fragment trong URL** | `https://app.example/cb?module=2&access_token=xyz987&code=abc#id_token=tok` | Phân tách bằng `urlsplit`; giữ nguyên tham số lành tính (`module=2`), thay thế giá trị khóa nhạy cảm (`SENSITIVE_QUERY_KEYS`) và **cắt bỏ hoàn toàn `#fragment`** cùng `user:pass@` | `https://app.example/cb?module=2&access_token=%5BREDACTED_TOKEN%5D&code=%5BREDACTED_TOKEN%5D` |
| **3. JWT, Bearer Token & Khóa đám mây trong tiêu đề** | `Terminal - curl Bearer eyJhbGci... sk-proj-... AKIA...` | Khớp biểu thức chính quy `_JWT_RE`, `_API_KEY_PREFIX_RE` (`Bearer`, `sk-`, `ghp_`, `AIza`, `AKIA`) và `_INLINE_SECRET_KV_RE` | `Terminal - curl [REDACTED_SECRET] [REDACTED_SECRET] [REDACTED_SECRET]` |
| **4. Địa chỉ Email & Số điện thoại trong tiêu đề tab** | `Hộp thư - trao đổi đồ án (email / SĐT hiện trên tiêu đề tab)` | Khớp `_EMAIL_RE` và `_VN_PHONE_RE` / `_INTL_PHONE_RE` (được thiết kế có lookaround tránh làm hỏng chuỗi ngày `YYYY-MM-DD`) | Thay thế bằng `[REDACTED_EMAIL]` và `[REDACTED_PHONE]` |
| **5. Đường dẫn Thư mục Cá nhân & File Bí mật** | `zsh — /Users/<os_username>/repo/.env` hoặc `id_rsa` | Che tên tài khoản hệ điều hành (`_UNIX_USER_PATH_RE`, `_WIN_USER_PATH_RE`) và che tên file nhạy cảm (`.env`, `id_rsa`, `credentials.json`, `*secret*.yaml`) | `zsh — /Users/[REDACTED_USER]/repo/[REDACTED_SENSITIVE_FILE]` |

Ngoài bộ lọc tự động, hệ thống cung cấp 2 cơ chế kiểm soát chủ động cho người dùng:
- **Danh sách Loại trừ Ứng dụng Tùy chỉnh (`users.excluded_apps`):** Người dùng có thể thêm bất kỳ ứng dụng riêng tư nào (VD: ứng dụng khám bệnh, nhật ký cá nhân) để chặn ngay tại thiết bị.
- **Chế độ Tạm dừng Theo dõi (*Pause-Tracking Mode — `users.tracking_paused_until`*):** Nút bấm nhanh "Tạm dừng 30 phút / 2 giờ / Hết hôm nay" trên thanh trạng thái và ứng dụng Flutter giúp ngắt hoàn toàn trình thu thập mà không cần gỡ cài đặt.

### 3.3.3. Bảo mật Mật mã học, Cô lập Dữ liệu & Quy trình Xuất / Xóa Dữ liệu (GDPR Art. 17 & 20)

- **Bảo mật Đường truyền (*Encryption in Transit*):** Bắt buộc **TLS 1.3** với HSTS trên mọi kết nối từ Mobile/Desktop lên API Gateway; ghim chứng chỉ (*Certificate Pinning*) trên ứng dụng Flutter ở bản phát hành Production.
- **Bảo mật Lưu trữ (*Encryption at Rest*):**
  - Trên thiết bị Android: Cơ sở dữ liệu hàng đợi cục bộ được mã hóa bằng **SQLCipher (AES-256)** với khóa sinh từ phần cứng **Android Keystore TEE/StrongBox**.
  - Trên máy chủ: Phân vùng đĩa chứa PostgreSQL 16 và MinIO được mã hóa mức khối (**LUKS / dm-crypt AES-256-XTS**), sao lưu định kỳ mã hóa khóa bất đối xứng.
- **Cô lập Đa người thuê ở mức Dòng (*PostgreSQL Row-Level Security — RLS*):**
  ```sql
  ALTER TABLE raw_events ENABLE ROW LEVEL SECURITY;
  ALTER TABLE activity_events ENABLE ROW LEVEL SECURITY;
  ALTER TABLE daily_metrics ENABLE ROW LEVEL SECURITY;

  CREATE POLICY tenant_isolation_policy ON activity_events
      USING (user_id = current_setting('app.current_user_id', true)::uuid);
  ```
  Nhờ RLS, ngay cả khi có lỗi logic ở tầng viết câu truy vấn ứng dụng thiếu mệnh đề `WHERE user_id = ...`, nhân PostgreSQL vẫn tự động chặn truy cập chéo giữa hai người dùng khác nhau.
- **Quyền Di chuyển Dữ liệu (`GET /api/v1/privacy/export`) & Quyền Được Lãng quên (`POST /api/v1/privacy/erase-user-data`):**
  - Khi người dùng gửi yêu cầu xóa dữ liệu kèm chuỗi xác nhận tường minh `confirmation_phrase = "ERASE_ALL_MY_DATA"`, hệ thống thực thi giao dịch xóa lan truyền (`ON DELETE CASCADE` từ `users` xuống toàn bộ 10 bảng phụ thuộc), quét sạch khóa `la:v1:*:{user_id}:*` trên Redis, phát lệnh xóa phân vùng Parquet của `user_id` trên MinIO và trả về biên nhận kiểm toán `erasure_receipt_id`.

### 3.3.4. Tuân thủ Nghiêm ngặt Chính sách Google Play Console cho `UsageStatsManager`

Trên hệ điều hành Android, quyền `android.permission.PACKAGE_USAGE_STATS` (truy cập qua `UsageStatsManager`) là quyền cấp hệ thống đặc biệt (*Special App Access*), thường xuyên bị đội ngũ xét duyệt Google Play từ chối nếu ứng dụng không chứng minh được tính minh bạch và mục đích cốt lõi. LifeAnalytics thiết kế quy trình tuân thủ đầy đủ 4 yêu cầu bắt buộc của Google Play User Data Policy:

```mermaid
flowchart TD
    A["Người dùng mở ứng dụng LifeAnalytics lần đầu"] --> B["Màn hình Prominent In-App Disclosure (Tiết lộ nổi bật độc lập)"]
    B --> C{"Người dùng đọc rõ & Bấm Đồng ý tường minh (Explicit Opt-In)?"}
    C -- "Từ chối (Decline)" --> D["Chế độ Giới hạn (Chỉ dùng Focus Simulator & Mục tiêu thủ công - KHÔNG gọi OS Settings)"]
    C -- "Đồng ý (Accept)" --> E["Lưu consent_version & consented_at cục bộ"]
    E --> F["Mở Settings.ACTION_USAGE_ACCESS_SETTINGS để người dùng gạt công tắc hệ thống"]
    F --> G["Bộ lọc Local Blacklist trên máy (Loại bỏ Ngân hàng, Ví điện tử, Trình quản lý mật khẩu)"]
    G --> H{"Người dùng có bật Cloud Sync (Opt-In thứ 2)?"}
    H -- "Không (Mặc định)" --> I["Lưu trữ 100% ngoại tuyến trong SQLite mã hóa trên điện thoại"]
    H -- "Có" --> J["Đồng bộ qua TLS 1.3 lên /api/v1/events/ingest kèm quyền Xóa dữ liệu 1 chạm"]
```

**Bảng Kê khai Chuẩn xác trên Google Play Console — Mục *Data Safety Section*:**

| Hạng mục Kê khai Google Play Data Safety | Khai báo của LifeAnalytics | Giải trình Kỹ thuật & Bằng chứng trong Code |
| :--- | :--- | :--- |
| **Loại dữ liệu thu thập (*Data Types*)** | `App activity` $\rightarrow$ `App interactions` & `Installed apps` (chỉ những app phát sinh sự kiện foreground không nằm trong danh sách loại trừ) | Chỉ đọc sự kiện `ACTIVITY_RESUMED` / `ACTIVITY_PAUSED` từ `UsageStatsManager.queryEvents()` để tính thời lượng học tập vs xao nhãng. |
| **Thu thập bắt buộc hay tùy chọn?** | **Tùy chọn (*Optional / User-initiated*)** — Đồng bộ đám mây hoàn toàn là **Opt-in** | Mặc định dữ liệu chỉ nằm trên máy (`privacy_sync_enabled = FALSE`); người dùng có thể tắt/xóa bất cứ lúc nào. |
| **Có chia sẻ dữ liệu với bên thứ ba (*Data Sharing*)?** | **KHÔNG (`No`)** | Không chia sẻ cho bên thứ ba, không dùng cho quảng cáo hay phân tích kiếm tiền. |
| **Mã hóa dữ liệu khi truyền tải (*Encrypted in transit*)?** | **CÓ (`Yes` — TLS 1.3)** | Mọi lưu lượng tới `/api/v1/*` bắt buộc đi qua HTTPS/TLS 1.3. |
| **Cơ chế yêu cầu xóa dữ liệu (*Data Deletion Mechanism*)?** | **CÓ (`Yes` — Trong ứng dụng & qua Web URL không cần đăng nhập lại phức tạp)** | Nút "Xóa toàn bộ dữ liệu của tôi" ngay trong cài đặt ứng dụng gọi thẳng `POST /api/v1/privacy/erase-user-data` và xóa sạch SQLite trên máy. |
| **Tiết lộ nổi bật trong ứng dụng (*Prominent Disclosure*)** | Hộp thoại toàn màn hình độc lập trước khi mở `ACTION_USAGE_ACCESS_SETTINGS` | Nêu rõ bằng tiếng Việt & tiếng Anh: *(1) Dữ liệu nào được đọc, (2) Dùng để tính thời gian học & Focus Score, (3) Danh sách app ngân hàng/mật khẩu bị loại trừ tự động, (4) Cam kết không chia sẻ bên thứ ba.* |

---

### 3.3.5. Playbook Chi Tiết Cho Thành Viên 3 — Khánh (Backend & Database Architect)

### 3.4.1. Sứ mệnh, Phạm vi Sở hữu & Quy ước Nhánh Git

- **Vai trò cốt lõi:** Kiến trúc sư Cơ sở dữ liệu, Kỹ sư API Hiệu năng cao & Chuyên gia Bảo mật Quyền riêng tư (*Data Steward & Privacy Gatekeeper*). Khánh chịu trách nhiệm đảm bảo mọi byte dữ liệu đi từ thiết bị của Quốc Việt và Hưng vào hệ thống đều sạch PII, không bao giờ nhân bản sai lệch khi rớt mạng, và phục vụ dữ liệu cho mô hình ML của Ming cùng Dashboard của Hiếu với độ trễ dưới 50ms.
- **Thư mục sở hữu chính:** `backend/` (`backend/sql/schema.sql`, `backend/app/schemas.py`, `backend/app/privacy.py`, `backend/app/main.py`, `backend/tests/test_backend.py`).
- **Quy ước nhánh Git:**
  - `feat/khanh-db-schema` — Thiết kế DDL 12 bảng PostgreSQL 16, chỉ mục composite & phân vùng.
  - `feat/khanh-privacy-sanitizer` — Bộ lọc PII, danh sách đen ứng dụng nhạy cảm & kiểm thử bảo mật.
  - `feat/khanh-fastapi-ingest` — Cổng tiếp nhận lô lũy đẳng `/api/v1/events/ingest`, xác thực Device Token & Rate Limiting.
  - `feat/khanh-gold-serving-cdc` — Bộ đệm Redis 7, Debezium CDC connector và bộ endpoint GDPR / Google Play Data Safety.

### 3.4.2. Lộ trình Thực thi 12 Tuần (*Sprint-by-Sprint Deliverables*)

| Giai đoạn | Hạng mục Công việc Cụ thể của Khánh | Đầu ra Kiểm chứng được (*Deliverables & DoD*) |
| :--- | :--- | :--- |
| **Tuần 1** | Chốt từ điển dữ liệu 12 bảng, thiết kế ERD chuẩn hóa và chuẩn hóa quy tắc sinh `idempotency_key` cùng cả nhóm. | File [`backend/sql/schema.sql`](./backend/sql/schema.sql) chạy sạch 100% khi khởi tạo container PostgreSQL 16; seed đúng 7 danh mục gốc. |
| **Tuần 2–3** | Xây dựng `PrivacySanitizer` ([`backend/app/privacy.py`](./backend/app/privacy.py)), hợp đồng Pydantic v2 ([`backend/app/schemas.py`](./backend/app/schemas.py)) và API tiếp nhận lô `/api/v1/events/ingest`. | Bộ test `pytest` đạt 100% pass cho kiểm tra khử OAuth token/email/SĐT/app ngân hàng và chống trùng lặp `idempotency_key` nội lô + xuyên lô. |
| **Tuần 4** | Cung cấp API tổng hợp `/api/v1/analytics/daily`, `/api/v1/goals`, `/api/v1/categories` và tích hợp chạy thật đầu–cuối cùng Dashboard Streamlit MVP của Hiếu. | Dashboard đọc thành công thời gian thực theo múi giờ `Asia/Ho_Chi_Minh`, xử lý chính xác phần giao thoa Desktop + Mobile (60p + 20p chồng lấp = 60p thực). |
| **Tuần 5–6** | Tích hợp tầng lưu trữ PostgreSQL 16 connection pool (`psycopg` / `SQLAlchemy async`), xác thực JWT + Per-Device Token băm `SHA-256` và endpoint `/api/v1/feedback`. | Thiết bị Android của Quốc Việt và worker của Hưng đồng bộ mượt qua Device Token; luật sửa nhãn vĩnh viễn của người dùng phản hồi tức thì. |
| **Tuần 7–8** | Triển khai lớp bộ đệm **Redis 7** cho các endpoint `/analytics/*`, thiết lập Sliding-Window Rate Limiter và cấu hình **Debezium CDC** cho `user_goals`, `classification_feedback`. | Benchmark tải bằng `locust`/`k6`: độ trễ đọc Dashboard p95 $< 25\text{ ms}$ (cache hit) và $< 50\text{ ms}$ (cache miss); thông lượng ingest đạt $> 2.000$ sự kiện/giây. |
| **Tuần 9–10** | Thiết lập PostgreSQL Row-Level Security (RLS), hoàn thiện bộ API `/api/v1/privacy/export` và `/api/v1/privacy/erase-user-data`, soạn tài liệu kỹ thuật phục vụ Google Play Data Safety. | Kiểm thử xóa tài khoản đảm bảo 0 bản ghi tồn dư trên PostgreSQL/Redis; tài liệu Privacy Policy & kịch bản Prominent Disclosure sẵn sàng duyệt Play Store. |
| **Tuần 11–12** | Tối ưu chỉ mục (`EXPLAIN (ANALYZE, BUFFERS)`), viết kịch bản nâng cấp phân vùng tháng `pg_partman`, rà soát lỗ hổng bảo mật OWASP API Top 10 và đóng gói hồ sơ kỹ thuật. | 0 cảnh báo bảo mật mức High/Critical; báo cáo benchmark `EXPLAIN ANALYZE` chứng minh Index Scan 100% không dính Sequential Scan trên bảng lớn. |

### 3.4.3. Hợp đồng Giao tiếp Liên Thành viên (*Cross-Team Interface Contracts*)

1. **Với Thành viên 1 — Hưng (Team Lead & Data Engineering):**
   - Hưng cung cấp luồng sự kiện sạch từ ActivityWatch và DAG Airflow; Khánh đảm bảo bảng `raw_events`, `activity_events`, `focus_sessions`, `daily_metrics`, `weekly_metrics` có ràng buộc khóa và chỉ mục tối ưu cho tác vụ `UPSERT` hàng loạt từ pipeline Silver $\rightarrow$ Gold.
   - Thống nhất chuẩn hóa múi giờ lưu trữ là `UTC` (`TIMESTAMPTZ`) và chỉ chiếu sang `Asia/Ho_Chi_Minh` khi tính ranh giới ngày `metric_date`.
2. **Với Thành viên 2 — Ming (Machine Learning & NLP Engineer):**
   - Khánh cung cấp API `POST/GET /api/v1/feedback` và luồng CDC `cdc.public.classification_feedback` để Ming thu thập tập dữ liệu gán nhãn thực tế của người dùng, đồng thời chuẩn hóa schema bảng `predictions` và `insights` (bắt buộc cờ `non_causal_disclaimer = TRUE`).
3. **Với Thành viên 4 — Quốc Việt (Mobile & Client Collector Engineer):**
   - Khánh cung cấp hợp đồng JSON `/api/v1/devices/register` và `/api/v1/events/ingest` hỗ trợ lô tối đa 1.000 sự kiện kèm cơ chế khử trùng `idempotency_key` để `OfflineSyncQueue` trên Flutter của Quốc Việt thoải mái retry khi chuyển mạng 4G/Wi-Fi.
   - Phối hợp đồng bộ danh sách đen `DEFAULT_BLACKLISTED_APP_PATTERNS` giữa phía Kotlin/Dart trên máy và `privacy.py` trên server, cũng như hoàn thiện hồ sơ **Google Play Data Safety**.
4. **Với Thành viên 5 — Hiếu (Frontend Dashboard, DevOps & QA):**
   - Khánh đảm bảo [`backend/sql/schema.sql`](./backend/sql/schema.sql) tương thích tuyệt đối với cơ chế tự động khởi tạo `/docker-entrypoint-initdb.d/` của container `postgres:16` trong `docker-compose.yml`, cung cấp endpoint `/health` cho Docker healthcheck và duy trì `pytest` + `ruff` xanh 100% trên GitHub Actions CI.

### 3.4.4. Chỉ số Đo lường Giá trị Hồ sơ Năng lực (*Measurable CV Metrics cho Khánh*)

Sau 12 tuần hoàn thành dự án, Khánh sở hữu các thành tựu kỹ thuật định lượng rõ ràng, sẵn sàng ứng tuyển các vị trí **Backend Engineer, Database Engineer hoặc Security/Privacy Engineer**:
- **Thiết kế Lược đồ Chuỗi thời gian & Phân tích Đa chiều:** Kiến trúc hóa 12 bảng PostgreSQL 16 kết hợp mô hình OLTP + Gold Serving Layer, sử dụng chiến lược khóa hỗn hợp `UUID`/`BIGSERIAL`, chỉ mục tổ hợp `(user_id, start_time DESC)` và partial index giúp giảm **> 85% chi phí I/O quét trang** trên truy vấn lịch sử hành vi.
- **Kỹ thuật Hệ thống Phân tán Lũy đẳng (*Idempotent Ingestion*):** Xây dựng cổng tiếp nhận FastAPI + Pydantic v2 đạt thông lượng **> 2.000 events/sec**, đảm bảo tính chất *Exactly-Once Persistence* cho đồng bộ ngoại tuyến đa thiết bị thông qua khóa tất định `SHA-256 idempotency_key` và loại bỏ lỗi Dual-Write bằng **Debezium PostgreSQL WAL CDC**.
- **Tối ưu Độ trễ Đọc Dưới 50ms:** Thiết kế tầng bộ đệm Redis 7 Cache-Aside kết hợp cơ chế xóa khóa theo sự kiện (*Event-driven Invalidation*), đưa độ trễ phản hồi p95 của Dashboard xuống **< 25 ms**.
- **Bảo mật Quyền riêng tư *Privacy-by-Design* & Tuân thủ Pháp lý Quốc tế:** Phát triển bộ lọc `PrivacySanitizer` tự động bóc tách 100% token OAuth, JWT, email, SĐT, đường dẫn hệ thống và chặn ứng dụng tài chính/mật khẩu trước khi lưu trữ; hiện thực hóa đầy đủ quy trình Xuất & Xóa dữ liệu theo **GDPR Điều 17/20** và tiêu chuẩn xét duyệt **Google Play Console Data Safety**.

---

# PHẦN IV: THU THẬP DỮ LIỆU DI ĐỘNG ANDROID, KHẢO SÁT KHẢ THI iOS SCREEN TIME & HỆ SINH THÁI CLIENT COLLECTORS (DOMAIN 4 — QUỐC VIỆT)

> **Chủ sở hữu kỹ thuật (Domain Owner):** **4. Quốc Việt — Mobile & Client Collector Engineer**
> **Thư mục mã nguồn sở hữu:** [`clients/flutter_app/`](./clients/flutter_app/) & [`clients/desktop_collectors/`](./clients/desktop_collectors/)
> **Nhánh phát triển Git:** `feat/quocviet-*`

---

## Chương 12: Thu Thập Dữ Liệu Android (`UsageStatsManager`), Khả Thi iOS `Screen Time API`, Đa Nguồn Collectors & Playbook Thành Viên 4 (Quốc Việt)

### 12.1. Kỹ Thuật Thu Thập Dữ Liệu Di Động Trên Android (Flutter + Kotlin `UsageStatsManager`)

Trên thiết bị di động, điện thoại thông minh đóng vai trò kép trong hành vi hàng ngày của sinh viên và kỹ sư: vừa là công cụ tra cứu nhanh (từ điển, flashcard Anki, tài liệu PDF), vừa là nguồn gây xao nhãng lớn nhất (TikTok, Facebook Reels, YouTube Shorts) cắt ngang các phiên **Deep Work** trên máy tính. Do đó, bài toán cốt lõi của tầng Mobile Collector không dừng ở việc đếm tổng số giờ mở máy trong ngày, mà phải **tái tạo chính xác từng khoảng thời gian tiền cảnh (foreground interval) $[t_{\text{start}}, t_{\text{end}}]$ đến từng mili-giây** để phục vụ thuật toán **Cross-Device Sweep-Line Interval Merging** của Hưng (`data_pipeline/fusion/interval_merger.py`) và mô hình chấm điểm **Focus Score** của Ming (`ml_engine/scoring/focus_score.py`).

### 1.1. Tại sao `UsageStatsManager.queryEvents()` vượt trội tuyệt đối so với `queryUsageStats()`?

Nhiều ứng dụng quản lý thời gian sơ cấp sử dụng hàm `UsageStatsManager.queryUsageStats(UsageStatsManager.INTERVAL_DAILY, startTime, endTime)`. Tuy nhiên, qua khảo sát mã nguồn AOSP (`UsageStatsService.java`), phương thức `queryUsageStats()` mắc **4 nhược điểm kiến trúc nghiêm trọng** khiến dữ liệu bị sai lệch khi phân tích khoa học:

| Tiêu chí kỹ thuật | `queryUsageStats(INTERVAL_DAILY, ...)` (Không dùng) | `queryEvents(startTimeMs, endTimeMs)` (Chuẩn LifeAnalytics) |
| :--- | :--- | :--- |
| **Độ phân giải thời gian (Granularity)** | Trả về tổng thời gian cộng dồn (`totalTimeInForeground`) của cả bucket; **mất hoàn toàn** thời điểm bắt đầu và kết thúc của từng phiên mở app riêng lẻ. | Trả về luồng sự kiện nguyên thuỷ (`UsageEvents.Event`) theo đúng trình tự thời gian với độ chính xác **1 mili-giây (`event.timeStamp`)**. |
| **Hiện tượng trôi biên Bucket (OS Bucket Boundary Drift)** | Hệ điều hành Android cắt bucket ngày theo mốc nội bộ của hệ thống (thường lệch theo UTC hoặc thời điểm nâng cấp ROM/đổi múi giờ). Truy vấn `00:00 -> 23:59` giờ Việt Nam (`UTC+7`) dễ bị dính cả dữ liệu từ tối hôm trước! | Truy vấn lọc trực tiếp trên mốc epoch `startTimeMs` và `endTimeMs`, hoàn toàn độc lập với ranh giới gom nhóm nội bộ của OS. |
| **Phát hiện Multitasking & Context Switching** | Không thể biết người dùng mở TikTok lúc `20:15–20:35` trùng với phiên gõ code VS Code `20:00–21:00` trên MacBook. | Tái tạo chính xác từng đoạn `[start_time, end_time]` để `interval_merger.py` gắn cờ `is_multitasking_overlap = True` mà không cộng trùng thời gian thực. |
| **Xử lý treo phiên khi tắt màn hình / sập nguồn** | Trên một số ROM tuỳ biến (MIUI, ColorOS, OneUI), tổng thời gian bị phình to nếu Activity chưa kịp gọi `onStop` trước khi khoá máy. | Máy trạng thái (Finite State Machine) chủ động cắt phiên ngay khi gặp sự kiện hệ thống `SCREEN_NON_INTERACTIVE`, `KEYGUARD_SHOWN`, hoặc `DEVICE_SHUTDOWN`. |

---

### 1.2. Máy Trạng Thái Hữu Hạn (FSM) Tái Tạo Foreground Intervals & Xử Lý Edge Cases

Trong file [`UsageStatsPlugin.kt`](./clients/flutter_app/android/app/src/main/kotlin/com/lifeanalytics/app/UsageStatsPlugin.kt), cầu nối `MethodChannel("com.lifeanalytics.app/usage_stats")` thực thi quá trình quét luồng `UsageEvents` trên luồng nền riêng (`Executors.newSingleThreadExecutor()`) để không bao giờ gây giật khung hình (UI jank 60fps/120fps) cho giao diện Flutter.

Thuật toán máy trạng thái duy trì bộ biến `(activePackage, activeClass, activeStartMs, screenInteractive)` và giải quyết triệt để **5 tình huống biên thực tế (OS Edge Cases)** trên Android API 24–35:

1. **Chuyển đổi đa Activity bên trong cùng một ứng dụng (Intra-App Activity Handoff):**
   - Trong vòng đời Android, khi người dùng chuyển từ `HomeActivity` sang `PlayerActivity` cùng thuộc gói `com.google.android.youtube`, sự kiện `ACTIVITY_RESUMED` (hằng số `1`, tương đương `MOVE_TO_FOREGROUND` trước Android 10/API 29) của `PlayerActivity` có thể xuất hiện sát nút hoặc *trước* sự kiện `ACTIVITY_PAUSED` (hằng số `2`, tương đương `MOVE_TO_BACKGROUND`) của `HomeActivity` vài chục mili-giây.
   - Nếu đóng phiên một cách ngây thơ hễ thấy bất kỳ `ACTIVITY_PAUSED` nào, phiên xem bài giảng sẽ bị cắt vụn hoặc bị huỷ oan!
   - **Giải pháp trong `UsageStatsPlugin.kt`:** Khi `activePackage == pkg` nhận `ACTIVITY_RESUMED` mới, FSM giữ nguyên `activeStartMs` và cập nhật `activeClass = event.className`. Khi `ACTIVITY_PAUSED` đến sau đó, FSM chỉ đóng phiên nếu `event.className == activeClass`. Đồng thời, bước hậu xử lý (**Post-Pass Coalescing**) gộp hai khoảng liên tiếp của cùng một `packageName` nếu khoảng hở chuyển cảnh $\Delta t \le 750\text{ ms}$ và loại bỏ các splash/trampoline activity thoáng qua có thời lượng $< 1\,000\text{ ms}$.

2. **Tắt màn hình (`SCREEN_NON_INTERACTIVE` = 16) & Khoá màn hình (`KEYGUARD_SHOWN` = 17):**
   - Khi người dùng đang mở ứng dụng đọc tài liệu rồi bấm nút nguồn tắt màn hình đi ngủ, một số ROM giữ nguyên Activity ở đỉnh stack mà không phát `ACTIVITY_PAUSED` ngay lập tức.
   - FSM lắng nghe trực tiếp mã sự kiện hệ thống `16` (`SCREEN_NON_INTERACTIVE`) và `17` (`KEYGUARD_SHOWN`) để lập tức đóng phiên `[activeStartMs, event.timeStamp]` và hạ cờ `screenInteractive = false`, ngăn chặn triệt để lỗi cộng dồn 7–8 tiếng qua đêm.

3. **Sập nguồn / Hết pin đột ngột (`DEVICE_SHUTDOWN` = 26):**
   - Khi máy cạn pin hoặc tắt nguồn cưỡng bức, Android ghi nhận sự kiện hệ thống `DEVICE_SHUTDOWN` vào nhật ký `usagestats` trước khi tắt hẳn. FSM bắt sự kiện này để chốt `endMs = event.timeStamp` cho mọi phiên đang mở.

4. **Phiên vắt ngang biên đầu cửa sổ truy vấn (`Clamped Start Boundary`):**
   - Nếu cửa sổ truy vấn bắt đầu lúc `startTimeMs` (ví dụ `00:00:00`) nhưng người dùng đã mở ứng dụng từ `23:50:00` đêm hôm trước và đến `00:12:00` mới thoát (`ACTIVITY_PAUSED` xuất hiện đầu tiên mà không có `ACTIVITY_RESUMED` đứng trước trong cửa sổ), FSM kẹp biên dưới tại `startTimeMs` và gắn cờ `clampedStart = true` để bảo toàn tính chính xác của ngày hiện tại.

5. **Phiên đang diễn ra tại thời điểm xem trực tiếp (`Ongoing Session Separation`):**
   - Trên màn hình **Today's Real App Usage** (`includeOngoing = true`), phiên đang mở được hiển thị tức thời tới `min(endTimeMs, System.currentTimeMillis())` kèm nhãn `isOngoing = true`.
   - Ngược lại, khi thu thập vào hàng đợi SQLite (`collectIncrementalToLocalQueue` với `includeOngoing = false`), hệ thống **chỉ ghi nhận các phiên đã kết thúc hoàn chỉnh (`!isOngoing`)**. Nhờ đó, một phiên dài 40 phút không bao giờ bị cắt thành nhiều mảnh rời rạc đẩy lên server giữa chừng!

---

### 1.3. Luồng Cấp Quyền `PACKAGE_USAGE_STATS`, Lọc Riêng Tư Trên Thiết Bị & Đồng Bộ WorkManager

Khác với quyền Camera hay Location vốn bật hộp thoại Runtime Permission trực tiếp, `android.permission.PACKAGE_USAGE_STATS` là quyền đặc biệt thuộc nhóm **AppOps (`AppOpsManager.OPSTR_GET_USAGE_STATS`)**. Để tuân thủ nghiêm ngặt chính sách **Google Play User Data & Prominent Disclosure**, ứng dụng [`main.dart`](./clients/flutter_app/lib/main.dart) triển khai quy trình 4 bước:

1. **Prominent In-App Disclosure (Màn hình công bố minh bạch trước khi xin quyền):** Nêu rõ ứng dụng chỉ đọc tên gói ứng dụng tiền cảnh (`packageName`), nhãn hiển thị (`appLabel`) và mốc thời gian bắt đầu/kết thúc; tuyệt đối **không** ghi phím bấm, **không** chụp màn hình, **không** đọc tin nhắn hay URL trình duyệt nội bộ.
2. **Kiểm tra trạng thái quyền không gây crash (`hasUsagePermission`):** Gọi `AppOpsManager.unsafeCheckOpNoThrow` (API $\ge 29$) và đối chiếu `AppOpsManager.MODE_ALLOWED`.
3. **Deep-link thông minh tới cài đặt hệ thống (`openUsageAccessSettings`):** Khởi chạy `Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS)` kèm `Uri.parse("package:${context.packageName}")` trên Android 10+, có khối `try/catch` tự động lùi về màn hình danh sách chung trên các bản ROM Xiaomi MIUI / OPPO ColorOS không hỗ trợ URI theo từng gói. Khi người dùng gạt nút cấp quyền và quay lại app, `WidgetsBindingObserver.didChangeAppLifecycleState(AppLifecycleState.resumed)` tự động kiểm tra lại và nạp dữ liệu thật ngay lập tức.
4. **Lọc danh sách đen ngay trên RAM (`UsageStatsService.shouldExcludePackage`):** Trước khi bất kỳ bản ghi nào chạm tới SQLite cục bộ, toàn bộ ứng dụng ngân hàng Việt Nam (`com.VCB`, `vn.com.techcombank.bb.app`, `com.mbmobile`, `com.vnpay.bidv`, `com.vietinbank.ipay`, `com.tpb.mb.gprsandroid`...), ví điện tử (`com.vn.momo`, `vn.zalopay.app`), trình quản lý mật khẩu (`Bitwarden`, `1Password`, `KeePass`) và ứng dụng xác thực 2 lớp (`Google Authenticator`, `Microsoft Authenticator`) đều bị loại bỏ hoàn toàn trong bộ nhớ RAM.

```mermaid
sequenceDiagram
    autonumber
    participant User as "Người dùng (Android)"
    participant UI as "Flutter UI (main.dart)"
    participant Svc as "UsageStatsService (Dart)"
    participant KT as "UsageStatsPlugin.kt (Kotlin)"
    participant OS as "Android OS (UsageStatsManager)"
    participant DB as "SQLite Queue (offline_sync_queue.dart)"
    participant API as "FastAPI (/api/v1/events/ingest)"

    User->>UI: "Chấp nhận Prominent Privacy Disclosure"
    UI->>Svc: "hasUsagePermission()"
    Svc->>KT: "MethodChannel: hasUsagePermission"
    KT->>OS: "AppOpsManager.unsafeCheckOpNoThrow"
    OS-->>KT: "MODE_IGNORED (Chưa cấp quyền)"
    KT-->>UI: "false -> Hiển thị thẻ hướng dẫn cấp quyền"
    User->>UI: "Bấm Open Usage Access Settings"
    UI->>KT: "openUsageAccessSettings (ACTION_USAGE_ACCESS_SETTINGS)"
    User->>OS: "Gạt công tắc cho phép LifeAnalytics"
    OS-->>UI: "AppLifecycleState.resumed"
    UI->>DB: "collectIncrementalToLocalQueue()"
    DB->>Svc: "queryUsageIntervals(lastCursor - 120s, now)"
    Svc->>KT: "queryUsageEvents(startTimeMs, endTimeMs)"
    KT->>OS: "usageStatsManager.queryEvents()"
    OS-->>KT: "Luồng sự kiện RESUMED / PAUSED / SCREEN_OFF"
    KT-->>Svc: "Danh sách Foreground Intervals đã khử nhiễu"
    Svc->>Svc: "Loại bỏ App Ngân hàng/Mật khẩu + Sinh idempotency_key"
    Svc-->>DB: "INSERT OR IGNORE vào bảng usage_event_queue"
    alt "Người dùng BẬT Opt-In Cloud Sync & Pin ổn định"
        DB->>API: "POST BatchEventIngestRequest (tối đa 200 events)"
        API-->>DB: "200 OK (inserted_count, duplicate_count)"
        DB->>DB: "Đánh dấu sync_status = synced"
    else "Mất mạng hoặc Server 5xx / 429"
        DB->>DB: "Tăng retry_count + Exponential Backoff có Jitter"
    end
```

### 1.4. Kiến Trúc Hàng Đợi SQLite Offline-First, Khóa Bất Biến `idempotency_key` & Tối Ưu Pin `WorkManager`

Sinh viên thường xuyên di chuyển qua các khu vực Wi-Fi trường đại học chập chờn hoặc tắt 4G để tiết kiệm dung lượng. Vì vậy, [`offline_sync_queue.dart`](./clients/flutter_app/lib/services/offline_sync_queue.dart) được thiết kế theo nguyên lý **Offline-First tuyệt đối**:

- **Con trỏ tăng trưởng có vùng đệm chồng lấp an toàn (2-Minute Overlap Guard):** Mỗi chu kỳ thu thập truy vấn từ `last_collected_end_ms - 120_000 ms` đến `now`. Việc lùi lại 2 phút đảm bảo không bỏ sót các phiên vừa kết thúc sát mép lần quét trước.
- ** Sinh khóa bất biến tất định 128-bit (`idempotency_key`):**
  Mỗi khoảng thời gian sau khi chốt được băm tất định từ bộ tứ bất biến:
  $$\text{idempotency\_key} = \text{Digest}_{128}\big(\text{device\_id} \;\|\; \text{package\_name} \;\|\; t_{\text{start,ms}} \;\|\; t_{\text{end,ms}}\big)$$
  Do vùng đệm lùi 2 phút sẽ quét lại một vài phiên cũ, lệnh `INSERT ... ConflictAlgorithm.ignore` trên khoá chính `idempotency_key` trong SQLite và ràng buộc `UNIQUE (idempotency_key)` trên bảng `raw_events` của Khánh (`backend/sql/schema.sql`) đảm bảo **chính xác 100% không bao giờ nhân đôi bản ghi (Exactly-Once Semantics ở tầng lưu trữ)** dù mạng rớt và gửi lại nhiều lần.
- **Thuật toán Exponential Backoff with Full Jitter:**
  Khi gặp lỗi mạng hoặc HTTP `429`/`5xx`, thời gian chờ thử lại của lô sự kiện thứ $k$ được tính theo công thức tránh hiệu ứng bão đồng bộ (Thundering Herd):
  $$\Delta t_{\text{backoff}}(r) = \text{round}\!\Big(30\,000 \times 2^{\min(r,\, 6)} \times \mathcal{U}(0.5,\, 1.0)\Big) \text{ (ms)}$$
  Trong đó $r \in \mathbb{N}$ là `retry_count` (tăng từ ~15–30 giây ở lần đầu lên tối đa ~32 phút ở bậc $2^6$). Riêng lỗi `400`/`422` (sai hợp đồng dữ liệu) được cô lập ngay sang trạng thái `failed_permanent` kèm nguyên nhân `last_error` để tránh hiện tượng "viên thuốc độc" (Poison Pill) làm tắc nghẽn các lô hợp lệ phía sau.
- **Tiết kiệm pin tối đa với Android `WorkManager`:**
  Thay vì dùng `ForegroundService` treo thông báo vĩnh viễn gây hao pin và tạo cảm giác bị theo dõi, LifeAnalytics đăng ký `Workmanager().registerPeriodicTask` với chu kỳ **30 phút** cùng ràng buộc `requiresBatteryNotLow: true` và `networkType: NetworkType.not_required`. Lý do đặt `not_required` là vì Android lưu vùng đệm `UsageEvents` có giới hạn dung lượng — tác vụ nền cần định kỳ rút dữ liệu vào SQLite cục bộ ngay cả khi người dùng bật chế độ máy bay (Airplane Mode), và chỉ kích hoạt radio mạng gửi lô JSON khi cả hai điều kiện `cloudSyncOptIn == true` và có kết nối Internet cùng thoả mãn (giảm thiểu năng lượng đuôi sóng di động — *Cellular Radio Tail Energy*).

---

### 12.2. Khảo Sát Khả Thi Trên iOS & Lộ Trình R&D (iOS Feasibility & Screen Time API Deep Dive)

Một câu hỏi kiến trúc bắt buộc đối với mọi nền tảng Personal Analytics là: *"Tại sao phiên bản MVP V1.0 triển khai thu thập tự động trên macOS + Windows + Linux + Android trước, còn ứng dụng gốc iOS được xếp vào lộ trình R&D Giai đoạn 2+?"* Câu trả lời nằm ở kiến trúc bảo mật đóng hộp (Sandboxing) cực kỳ khắt khe của hệ điều hành iOS.

### 2.1. Giới Hạn Của iOS App Sandbox & Sự Khác Biệt Với Android

Trên iOS, một ứng dụng thông thường bị cô lập hoàn toàn trong container riêng:
- **Không tồn tại API tương đương `UsageStatsManager` hay `PackageManager`:** Ứng dụng bên thứ ba bị cấm tuyệt đối việc liệt kê danh sách app đang cài trên máy hoặc hỏi hệ điều hành xem ứng dụng nào vừa hiển thị trên màn hình.
- **Cấm chạy tiến trình thăm dò nền liên tục:** Mọi kỹ thuật lách luật cũ từng xuất hiện trước iOS 12 (như chạy nhạc câm nền, lạm dụng VPN cục bộ đếm gói tin DNS, hay đọc bảng tiến trình `sysctl` kernel) đều đã bị Apple khoá ở cấp hệ điều hành và **từ chối thẳng thừng theo Điều khoản 2.5.1 & 5.1.1 của App Store Review Guidelines**.

### 2.2. Giải Phẫu Kiến Trúc Apple `Screen Time API` (iOS 15+ / iOS 16+)

Từ WWDC21 và WWDC22, Apple giới thiệu bộ ba framework thuộc hệ sinh thái **Screen Time API**:
1. **`FamilyControls`:** Quản lý xác thực quyền truy cập dữ liệu thời gian sử dụng thông qua `AuthorizationCenter.shared.requestAuthorization(for: .individual)` (dành cho cá nhân tự quản lý chính mình trên iOS 16+, không bắt buộc ghép đôi tài khoản phụ huynh Family Sharing như iOS 15).
2. **`ManagedSettings`:** Áp đặt màn hình chắn (Shield) lên các ứng dụng gây xao nhãng.
3. **`DeviceActivity` (`DeviceActivityMonitor` & `DeviceActivityReportExtension`):** Đọc thống kê và kích hoạt ngưỡng cảnh báo thời gian sử dụng.

Tuy nhiên, Apple áp đặt một **Hàng rào cách ly dữ liệu một chiều (Data Diode / Privacy Sandbox)** bên trong `DeviceActivityReportExtension` mà kỹ sư Mobile bắt buộc phải nắm vững:

```mermaid
flowchart TD
    subgraph MainApp["Ứng dụng chính LifeAnalytics iOS (Host App)"]
        Auth["FamilyControls Authorization (.individual)"]
        Picker["FamilyActivityPicker (Opaque ApplicationToken)"]
        ReportView["DeviceActivityReport SwiftUI Host"]
    end

    subgraph SandboxExt["DeviceActivityReportExtension (Isolated Sandbox Process)"]
        RawData["DeviceActivityResults (Tên app thật & Duration)"]
        RenderUI["SwiftUI Chart / View cục bộ"]
        BlockNet["CHẶN MẠNG & CHẶN GHI APP GROUP"]
    end

    Auth --> Picker
    Picker -->|"Chỉ trả về chuỗi byte mã hoá ẩn danh"| ReportView
    ReportView -->|"Yêu cầu hệ điều hành vẽ báo cáo"| RawData
    RawData --> RenderUI
    RawData -.->|"Bị iOS Kernel chặn xuất raw JSON ra Server"| BlockNet
```

Cụ thể, **3 rào cản kỹ thuật cốt lõi trên iOS** bao gồm:

1. **Token hoá ẩn danh (`ApplicationToken` Opaque Token):** Khi ứng dụng chính mở `FamilyActivityPicker` để người dùng chọn nhóm app học tập hoặc mạng xã hội, iOS chỉ trả về các `ApplicationToken` được mã hoá theo từng thiết bị — ứng dụng chính **không thể giải mã** token này thành chuỗi `"TikTok"` hay `"YouTube"`.
2. **Cách ly mạng tuyệt đối trong `DeviceActivityReportExtension`:** Tiến trình mở rộng duy nhất được phép nhìn thấy tên ứng dụng thật và số phút sử dụng (`DeviceActivityResults`) chạy trong một hộp cát SwiftUI bị **cắt hoàn toàn quyền truy cập Internet (`URLSession` bị khoá)**, **cấm ghi ra `UserDefaults(suiteName:)` chia sẻ hoặc App Group container**, và bị giới hạn bộ nhớ RAM cực thấp (~50–60 MB). Mục đích thiết kế của Apple là chỉ cho phép vẽ biểu đồ ngay trên màn hình điện thoại chứ không cho phép trích xuất nhật ký thô lên máy chủ đám mây!
3. **Quy trình xét duyệt `com.apple.developer.family-controls` Distribution Entitlement:**
   - Để phát hành lên TestFlight bên ngoài hoặc App Store chính thức, nhóm phát triển phải có tài khoản **Apple Developer Program ($99/năm ~ 2.500.000 VNĐ/năm)** và nộp đơn xin cấp quyền đặc biệt (*Family Controls Distribution Entitlement Request*) tới hội đồng xét duyệt của Apple (thời gian chờ trung bình từ **2 đến 6 tuần**, yêu cầu giải trình rõ mục đích Digital Wellbeing cá nhân).

### 2.3. Chiến Lược Khả Thi & Quyết Định Sản Phẩm: macOS + Android Trước, iOS Giai Đoạn 2+

Từ phân tích kỹ thuật trên, nhóm thiết lập chiến lược triển khai thực tế và tối ưu chi phí nhất:

- **Giai đoạn 1 (MVP Tuần 1–12 — Chi phí $0):** Tập trung hoàn thiện 100% luồng thu thập tự động độ chính xác cao trên **macOS / Windows / Linux** (nơi diễn ra >80% hoạt động học tập, lập trình, đọc tài liệu) kết hợp **Android (`UsageStatsManager`)**. Người dùng dùng iPhone vẫn xem được toàn bộ Dashboard phân tích trên trình duyệt Safari di động (Responsive Web / PWA) và đóng góp dữ liệu lịch học qua **Google Calendar API** + **Apple Health / Shortcuts xuất định kỳ**.
- **Giai đoạn 2+ (V2.0 / V3.0 — R&D Native iOS Companion):**
  1. Xây dựng mô-đun SwiftUI `DeviceActivityReportExtension` hiển thị báo cáo Screen Time trực tiếp ngay trên iPhone (Local On-Device Visual Insights).
  2. Sử dụng **`DeviceActivityMonitorExtension`** với các mốc ngưỡng sự kiện (`DeviceActivityEvent` theo bậc 5–15 phút trên các nhóm danh mục `ActivityCategoryToken` như *Social Networking*, *Education*, *Entertainment*) để ghi nhận tổng thời lượng theo **Danh mục (Category-level Totals)** một cách hợp lệ, tuân thủ 100% chính sách quyền riêng tư của Apple mà không vi phạm sandbox của `DeviceActivityReportExtension`!

---

### 12.3. Hệ Sinh Thái Đa Nguồn Client Collectors (Multi-Source Client Collectors Ecosystem)

Bên cạnh Desktop Window Watcher và Android UsageStats, chất lượng trí tuệ dữ liệu của LifeAnalytics đến từ khả năng kết hợp ngữ cảnh sâu từ trình duyệt, môi trường lập trình IDE, lịch kế hoạch và dữ liệu sinh học.

```mermaid
flowchart LR
    subgraph Sources["Hệ Sinh Thái Client Collectors"]
        AW["Desktop Window + AFK (localhost:5600)"]
        WEB["Browser Extension (aw-watcher-web)"]
        VSC["VS Code Telemetry (aw-watcher-vscode)"]
        AND["Android App (UsageStatsManager)"]
        GCAL["Google Calendar API (calendar.readonly)"]
        HLTH["Health Connect / HealthKit (V3.0 Sleep & Steps)"]
    end

    subgraph Sanitizer["Tầng Bảo Vệ Quyền Riêng Tư Cục Bộ"]
        PII["Cắt Query Token URL + Ẩn Đường Dẫn Home + Lọc App Ngân Hàng"]
    end

    subgraph Pipeline["Hạ Tầng Dữ Liệu LifeAnalytics"]
        ING["FastAPI (/api/v1/events/ingest)"]
        FUS["Cross-Device Interval Merger & Adherence Join"]
    end

    AW --> PII
    WEB --> PII
    VSC --> PII
    AND --> PII
    GCAL --> PII
    HLTH --> PII
    PII --> ING --> FUS
```

### 3.1. Browser Extension Watcher (`aw-watcher-web`)
- **Bài toán giải quyết:** Cùng mở ứng dụng `Google Chrome`, nhưng việc đọc bài báo khoa học trên `arxiv.org` mang ý nghĩa trái ngược hoàn toàn với việc lướt `facebook.com`. Thêm vào đó, cờ `audible: true` từ tab trình duyệt là tín hiệu vàng giúp bộ lọc `afk_cleaner.py` của Hưng phân biệt chính xác trạng thái **Học thụ động (Passive Learning — đang nghe giảng Coursera/YouTube bài giảng dài 30 phút không chạm chuột)** với trạng thái **Rời bàn thật sự (True AFK)**.
- **Chuẩn hoá & Bảo mật:** Tiện ích chỉ đọc tab đang active trên cửa sổ thường (tự động tắt hoàn toàn ở cửa sổ Ẩn danh / Incognito). Trước khi lưu hoặc đồng bộ, bộ lọc `privacy.py` cắt sạch mọi tham số truy vấn nhạy cảm (`?token=`, `?code=`, `?key=`, `?password=`) và ẩn email xuất hiện trên tiêu đề tab Gmail/Outlook.

### 3.2. VS Code Coding Telemetry (`aw-watcher-vscode`)
- **Dữ liệu thu thập:** Ghi nhận nhịp tim lập trình (`heartbeat`) theo từng sự kiện chuyển file hoặc gõ phím trong VS Code với 3 trường cốt lõi: `language` (ví dụ `python`, `kotlin`, `dart`, `sql`), `project` (tên thư mục gốc dự án), và `file` (tên tệp đã chuẩn hoá bỏ đường dẫn `/Users/<username>/`).
- **Giá trị phân tích chuyên sâu:** Cho phép thống kê phân bổ thời gian theo ngôn ngữ lập trình, phát hiện chu kỳ **Flow State lập trình** (các phiên code liên tục $\ge 45$ phút không chuyển sang trình duyệt mạng xã hội) và loại trừ tự động các tệp cấu hình nhạy cảm (`.env`, `*.pem`, `secrets.yaml`).

### 3.3. Google Calendar OAuth2 Read-Only Sync (`Planned vs. Actual Study Adherence`)
- **Cơ chế kỹ thuật:** Sử dụng luồng xác thực OAuth 2.0 với quyền tối thiểu chỉ đọc `https://www.googleapis.com/auth/calendar.readonly` và cơ chế đồng bộ vi sai qua `nextSyncToken`.
- **Chỉ số Tuân thủ Kế hoạch (Schedule Adherence Ratio):**
  Giả sử người dùng đặt lịch học $P_i = [s_i, e_i]$ trên Google Calendar (ví dụ `19:30–21:30: Ôn tập Hệ phân tán`). Khi kết hợp thời gian thực tế của các sự kiện thuộc nhãn `Education` hoặc `Coding` $A = \bigcup_{j} [a_{j,\text{start}}, a_{j,\text{end}}]$ sau khi đã trừ AFK, hệ thống tính toán tỷ lệ tuân thủ lịch trình:
  $$\text{Adherence}(P_i) = \frac{\left|\, P_i \cap A \,\right|}{e_i - s_i} \times 100\%$$
  Đồng thời đo được **Độ trễ bắt đầu (Start Procrastination Lag)** $\Delta t_{\text{lag}} = \min\{t \in A \cap P_i\} - s_i$ (ví dụ: thường xuyên bắt đầu học trễ 18 phút so với lịch tự đặt).

### 3.4. Lộ Trình Tích Hợp Sức Khoẻ V3.0: Android `Health Connect` & Apple `HealthKit`
Ở phiên bản **V3.0 (Health & Lifestyle Intelligence)**, hệ thống mở rộng thêm hai nguồn dữ liệu sinh học không xâm lấn:
- **Trên Android (`androidx.health.connect:connect-client`):** Đọc bản ghi `SleepSessionRecord` (tổng thời gian ngủ, giờ đi ngủ, các giai đoạn ngủ từ đồng hồ thông minh Galaxy Watch / Xiaomi Band / Garmin đồng bộ qua Health Connect) và `StepsRecord` (số bước chân vận động trong ngày) thông qua quyền đọc tường minh `READ_SLEEP` và `READ_STEPS`.
- **Trên Apple Ecosystem (`HealthKit`):** Đọc `HKCategoryTypeIdentifier.sleepAnalysis` và `HKQuantityTypeIdentifier.stepCount`.
- **Ứng dụng Khoa học Dữ liệu:** Cung cấp biến giải thích quan trọng cho mô hình tương quan phi nhân quả của Ming (`insight_generator.py`), giúp kiểm định giả thuyết thống kê trên dữ liệu của chính người dùng: *"Trong những ngày thời lượng ngủ đêm trước đạt $\ge 7$ giờ, điểm Focus Score trung vị ngày hôm sau của bạn cao hơn 16.4 điểm (kiểm định Mann-Whitney U, $p < 0.05$)."*

---

### 12.4. Hợp Đồng Giao Tiếp Dữ Liệu (Payload Contracts) & Playbook Chi Tiết Cho Thành Viên 4 — Quốc Việt

### 4.1. Hợp Đồng JSON Đồng Bộ Giữa Mobile/Client Collectors (`Quốc Việt`) $\leftrightarrow$ Backend (`Khánh`) & Data Pipeline (`Hưng`)

Mọi lô sự kiện gửi từ [`offline_sync_queue.dart`](./clients/flutter_app/lib/services/offline_sync_queue.dart) tới `POST /api/v1/events/ingest` tuân thủ tuyệt đối mô hình `BatchEventIngestRequest` (`ConfigDict(extra="forbid")` trong [`backend/app/schemas.py`](./backend/app/schemas.py)):

```json
{
  "user_id": "8f14e45f-ceea-467a-9a38-7b25f1f89c12",
  "device_id": "3c91a7b0-4d12-4e89-9b45-1208cfa63d01",
  "platform": "android",
  "excluded_apps": [
    "org.telegram.messenger"
  ],
  "events": [
    {
      "idempotency_key": "la_mob_4a89f012cc3491e0_7b2109dfe45120aa",
      "source": "android_usagestats",
      "start_time": "2026-12-03T13:15:04.210Z",
      "end_time": "2026-12-03T13:34:52.890Z",
      "duration_sec": 1188,
      "app_name": "AnkiDroid",
      "window_title": "AnkiDroid",
      "url": null,
      "is_afk": false,
      "payload_metadata": {
        "package_name": "com.ichi2.anki",
        "os_category": "UNDEFINED",
        "timezone": "Asia/Ho_Chi_Minh",
        "clamped_start": false,
        "collector": "life_analytics_flutter_v1"
      }
    }
  ]
}
```

**Cam kết bất biến dữ liệu ở phía Client trước khi gửi (Client-Side Preconditions):**
1. Mọi `start_time` và `end_time` luôn ở chuẩn ISO-8601 UTC (`Z`), thoả mãn $t_{\text{end}} > t_{\text{start}}$ và `duration_sec >= 1`.
2. Không bao giờ gửi các phiên đang mở dở (`isOngoing == true`) hoặc các ứng dụng nằm trong danh sách loại trừ nhạy cảm.
3. Múi giờ địa phương thực tế tại thời điểm ghi nhận (`timezone`, ví dụ `"Asia/Ho_Chi_Minh"`) luôn được đính kèm trong `payload_metadata` để tầng Silver của Hưng quy đổi đúng ngày sinh hoạt địa phương khi người dùng đi công tác/du lịch qua múi giờ khác.

---

### 4.2. Lộ Trình Thực Thi 12 Tuần Của Thành Viên 4 — Quốc Việt (Mobile & Client Collector Engineer)

| Giai đoạn | Tuần | Hạng mục công việc trọng tâm (Deliverables) | Đầu ra kiểm chứng & Phối hợp liên thành viên |
| :--- | :---: | :--- | :--- |
| **Khởi tạo & Chuẩn hoá Desktop Collectors** | **Tuần 1** | Chuẩn hoá quy trình cài đặt ActivityWatch, `aw-watcher-web`, `aw-watcher-vscode` trên macOS/Windows/Linux; viết tài liệu [`collector_setup_guide.md`](./clients/desktop_collectors/collector_setup_guide.md). | Phối hợp với **Hưng** thống nhất định dạng JSON sự kiện từ 4 bucket chuẩn tại `localhost:5600`. |
| **Native Kotlin Plugin & FSM Tái tạo Khoảng** | **Tuần 2–3** | Xây dựng khung dự án Flutter (`pubspec.yaml`) và native plugin [`UsageStatsPlugin.kt`](./clients/flutter_app/android/app/src/main/kotlin/com/lifeanalytics/app/UsageStatsPlugin.kt) đọc `UsageStatsManager.queryEvents()`, xử lý tắt màn hình, khoá máy, sập nguồn và gộp chuyển cảnh nội bộ Activity. | Kiểm thử thực tế trên máy thật Android (Samsung OneUI / Xiaomi MIUI / Pixel Emulator); sai số thời lượng $< 1.5\%$ so với Digital Wellbeing gốc của máy. |
| **Lá Chắn Riêng Tư Cục Bộ & UI MVP** | **Tuần 4** | Xây dựng [`usage_stats_service.dart`](./clients/flutter_app/lib/services/usage_stats_service.dart) (danh sách đen app ngân hàng/ví/mật khẩu, sinh `idempotency_key` 128-bit) và giao diện 3 tab trong [`main.dart`](./clients/flutter_app/lib/main.dart). | Trình diễn màn hình Prominent Privacy Disclosure, cấp quyền `PACKAGE_USAGE_STATS` mượt mà và thống kê thời gian dùng app thật trong ngày. |
| **Hàng Đợi Offline SQLite & Đồng Bộ Nền** | **Tuần 5–6** | Lập trình [`offline_sync_queue.dart`](./clients/flutter_app/lib/services/offline_sync_queue.dart) với SQLite `sqflite`, con trỏ lùi 120s chống sót sự kiện, Exponential Backoff + Full Jitter và tác vụ định kỳ 30 phút bằng Android `WorkManager`. | Tích hợp trực tiếp với endpoint `POST /api/v1/events/ingest` của **Khánh**; rút cáp mạng giả lập đứt kết nối 6 giờ rồi bật lại -> đồng bộ đủ 100%, 0 bản ghi trùng. |
| **Kiểm Chứng Cross-Device Fusion & Calendar** | **Tuần 7–8** | Tích hợp luồng Google Calendar OAuth2 (`calendar.readonly` + `syncToken`); đo kiểm đồng thời Laptop + Điện thoại Android cùng hoạt động để kiểm chứng cờ `is_multitasking_overlap`. | Phối hợp với **Hưng** và **Ming** hiệu chỉnh danh sách mapping `package_name` phổ biến tại Việt Nam (`Zalo`, `AnkiDroid`, `Elsa Speak`, `Coursera`, `Shopee`) cho bộ phân loại Tier 1. |
| **Tối Ưu Pin, Hiệu Năng & Bảo Mật** | **Tuần 9–10** | Đo kiểm mức tiêu thụ pin qua Android Studio Energy Profiler & `adb shell dumpsys batterystats`; bổ sung nút Tạm dừng theo dõi (Pause 1h / Hết ngày) và Xoá sạch dữ liệu cục bộ (Local Right-to-Erasure). | Đảm bảo mức tiêu thụ pin nền **$< 1.0\%$/ngày**, thời gian chạy mỗi chu kỳ nền $< 400\text{ ms}$, RAM đỉnh $< 65\text{ MB}$. |
| **Đóng Gói APK/AAB & Chuẩn Bị Google Play** | **Tuần 11–12** | Ký số bản dựng Release (`app-release.aab`), hoàn thiện hồ sơ **Google Play Data Safety Form**, video minh hoạ cấp quyền `PACKAGE_USAGE_STATS` và kiểm thử hồi quy đầu-cuối cùng cả nhóm. | Phối hợp với **Khánh** (URL chính sách quyền riêng tư & trang yêu cầu xoá dữ liệu) và **Hiếu** (CI build check & tài liệu phát hành). |

---

### 4.3. Danh Mục Kiểm Duyệt Phát Hành Google Play Store (Play Console Compliance Checklist — Phối Hợp Với Khánh & Hiếu)

Quyền `PACKAGE_USAGE_STATS` nằm trong nhóm quyền nhạy cảm được đội ngũ xét duyệt Google Play kiểm tra thủ công. Để vượt qua vòng xét duyệt ngay từ lần nộp đầu tiên, Quốc Việt phối hợp chặt chẽ với Khánh và Hiếu thực hiện 5 yêu cầu bắt buộc:

1. **Bản khai App Content -> Sensitive Permissions Declaration:** Giải trình rõ chức năng cốt lõi của ứng dụng là *Personal Productivity & Cross-Device Study Time Analytics* — tính năng thống kê thời gian sử dụng ứng dụng không thể hoạt động nếu thiếu `UsageStatsManager`.
2. **Video quay màn hình thực tế (YouTube Unlisted Demo Link nộp cho Reviewer):** Quay rõ luồng mở app lần đầu -> hiển thị màn hình **Privacy-First Usage Disclosure** toàn màn hình -> người dùng bấm đồng ý -> chuyển sang cài đặt Usage Access của Android -> hiển thị biểu đồ thống kê thực tế ngay trên app.
3. **Mặc định Không Đồng Bộ Lên Mây Khi Chưa Bật Opt-In (`cloudSyncOptIn = false`):** Đảm bảo người dùng chỉ muốn xem thống kê trên điện thoại hoàn toàn không phát sinh bất kỳ lưu lượng mạng nào ra ngoài thiết bị.
4. **Khai báo trung thực mục Data Safety:** Khai báo thu thập *App interactions / App usage duration* với mục đích *App functionality & Analytics*, đánh dấu **Data is encrypted in transit (TLS 1.3)**, **Data is never shared with third parties / advertisers**, và cung cấp đường dẫn xoá dữ liệu cả trong app lẫn trên web (`/api/v1/privacy/erase-user-data`).
5. **Tối ưu tập quyền tối thiểu trong `AndroidManifest.xml`:** Chỉ khai báo đúng `PACKAGE_USAGE_STATS`, `INTERNET` (cho đồng bộ opt-in), `RECEIVE_BOOT_COMPLETED` (cho WorkManager đặt lại lịch sau khởi động máy) và `QUERY_ALL_PACKAGES` / `<queries>` có giải trình hợp lệ cho tính năng chọn ứng dụng loại trừ riêng tư; tuyệt đối **không** xin quyền `AccessibilityService`, `READ_CONTACTS`, `READ_SMS` hay `ACCESS_FINE_LOCATION`.

---

### 4.4. Giá Trị Định Lượng Trên Hồ Sơ Năng Lực (Measurable CV & Portfolio Metrics Cho Quốc Việt)

Sau 12 tuần hoàn thành dự án, **Quốc Việt** sở hữu các điểm nhấn kỹ thuật định lượng rõ ràng, khác biệt hoàn toàn với các đồ án CRUD di động thông thường khi ứng tuyển vị trí **Mobile Engineer (Flutter / Android Kotlin)** hoặc **Client Platform Engineer**:

- **Native Platform Channel & OS Internals:** Thiết kế và hiện thực hoá plugin Kotlin `MethodChannel` giao tiếp trực tiếp với `UsageStatsManager.queryEvents()` và `AppOpsManager`, xây dựng máy trạng thái hữu hạn (FSM) xử lý chuyển tiếp đa Activity nội bộ ($\Delta t \le 750\text{ ms}$) và các sự kiện hệ thống (`SCREEN_NON_INTERACTIVE`, `KEYGUARD_SHOWN`, `DEVICE_SHUTDOWN`), giảm sai lệch đo lường từ $>18\%$ (khi dùng bucket ngày thô) xuống **$< 1.5\%$**.
- **Offline-First Distributed Sync Architecture:** Xây dựng hàng đợi lưu trữ cục bộ bằng SQLite (`sqflite`) tích hợp khoá bất biến tất định 128-bit (`idempotency_key`), cơ chế chồng lấp con trỏ an toàn 120 giây và thuật toán **Exponential Backoff with Full Jitter** đẩy lô 200 sự kiện/lần lên FastAPI, đảm bảo **0% mất mát hoặc trùng lặp dữ liệu** ngay cả khi thiết bị ngoại tuyến nhiều ngày.
- **Battery-Safe Background Execution & Privacy-by-Design:** Tối ưu hoá tiến trình thu thập định kỳ qua Android `WorkManager` tiêu thụ **$< 1\%$ pin/24 giờ**, đồng thời triển khai bộ lọc bảo mật xoá tức thời trên RAM cho hơn 20+ ứng dụng ngân hàng, ví điện tử và trình quản lý mật khẩu, đáp ứng đầy đủ tiêu chuẩn **Google Play Data Safety & Prominent Disclosure**.

---

# PHẦN V: UI/UX DASHBOARD, HẠ TẦNG DEVOPS/QA/MLOPS & LỘ TRÌNH THỰC THI 12 TUẦN (DOMAIN 5 — HIẾU)

> **Phụ trách chuyên môn:** Thành viên 5 — **Hiếu (Frontend Dashboard, DevOps & Quality Assurance Engineer)**
> **Phạm vi mã nguồn sở hữu trong Repository:** [`dashboard/streamlit_app.py`](./dashboard/streamlit_app.py), [`docker-compose.yml`](./docker-compose.yml), [`Dockerfile.backend`](./Dockerfile.backend), [`.github/workflows/ci.yml`](./.github/workflows/ci.yml), [`requirements.txt`](./requirements.txt), [`.env.example`](./.env.example), [`.gitignore`](./.gitignore).

---

## Chương 13: Thiết Kế UI/UX Personal Intelligence Dashboard & Hạ Tầng DevOps, Docker Đa Cấu Hình, Data Quality QA & MLOps

### 13.1. Thiết Kế UI/UX cho Personal Intelligence Dashboard (Từ Streamlit MVP đến Next.js Production)

### 5.1.1. Triết lý thiết kế giao diện phân tích hành vi cá nhân: "Actionable Clarity Over Vanity Metrics"

Phần lớn ứng dụng theo dõi thời gian màn hình (Screen Time thông thường) thất bại trong việc duy trì thói quen dài hạn của người dùng vì rơi vào một trong hai thái cực: hoặc chỉ ném ra các con số thô gây lo âu (*"Bạn đã dùng máy 9 tiếng 42 phút hôm nay"* mà không phân biệt 7 tiếng lập trình sâu với 2 tiếng lướt mạng xã hội), hoặc hiển thị hàng chục biểu đồ rối mắt khiến người dùng quá tải nhận thức (*Cognitive Overload*).

Trong **LifeAnalytics**, giao diện **Personal Intelligence Dashboard** được thiết kế dựa trên 4 nguyên tắc cốt lõi của ngành *Human-Data Interaction (HDI)*:

1. **Progressive Disclosure (Bóc tách thông tin theo tầng nhận thức):** Tầng trên cùng trả lời ngay lập tức câu hỏi *"Hôm nay mình học tập có hiệu quả không?"* trong vòng **< 3 giây** qua 4 thẻ KPI cốt lõi. Tầng giữa giải thích *"Khi nào và trên thiết bị nào mình tập trung tốt nhất?"* qua biểu đồ chuỗi thời gian và bản đồ nhiệt $7 \times 24$. Tầng sâu cung cấp trình mô phỏng công thức toán học, kiểm tra nhật ký sự kiện đã ẩn danh và bảng điều khiển quyền riêng tư.
2. **Strict Real-Data Honesty (Trung thực dữ liệu tuyệt đối — Không dữ liệu giả lập):** Khi người dùng mới cài đặt hoặc chưa bật ActivityWatch (`http://localhost:5600/api/0`) / FastAPI Backend (`http://localhost:8000`), giao diện tuyệt đối **không** hiển thị biểu đồ mẫu giả dạng dữ liệu người dùng. Thay vào đó, hệ thống hiển thị màn hình **Guided Empty-State Onboarding** hướng dẫn từng bước bật quyền macOS Accessibility cho `aw-watcher-window` kèm lệnh kiểm tra trực tiếp.
3. **Explicit Separation Between Telemetry & Simulation (Tách biệt rành mạch giữa Đo lường thực tế và Mô phỏng toán học):** Mọi phép thử *"What-if"* (ví dụ: *"Nếu giảm số lần mở Facebook từ 12 lần xuống 3 lần và tăng phiên học liên tục lên 50 phút thì Focus Score tăng bao nhiêu điểm?"*) được đặt trong tab độc lập **Focus Score Formula Simulator**, gắn nhãn cảnh báo rõ ràng là trình khám phá công thức toán học.
4. **Scientific Humility & Human-in-the-Loop Control (Khiêm tốn khoa học & Quyền kiểm soát của con người):** Mọi thẻ nhận định AI/thống kê đều đi kèm tuyên bố bắt buộc **Correlation $\neq$ Causation** (Tương quan không đồng nghĩa với Nhân quả), hiển thị kích thước mẫu $n$, và cho phép người dùng sửa nhãn phân loại sai chỉ bằng 1 cú nhấp chuột để làm giàu tập dữ liệu huấn luyện `classification_feedback`.

---

### 5.1.2. Kiến trúc Phân cấp Thông tin 7 Thành phần (7-Block Information Hierarchy)

Bố cục màn hình chính của LifeAnalytics tuân theo mô hình quét thị giác chữ **F/Z** trên màn hình rộng (1440px Desktop và Responsive Tablet/Mobile), gồm 7 khối chức năng liên kết chặt chẽ:

| Thứ tự | Thành phần UI | Câu hỏi hành vi cần trả lời | Nguồn API / Bảng dữ liệu | Loại biểu đồ & Quy tắc hiển thị |
| :--- | :--- | :--- | :--- | :--- |
| **Khối 1** | **Overview KPI Strip (4 Hero Cards)** | Hôm nay mình đã đạt bao nhiêu % mục tiêu học tập và độ tập trung thực sự ở mức nào? | `GET /api/v1/analytics/daily` hoặc Live ActivityWatch (`aw-watcher-window` trừ `aw-watcher-afk`) | 4 thẻ Metric có `delta` so với mục tiêu/TB 7 ngày: (1) *Giờ Học & Code Thực Tế*, (2) *Live Focus Score (0–100)* kèm hạng định tính, (3) *Khung Giờ Vàng (Peak Focus Window)*, (4) *Thời gian lọc True-AFK & Số lần xao nhãng MXH*. |
| **Khối 2** | **Peak Focus Window & Hourly Stacked Timeline** | Nhịp sinh học nhận thức (Ultradian Rhythm) trong ngày diễn ra như thế nào? Khung giờ nào bị đứt gãy? | Bảng `activity_events` & `focus_sessions` nhóm theo `EXTRACT(HOUR FROM start_time AT TIME ZONE 'Asia/Ho_Chi_Minh')` | Biểu đồ cột chồng theo giờ (`00h–23h`), mã màu nhất quán: `Coding` (`#2563EB`), `Education` (`#10B981`), `Productivity` (`#06B6D4`), `Social Media` (`#EF4444`), `Entertainment` (`#F59E0B`). |
| **Khối 3** | **Weekly Study vs. Goal Adherence Chart** | Xu hướng 7–30 ngày qua đang tiến bộ hay chững lại so với mục tiêu cam kết? | `GET /api/v1/analytics/daily?range=7d` + `user_goals` (`daily_metrics`, `weekly_metrics`) | Biểu đồ kết hợp (Combo Bar + Line): Cột thể hiện tổng giờ `Education + Coding` mỗi ngày; đường nét đứt thể hiện `target_study_hours` và đường trung bình trượt 7 ngày (7-day Moving Average). |
| **Khối 4** | **Cross-Device Activity Distribution** | Tỷ trọng thời gian giữa MacBook (Deep Work) và Android (Mobile Micro-sessions) ra sao? Có bao nhiêu phút vừa mở bài giảng trên laptop vừa lướt điện thoại? | Kết quả thuật toán Sweep-line Fusion của Hưng (`interval_merger.py` — cờ `is_multitasking_overlap`) | Donut Chart phân bổ danh mục + Thanh chỉ báo *Multitasking Overlap Ratio* giúp người dùng nhận diện thói quen "đa nhiệm giả tạo" (60 phút mở IDE nhưng chồng lấn 20 phút TikTok trên điện thoại). |
| **Khối 5** | **7×24 Study & Deep Work Heatmap** | Đâu là "khung giờ bất khả xâm phạm" ổn định nhất qua các thứ trong tuần để xếp lịch môn khó? | Ma trận tổng hợp 30–90 ngày từ `activity_events` lọc nhóm `Coding` + `Education` | Ma trận nhiệt 7 hàng (`Mon`–`Sun`) $\times$ 24 cột (`00h`–`23h`), thang màu `YlGnBu` chuẩn hoá theo phân vị $P_{95}$ để một ngày thức trắng ôn thi không làm mờ toàn bộ sắc độ các ngày bình thường. |
| **Khối 6** | **Interactive Focus Score Formula Simulator** | Nếu điều chỉnh thói quen (giảm ngắt quãng, kéo dài phiên Pomodoro) hoặc thay đổi trọng số cá nhân hoá thì điểm tập trung biến thiên thế nào? | Thực thi trực tiếp hàm toán học `compute_focus_score()` ngay tại tầng giao diện | 4 thanh trượt trọng số ($w_1=35\%, w_2=30\%, w_3=20\%, w_4=15\%$), 6 thanh trượt biến hành vi, Đồng hồ Gauge `0–100`, Biểu đồ đóng góp từng trụ cột và Đường cong độ nhạy (*Sensitivity Curve*). |
| **Khối 7** | **Non-Causal AI Insight Cards & Privacy Inspector** | Hệ thống rút ra quy luật thống kê nào có ý nghĩa, và dữ liệu nhạy cảm của tôi đang được bảo vệ ra sao? | Bảng `insights` (`insight_generator.py` của Ming) + `privacy.py` của Khánh + Healthcheck trực tiếp | Thẻ nhận định kèm huy hiệu `Correlation != Causation`, nút sửa nhãn nhanh gửi `POST /api/v1/feedback`, bảng trạng thái kết nối hạ tầng và công cụ kiểm thử trực tiếp hàm lọc PII/OAuth token. |

```mermaid
flowchart TD
    subgraph Sources["Tầng Nguồn Dữ Liệu Thực (Local & Backend)"]
        AW["ActivityWatch Local REST API (localhost:5600/api/0)"]
        API["FastAPI Backend Service (localhost:8000/api/v1)"]
        PG["PostgreSQL 16 + Redis 7 Cache (Sub-50ms Reads)"]
    end

    subgraph Guard["Tầng Bảo Vệ & Chuẩn Hoá Trên Client Dashboard"]
        PRIV["Bộ Lọc Quyền Riêng Tư (App Blacklist + URL/Email Redactor)"]
        AFK["Smart AFK Subtraction (Giữ Passive Learning <= 25m)"]
        EMPTY["Guided Setup Empty-State (Khi chưa có dữ liệu thực)"]
    end

    subgraph UI["Personal Intelligence Dashboard (3 Phân Khu Chức Năng)"]
        TAB1["Tab 1: Live Telemetry (4 KPIs, Donut, Hourly Stack, 7x24 Heatmap, Insights)"]
        TAB2["Tab 2: Focus Score Formula Simulator (Sliders 35/30/20/15%, Gauge, Sensitivity Curve)"]
        TAB3["Tab 3: Privacy & Data Health Inspector (Bucket Probe, Live PII Scrubber Test)"]
    end

    AW --> PRIV
    PG --> API
    API --> PRIV
    PRIV --> AFK
    AFK -->|"Có sự kiện hợp lệ"| TAB1
    AFK -->|"0 sự kiện / Offline"| EMPTY
    TAB2 -.->|"Mô phỏng toán học độc lập"| UI
    AW --> TAB3
    API --> TAB3
```

---

### 5.1.3. Lộ trình Tiến hoá Kiến trúc Giao diện: Từ Streamlit MVP (Tuần 4) lên Next.js + Tailwind Production (Tuần 9–12+)

Để tối ưu tốc độ kiểm chứng sản phẩm của nhóm 5 sinh viên mà vẫn đạt chuẩn kiến trúc phần mềm hiện đại khi bảo vệ đồ án / phỏng vấn tuyển dụng, tầng Frontend được thiết kế theo chiến lược **2 giai đoạn không vứt bỏ logic lõi**:

1. **Giai đoạn 1 — Streamlit Analytical MVP (Tuần 1–4, hiện thực tại [`dashboard/streamlit_app.py`](./dashboard/streamlit_app.py)):**
   - **Lý do lựa chọn:** Toàn bộ thành viên Data (Hưng) và ML (Ming) đều viết Python; Streamlit + Plotly cho phép dựng bảng điều khiển tương tác trực tiếp với `pandas.DataFrame` và công thức LaTeX chỉ trong vài trăm dòng mã sạch, giúp kiểm chứng ngay thuật toán trừ AFK, phân loại 3 tầng và công thức Focus Score trên dữ liệu thực của chính 5 thành viên trong nhóm.
   - **Giới hạn kỹ thuật:** Cơ chế chạy lại toàn kịch bản (*top-to-bottom script rerun*) mỗi khi người dùng tương tác widget khiến độ trễ UI dao động `150–400ms`, khả năng tuỳ biến micro-animations, phím tắt bàn phím, quản lý trạng thái phức tạp và đóng gói PWA ngoại tuyến còn hạn chế.

2. **Giai đoạn 2 — Next.js + TypeScript + Tailwind Production Web App (Tuần 9–12 & V2.0):**
   - **Kiến trúc kỹ thuật:** Chuyển sang **Next.js (App Router, TypeScript)** kết hợp **Tailwind CSS + shadcn/ui** cho hệ thống Design System chuẩn mực, **TanStack Query (React Query)** để quản lý cache phía client đồng bộ với tầng Redis của Khánh (đạt thời gian chuyển tab `< 30ms`), và **Apache ECharts / Recharts** cho biểu đồ Heatmap $7 \times 24$ mượt 60fps với hàng chục nghìn điểm dữ liệu.
   - **Tái sử dụng 100% Backend Contract:** Nhờ Khánh đã chuẩn hoá toàn bộ REST API (`/api/v1/analytics/daily`, `/api/v1/goals`, `/api/v1/feedback`, `/api/v1/privacy/export`) qua Pydantic v2 OpenAPI Schema (`/openapi.json`), ứng dụng Next.js tự động sinh TypeScript types bằng `openapi-typescript`, giữ nguyên 100% pipeline xử lý phía sau mà không phải viết lại bất kỳ dòng logic tính toán nào.

| Tiêu chí so sánh | Giai đoạn 1: Streamlit MVP (`dashboard/streamlit_app.py`) | Giai đoạn 2: Next.js + Tailwind + shadcn/ui (Production) |
| :--- | :--- | :--- |
| **Tốc độ phát triển ban đầu** | Rất nhanh (1–2 tuần cho toàn bộ biểu đồ & simulator) | Trung bình (3–4 tuần thiết lập Design System, Auth, State) |
| **Độ trễ chuyển đổi tương tác UI** | `150ms – 400ms` (Python rerun qua WebSocket) | `< 16ms – 50ms` (Client state + TanStack Query + Redis API) |
| **Khả năng sửa nhãn Active Learning** | Form/Button tiêu chuẩn | Inline Popover 1-click + Optimistic UI Update tức thì |
| **Hỗ trợ Mobile Web / PWA Offline** | Hạn chế trên màn hình hẹp | Responsive hoàn chỉnh + Service Worker xem lại báo cáo ngoại tuyến |
| **Vai trò trong chiến lược sản phẩm** | Công cụ R&D nội bộ, kiểm thử thuật toán ML/Data & Demo MVP sớm | Giao diện sản phẩm thương mại hoá & điểm nhấn Frontend/Fullstack trên CV |

---

### 13.2. Kiến Trúc DevOps, Containerization, Data Quality QA & MLOps

### 5.2.1. Chiến lược Docker Compose Đa Cấu hình (`mvp` vs. `lakehouse`): Chạy mượt từ MacBook 8GB RAM đến Linux VPS 150k–500k VNĐ/tháng

Một sai lầm kinh điển của các dự án Data Engineering sinh viên là nhồi nhét đồng thời ZooKeeper, Kafka, Spark Cluster, Airflow Celery, Postgres, ClickHouse, MinIO vào một file `docker-compose.yml` duy nhất ngốn `10–14GB RAM`, khiến máy tính cá nhân MacBook Air 8GB của thành viên trong nhóm bị treo cứng ngay khi gõ `docker compose up`.

Để giải quyết triệt để bài toán tài nguyên, hạ tầng container tại [`docker-compose.yml`](./docker-compose.yml) và [`Dockerfile.backend`](./Dockerfile.backend) được kiến trúc theo **Multi-Profile Resource-Bounded Design**:

1. **Thiết kế Image tối giản và an toàn (`Dockerfile.backend`):**
   - Sử dụng base image `python:3.11-slim`, chỉ cài đặt thư viện hệ thống tối thiểu (`libpq5` cho driver PostgreSQL và `curl` cho container healthcheck).
   - Tận dụng cơ chế phân lớp cache của Docker (*Layer Caching*): sao chép và cài đặt `requirements.txt` trước khi `COPY` mã nguồn `data_pipeline/`, `ml_engine/`, `backend/`, `dashboard/` — giúp thời gian build lại khi sửa code giảm từ `~90 giây` xuống còn **`< 3 giây`**.
   - Vận hành tiến trình dưới quyền người dùng phi đặc quyền `appuser` (*Non-root container execution*) tuân thủ chuẩn bảo mật CIS Docker Benchmark.
   - Hỗ trợ cầu nối mạng `host.docker.internal:host-gateway` để container FastAPI và Streamlit bên trong Docker giao tiếp trực tiếp, an toàn với tiến trình `ActivityWatch` đang lắng nghe trên cổng `5600` của hệ điều hành máy chủ (macOS/Linux/Windows).

2. **Loại bỏ hoàn toàn ZooKeeper bằng Apache Kafka KRaft Mode:**
   - Trong profile `lakehouse`, thay vì triển khai cặp đôi cổ điển `ZooKeeper + Kafka` tiêu tốn hơn `1.5GB RAM`, LifeAnalytics sử dụng `apache/kafka:3.7.0` ở chế độ **KRaft (`KAFKA_PROCESS_ROLES=broker,controller`)** với giới hạn JVM Heap tinh gọn `KAFKA_HEAP_OPTS="-Xmx512M -Xms256M"`, cắt giảm hơn **55% mức tiêu thụ bộ nhớ** mà vẫn đảm bảo đầy đủ ngữ nghĩa phân vùng cho 3 topic `activity.raw`, `activity.cleaned`, `analytics.events`.

3. **Bảng Phân tích Tài nguyên Phần cứng & Chi phí Triển khai Thực tế:**

| Chế độ vận hành | Lệnh khởi chạy | Các dịch vụ hoạt động | Mức tiêu thụ RAM thực tế | Cấu hình máy phù hợp & Chi phí duy trì |
| :--- | :--- | :--- | :--- | :--- |
| **Mode 0: Native Local-Only** *(Tiết kiệm nhất)* | `uvicorn` + `streamlit run` trực tiếp trên máy | ActivityWatch (Native) + FastAPI + SQLite/Local + Streamlit | **~320 MB – 450 MB** | Mọi laptop 8GB RAM (MacBook Air M1/M2, Windows Ultrabook). **Chi phí: 0 VNĐ/tháng.** |
| **Mode 1: Docker Core `mvp`** *(Mặc định)* | `docker compose up -d --build` | `postgres:16-alpine` (cap 512M) + `redis:7-alpine` (cap 192M) + `backend` (cap 512M) + `dashboard` (cap 512M) | **~1.1 GB – 1.5 GB** | MacBook 8GB/16GB RAM hoặc thuê Linux Cloud VPS (2 vCPU, 4GB RAM, 60GB NVMe tại Hetzner/Vultr/Viettel IDC). **Chi phí: ~150.000 – 250.000 VNĐ/tháng.** |
| **Mode 2: Docker Full `lakehouse`** *(Chuẩn Data Eng)* | `docker compose --profile lakehouse up -d --build` | Toàn bộ cụm `mvp` **+** `kafka` KRaft (cap 768M) **+** `minio` S3 Parquet (cap 512M) **+** `airflow-standalone` (cap 1.5G) | **~3.6 GB – 4.3 GB** | Máy trạm dev 16GB+ RAM hoặc Linux VPS (4 vCPU, 8GB RAM, 120GB SSD). **Chi phí: ~350.000 – 500.000 VNĐ/tháng** (chia 5 thành viên chỉ ~70k–100k/người khi demo đồ án). |

---

### 5.2.2. Đường ống CI/CD Tự động trên GitHub Actions (`.github/workflows/ci.yml`)

Mọi thay đổi mã nguồn đẩy lên nhánh `main` hoặc mở Pull Request đều phải vượt qua cổng kiểm định tự động tại [`.github/workflows/ci.yml`](./.github/workflows/ci.yml) trước khi được phép gộp nhánh (*Merge Gate*):

1. **Bước 1 — Khởi tạo môi trường xác định (Deterministic Environment):** Chạy trên máy ảo `ubuntu-latest` với `actions/setup-python@v5` (Python 3.11) kích hoạt bộ nhớ đệm `pip` dựa trên mã băm của `requirements.txt`, rút ngắn thời gian cài đặt thư viện xuống dưới 25 giây.
2. **Bước 2 — Kiểm tra cú pháp AST & lỗi biến chưa định nghĩa bằng `ruff`:** Thực thi `ruff check --select E9,F63,F7,F82 data_pipeline ml_engine backend dashboard` (chặn đứng 100% lỗi cú pháp Python, lỗi kiểu trả về bất hợp lệ hoặc tham chiếu tên biến sai ở thời điểm chạy) kèm báo cáo thống kê toàn cục `ruff check --exit-zero --statistics`.
3. **Bước 3 — Kiểm định biên dịch Bytecode tầng Giao diện:** Chạy `python -m py_compile dashboard/streamlit_app.py` đảm bảo bảng điều khiển Streamlit không bao giờ bị gãy cú pháp khi sửa đổi giao diện.
4. **Bước 4 — Chạy bộ Kiểm thử Đơn vị & Tích hợp Đa Tầng (`pytest`):** Thiết lập `PYTHONPATH` và `TIMEZONE=Asia/Ho_Chi_Minh`, thực thi đồng bộ toàn bộ test suites trên 3 miền cốt lõi:
   - `data_pipeline/tests` (kiểm chứng trừ khoảng AFK thông minh, khử trùng lặp và gộp khoảng đa thiết bị Sweep-line $O(N \log N)$).
   - `ml_engine/tests` (kiểm chứng phân loại 3 tầng Tiếng Việt/Tiếng Anh, ưu tiên `classification_feedback`, tính đơn điệu và miền chặn $[0, 100]$ của Focus Score, phân cụm K-Means).
   - `backend/tests` (kiểm chứng Pydantic v2 contracts, lọc bỏ token/email riêng tư, chống ghi trùng bằng `idempotency_key` và xác nhận đầy đủ 12 bảng DDL trong `backend/sql/schema.sql`).

---

### 5.2.3. Hệ thống Kiểm định Chất lượng Dữ liệu Tự động (Automated Data Quality Assertions)

Trong hệ thống phân tích hành vi cá nhân, **"Dữ liệu bẩn nguy hiểm hơn không có dữ liệu"** — chỉ cần một lỗi cộng dồn trùng lặp giữa laptop và điện thoại biến 2 giờ học thành 4 giờ học, người dùng sẽ mất hoàn toàn niềm tin vào sản phẩm. Nhóm thiết lập **6 Bất biến Chất lượng Dữ liệu (Data Quality Invariants)** kiểm tra tự động ở cả tầng CI (`pytest`) lẫn tầng vận hành Airflow Silver-to-Gold:

1. **Bất biến Nhân quả Thời gian & Miền Thời lượng (Temporal Causality & Duration Bound):**
   $$\forall e \in \mathcal{E}_{\text{silver}}:\quad t_{\text{end}}(e) \ge t_{\text{start}}(e) \quad \land \quad 0 < \text{duration\_sec}(e) \le 86400$$
   Mọi bản ghi có thời lượng âm (do đồng hồ thiết bị nhảy ngược NTP) hoặc kéo dài quá 24 giờ liên tục (do tiến trình treo khi gập màn hình ngủ đông) đều bị cách ly hoặc cắt tại ranh giới ngày.
2. **Bất biến Bảo toàn Thời gian Thực sau Gộp Đa thiết bị (Post-Fusion Wall-Clock Conservation):**
   Với mọi cửa sổ thời gian $[T_1, T_2]$, tổng thời gian hoạt động hợp nhất $\mathcal{U}$ sau thuật toán Sweep-line Interval Union bắt buộc thoả mãn:
   $$\sum_{u \in \mathcal{U}([T_1, T_2])} \bigl(t_{\text{end}}(u) - t_{\text{start}}(u)\bigr) \le T_2 - T_1$$
   Ví dụ kiểm thử chuẩn: 60 phút code trên MacBook (`09:00–10:00`) + 20 phút mở điện thoại Android chồng lấn (`09:20–09:40`) bắt buộc cho ra tổng thời gian hoạt động hợp nhất đúng **60 phút** ($\le 60$), tuyệt đối không bao giờ là 80 phút.
3. **Bất biến Lũy đẳng Đồng bộ Ngoại tuyến (Idempotent Ingestion Contract):**
   Khi ứng dụng Android gửi lại cùng một lô $K$ sự kiện do mạng chập chờn với cùng khoá `idempotency_key = SHA256(device_id || source || start_ts || end_ts || app)`, số bản ghi tăng thêm trong `raw_events` ở lần gửi thứ hai bắt buộc bằng $\Delta N = 0$.
4. **Bất biến Cắt Ranh giới Nửa đêm theo Múi giờ Địa phương (Midnight Boundary Split Invariant):**
   Mọi mốc thời gian lưu trữ vật lý ở chuẩn `UTC` (`TIMESTAMPTZ`), nhưng trước khi tổng hợp vào `daily_metrics`, một phiên học kéo dài từ `23:30` tối Thứ Hai sang `00:45` sáng Thứ Ba theo giờ `Asia/Ho_Chi_Minh` (`UTC+7`) phải được tách chính xác thành `30 phút` cho Thứ Hai và `45 phút` cho Thứ Ba (tổng bảo toàn `75 phút`).
5. **Bất biến Không Rò rỉ Bí mật & PII (Zero-PII / Secret Leakage Assertion):**
   Quét hậu kiểm trên cột `window_title` và `url` của bảng `activity_events`: số lượng chuỗi khớp biểu thức chính quy email cá nhân hoặc tham số nhạy cảm (`access_token=`, `api_key=`, `password=`, `sessionid=`) bắt buộc bằng **0**; số sự kiện thuộc danh sách đen (`1Password`, `Bitwarden`, `Keychain Access`) lọt lên server bắt buộc bằng **0**.
6. **Bất biến Toàn vẹn Miền Điểm số ML (Focus Score Mathematical Bound):**
   $$\forall \mathbf{x} \in \mathbb{R}_{\ge 0}^k,\; \forall \mathbf{w} \in \mathbb{R}_{\ge 0}^4 \setminus \{\mathbf{0}\}:\quad 0.0 \le \text{FocusScore}(\mathbf{x}, \mathbf{w}) \le 100.0 \quad \land \quad \neg\text{isnan}(\text{FocusScore})$$
   Kể cả trong các trường hợp biên cực đoan (`study_goal_hours = 0`, `total_goals = 0`, `interruption_count = 1000`), hàm tính điểm không bao giờ phép sinh lỗi chia cho 0 (`ZeroDivisionError`) hay giá trị `NaN`/`Inf`.

---

### 5.2.4. Vận hành Mô hình Học máy (Lightweight MLOps) & Giám sát Trôi dạt Dữ liệu (Model Drift Monitoring)

Hành vi học tập và công cụ phần mềm của một sinh viên/kỹ sư thay đổi liên tục theo từng học kỳ (ví dụ: học kỳ trước dùng `Eclipse` học Java, học kỳ này chuyển sang `Cursor`, `RustRover` và đọc tài liệu `Ray.io`). Nếu mô hình phân loại đứng yên, độ chính xác sẽ suy giảm nhanh chóng (*Concept & Covariate Drift*). Hiếu phối hợp cùng Ming triển khai chu trình **Lightweight MLOps** gọn nhẹ không cần cụm Kubernetes cồng kềnh:

1. **Định danh & Lưu vết Phiên bản Mô hình (Artifact Versioning):** Mỗi lần Airflow chạy tác vụ huấn luyện lại mô hình Tier-2 (`TfidfVectorizer + LogisticRegression`), tạo ra gói metadata định danh `model_v{YYYYMMDD}_{git_sha}` lưu vào bucket MinIO `lifeanalytics-silver/models/` kèm các chỉ số: `macro_f1`, `per_class_recall`, `training_sample_count`, và ngưỡng tin cậy `confidence_threshold`. Cột `model_version` trong bảng `predictions` luôn ghi rõ phiên bản nào đã sinh ra kết quả dự đoán.
2. **Phát hiện Trôi dạt Phân phối bằng Chỉ số PSI (Population Stability Index):**
   Hằng tuần, pipeline so sánh phân phối xác suất dự đoán / tỷ lệ danh mục của 7 ngày gần nhất ($Q_i$) với phân phối chuẩn lúc huấn luyện ($P_i$) qua công thức:
   $$\text{PSI} = \sum_{i=1}^{C} (P_i - Q_i) \ln\left(\frac{P_i + \epsilon}{Q_i + \epsilon}\right)$$
   - $\text{PSI} < 0.10$: Phân phối ổn định, giữ nguyên mô hình hiện hành.
   - $0.10 \le \text{PSI} \le 0.20$: Có dịch chuyển nhẹ (ví dụ mùa thi cuối kỳ giờ `Education` tăng đột biến), ghi log theo dõi.
   - $\text{PSI} > 0.20$ **hoặc** tỷ lệ sự kiện có độ tự tin thấp ($\max_c P(y=c \mid x) < 0.55$) vượt quá **15%**, **hoặc** tích luỹ đủ **$\ge 50$ nhãn sửa sai mới** trong bảng `classification_feedback`: Tự động kích hoạt DAG huấn luyện lại (*Champion–Challenger Gate*: mô hình mới chỉ được thăng cấp lên Production nếu đạt `Macro-F1_challenger >= Macro-F1_champion - 0.005` trên tập kiểm định cố định).

---

### 5.2.5. Đóng gói Hồ sơ Năng lực (Portfolio Packaging) Chuẩn Tuyển dụng Quốc tế

Để biến dự án thành "vũ khí" sắc bén nhất trong hồ sơ ứng tuyển của cả 5 thành viên, kho mã nguồn được đóng gói theo tiêu chuẩn Open-Source Production:
- **Khởi chạy 1 dòng lệnh (One-Command Reproducibility):** Người phỏng vấn có thể clone repo và chạy `pytest` trong 10 giây, mở `streamlit run dashboard/streamlit_app.py` để thử ngay Focus Score Simulator hoặc kết nối ActivityWatch thật, hay bật `docker compose up -d` để kiểm chứng toàn bộ 12 bảng PostgreSQL + FastAPI.
- **Bằng chứng Kỹ thuật Minh bạch:** Huy hiệu GitHub Actions CI xanh, sơ đồ kiến trúc Mermaid trực quan, tài liệu nghiên cứu đặc tả toán học đầy đủ, cam kết quyền riêng tư rõ ràng và kịch bản quay video Demo 3 phút (60s kiến trúc & vấn đề $\rightarrow$ 60s thu thập thực MacBook + Android & gộp khoảng $\rightarrow$ 60s ML phân loại + Dashboard & Focus Score).

---

## Chương 14: Lộ Trình Thực Thi Tổng Thể 12 Tuần (26 Tasks Cụ Thể), Ma Trận RACI, Quy Trình Git Nhóm & Playbook Thành Viên 5 (Hiếu)

### 5.3.1. Sơ đồ Luồng Tiến độ 12 Tuần (Mermaid Execution Roadmap)

```mermaid
flowchart LR
    W1["Tuần 1: Khởi tạo Kiến trúc, Schema 12 Bảng & CI/CD (T01-T04)"]
    W23["Tuần 2-3: Desktop Collector, AFK Cleaner, FastAPI Ingest & Rule Classifier (T05-T09)"]
    W4["Tuần 4: MỐC MVP 1 - E2E MacBook -> Postgres -> Streamlit Dashboard (T10-T12)"]
    W56["Tuần 5-6: Android UsageStats, Offline Queue, Cross-Device Fusion & TF-IDF ML (T13-T16)"]
    W78["Tuần 7-8: Kafka KRaft, MinIO/Airflow Medallion, Embeddings, Clustering & Focus Score (T17-T20)"]
    W910["Tuần 9-10: Redis Sub-50ms Cache, Privacy/GDPR API, Browser/VSCode/Calendar & UI Nâng Cao (T21-T23)"]
    W1112["Tuần 11-12: MLOps Drift, E2E Load/QA Audit, Play Store Compliance & Bảo Vệ Đồ Án (T24-T26)"]

    W1 --> W23 --> W4 --> W56 --> W78 --> W910 --> W1112
```

---

### 5.3.2. Bảng Phân công Chi tiết 26 Công việc Cụ thể (Master 12-Week, 26-Task Execution Matrix)

Danh sách **26 đầu việc kỹ thuật (`T01` – `T26`)** được phân bổ cân bằng tải công việc, rõ đầu vào – đầu ra và tiêu chí nghiệm thu định lượng cho đúng **5 thành viên**:
- **1. Hưng** — Team Lead & Data Engineering (`data_pipeline/`)
- **2. Ming** — Machine Learning & NLP Engineer (`ml_engine/`)
- **3. Khánh** — Backend & Database Architect (`backend/`)
- **4. Quốc Việt** — Mobile & Client Collector Engineer (`clients/`)
- **5. Hiếu** — Frontend Dashboard, DevOps & QA (`dashboard/`, Docker, CI/CD)

| Mã Task | Giai đoạn | Tên công việc cụ thể | Phụ trách chính (Owner) | Phối hợp | Đầu ra mã nguồn / Tài liệu & Tiêu chí nghiệm thu (Definition of Done) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **T01** | **Tuần 1** | Chốt đặc tả kiến trúc 5 tầng, chuẩn JSON Event Envelope & quy ước múi giờ `UTC` / `Asia/Ho_Chi_Minh` | **1. Hưng** | Cả nhóm | Đặc tả kiến trúc thống nhất; chuẩn hoá 10 trường sự kiện (`event_uid`, `source`, `device`, `start_ts`, `end_ts`, `duration_sec`, `app`, `title`, `url`, `is_afk`). |
| **T02** | **Tuần 1** | Thiết kế ERD & viết DDL PostgreSQL khởi tạo đầy đủ 12 bảng lõi kèm Indexes & `CHECK` constraints | **3. Khánh** | 1. Hưng, 2. Ming | File `backend/sql/schema.sql` chạy sạch trên PostgreSQL 16; có `idempotency_key UNIQUE`, khoá ngoại và dữ liệu danh mục gốc `activity_categories`. |
| **T03** | **Tuần 1** | Xây dựng kho bài mẫu nhãn thực tế (Taxonomy 7 nhóm) & khung đánh giá Macro-F1 cho bài toán phân loại | **2. Ming** | 1. Hưng | Định nghĩa ranh giới rõ ràng giữa `Education`, `Coding`, `Productivity`, `Social Media`, `Entertainment`, `Personal`, `Other` cho cả tiêu đề Tiếng Việt & Tiếng Anh. |
| **T04** | **Tuần 1** | Thiết lập Monorepo, `.gitignore`, `.env.example`, `requirements.txt`, Docker `mvp` & GitHub Actions CI | **5. Hiếu** | Cả nhóm | `.github/workflows/ci.yml` tự động chạy `ruff` + `pytest` trên mọi PR; `docker compose up -d` dựng thành công Postgres 16 + Redis 7. |
| **T05** | **Tuần 2–3** | Lập trình `ActivityWatchClient` thu thập tăng trưởng (Incremental Sync) từ `localhost:5600/api/0` | **1. Hưng** | 4. Quốc Việt | `data_pipeline/collector/activitywatch_client.py` tự dò buckets (`window`, `web`, `afk`, `vscode`), xử lý timeout/offline êm ái không làm sập tiến trình. |
| **T06** | **Tuần 2–3** | Lập trình bộ làm sạch `SmartAFKCleaner` (khử trùng lặp, cắt ranh giới ngày, giữ Passive Learning) | **1. Hưng** | 2. Ming | `data_pipeline/cleaning/afk_cleaner.py` trừ chính xác khoảng `True AFK` nhưng bảo toàn phiên đọc PDF/xem bài giảng Coursera $\le 25$ phút; pass unit tests. |
| **T07** | **Tuần 2–3** | Xây dựng FastAPI `/health`, `/api/v1/events/ingest` (lũy đẳng) & bộ lọc quyền riêng tư `privacy.py` | **3. Khánh** | 4. Quốc Việt, 5. Hiếu | `backend/app/main.py`, `schemas.py`, `privacy.py` tự động cắt OAuth token/email/app nhạy cảm trước khi lưu và loại bỏ 100% sự kiện trùng `idempotency_key`. |
| **T08** | **Tuần 2–3** | Phát triển Bộ phân loại Tầng 1 (Rule-based & Regex đa ngôn ngữ Việt/Anh) có độ trễ `< 1ms` | **2. Ming** | 1. Hưng | Tier 1 trong `ml_engine/classifier/activity_classifier.py` nhận diện chính xác IDE, domain học thuật, MXH phổ biến tại Việt Nam (Zalo, Facebook, TikTok). |
| **T09** | **Tuần 2–3** | Khởi tạo dự án Flutter Android, màn hình Onboarding xin quyền riêng tư & hướng dẫn cài Desktop Collectors | **4. Quốc Việt** | 3. Khánh | `clients/flutter_app/pubspec.yaml`, khung `main.dart` với màn hình Consent minh bạch và tài liệu `clients/desktop_collectors/collector_setup_guide.md`. |
| **T10** | **Tuần 4** | Xây dựng **Streamlit Personal Intelligence Dashboard MVP** kết nối trực tiếp ActivityWatch & FastAPI | **5. Hiếu** | 1. Hưng, 3. Khánh | `dashboard/streamlit_app.py` hiển thị KPI thực tế, biểu đồ Donut/Hourly/Heatmap $7 \times 24$, trình mô phỏng Focus Score và màn hình hướng dẫn khi Offline. |
| **T11** | **Tuần 4** | Tích hợp luồng dữ liệu đầu-cuối **MVP Milestone 1** (MacBook ActivityWatch $\rightarrow$ Cleaner $\rightarrow$ API $\rightarrow$ UI) | **1. Hưng** | 3. Khánh, 5. Hiếu | Chạy thông suốt dữ liệu thật trên máy của cả 5 thành viên trong nhóm; đối soát sai số tổng thời gian học so với bấm giờ thực tế `< 2%`. |
| **T12** | **Tuần 4** | Viết gói kiểm thử tự động Đợt 1 (`pytest`) cho Data Cleaning, Tier-1 Classifier & FastAPI Ingest | **5. Hiếu** | 1. Hưng, 2. Ming, 3. Khánh | Tất cả test suites trong `data_pipeline/tests`, `ml_engine/tests`, `backend/tests` đạt tỷ lệ vượt qua **100%** trên GitHub Actions CI. |
| **T13** | **Tuần 5–6** | Lập trình Kotlin `UsageStatsPlugin.kt` tái tạo khoảng thời gian từ `ACTIVITY_RESUMED` / `ACTIVITY_PAUSED` | **4. Quốc Việt** | 1. Hưng | Bridge MethodChannel Android đọc chính xác sự kiện chuyển tiếp foreground/background thay vì hàm `queryUsageStats()` bị lệch múi giờ hệ điều hành. |
| **T14** | **Tuần 5–6** | Xây dựng hàng đợi ngoại tuyến SQLite (`offline_sync_queue.dart`) + lọc blacklist cục bộ trên Android | **4. Quốc Việt** | 3. Khánh | Lưu tạm sự kiện khi mất Wi-Fi, loại bỏ hoàn toàn ứng dụng ngân hàng/mật khẩu ngay trên điện thoại và đồng bộ theo lô với cơ chế Exponential Backoff. |
| **T15** | **Tuần 5–6** | Hiện thực thuật toán **Cross-Device Interval Merger** $O(N \log N)$ & nhận diện Multitasking Overlap | **1. Hưng** | 4. Quốc Việt | `data_pipeline/fusion/interval_merger.py` hợp nhất dòng thời gian MacBook + Android không cộng dồn trùng lặp, gắn cờ `is_multitasking_overlap` chuẩn xác. |
| **T16** | **Tuần 5–6** | Huấn luyện Bộ phân loại Tầng 2 (`TF-IDF + LogisticRegression`) & cơ chế học chủ động từ `classification_feedback` | **2. Ming** | 3. Khánh | Tier 2 trong `activity_classifier.py` kèm API `POST /api/v1/feedback` cho phép ưu tiên tuyệt đối nhãn do người dùng chỉnh sửa. |
| **T17** | **Tuần 7–8** | Triển khai Docker Compose profile `lakehouse` (Apache Kafka KRaft + MinIO S3 + Airflow Standalone) | **5. Hiếu** | 1. Hưng | `docker compose --profile lakehouse up -d` khởi chạy ổn định trong giới hạn `< 4.5GB RAM`, không phụ thuộc ZooKeeper. |
| **T18** | **Tuần 7–8** | Thiết kế Airflow DAG kiến trúc Medallion (`Bronze Parquet -> Silver Cleaned/Fused -> Gold Postgres`) | **1. Hưng** | 3. Khánh, 5. Hiếu | `data_pipeline/airflow_dags/medallion_pipeline_dag.py` điều phối tự động lịch tổng hợp `daily_metrics` và `weekly_metrics` có cơ chế chạy lại an toàn (Backfill). |
| **T19** | **Tuần 7–8** | Tích hợp Tầng 3 Semantic Embeddings & công thức toán học **Focus Score (35/30/20/15%)** | **2. Ming** | 5. Hiếu | `ml_engine/scoring/focus_score.py` và giao diện nhúng ngữ nghĩa đa ngôn ngữ phân biệt chính xác mục đích dùng ChatGPT/YouTube học thuật vs giải trí. |
| **T20** | **Tuần 7–8** | Xây dựng mô-đun Phân cụm Hành vi (`K-Means`, `Isolation Forest`) & sinh nhận định `insight_generator.py` | **2. Ming** | 3. Khánh | `ml_engine/analytics/behavioral_clustering.py` phân nhóm kiểu ngày (High-Study / Balanced / Distracted), phát hiện ngày bất thường và xuất Insight phi nhân quả. |
| **T21** | **Tuần 9–10** | Tối ưu hoá truy vấn tổng hợp bằng Redis Cache (`< 50ms`), phân vùng bảng theo tháng & API `/api/v1/goals` | **3. Khánh** | 5. Hiếu | Cache-aside trên Redis 7 với TTL hợp lý và xoá cache tự động khi có sự kiện mới hoặc khi người dùng cập nhật mục tiêu ngày/tuần. |
| **T22** | **Tuần 9–10** | Hoàn thiện bộ API Quyền riêng tư chuẩn GDPR & Google Play (`/privacy/export`, `/privacy/erase-user-data`) | **3. Khánh** | 4. Quốc Việt | Cho phép người dùng tải về toàn bộ dữ liệu cá nhân dạng JSON chuẩn hoá hoặc xoá vĩnh viễn toàn bộ chuỗi bảng liên quan trong 1 giao dịch ACID. |
| **T23** | **Tuần 9–10** | Mở rộng hệ sinh thái Collectors (`aw-watcher-web`, `aw-watcher-vscode`, Google Calendar) & nâng cấp UI | **4. Quốc Việt** | 5. Hiếu, 1. Hưng | Đối chiếu lịch học dự kiến trên Google Calendar với thời gian thực tế; hoàn thiện giao diện kiểm thử quyền riêng tư & nâng cấp trải nghiệm Dashboard. |
| **T24** | **Tuần 11–12** | Triển khai giám sát độ trôi mô hình (PSI Drift), kiểm định 6 bất biến Data Quality & kiểm thử chịu tải API | **5. Hiếu** | 2. Ming, 3. Khánh | Kịch bản kiểm thử tải đạt thông lượng hàng nghìn sự kiện/lô không rò rỉ bộ nhớ; cảnh báo tự động khi $\text{PSI} > 0.20$. |
| **T25** | **Tuần 11–12** | Rà soát tuân thủ Google Play Console (`PACKAGE_USAGE_STATS` Prominent Disclosure, Data Safety Form) & iOS R&D | **4. Quốc Việt** | 3. Khánh, 5. Hiếu | Hoàn tất hồ sơ minh bạch quyền truy cập Android và báo cáo nghiên cứu khả thi `Screen Time API / FamilyControls` cho lộ trình iOS Phase 2. |
| **T26** | **Tuần 11–12** | Đóng gói Master Document, chuẩn hoá `README.md`, diễn tập Demo thực tế 3 phút & tổng duyệt bảo vệ | **1. Hưng** | 2. Ming, 3. Khánh, 4. Quốc Việt, 5. Hiếu | Bộ mã nguồn sạch 100%, toàn bộ `pytest` + `ruff` xanh trên nhánh `main`, tài liệu kỹ thuật hoàn chỉnh sẵn sàng công bố GitHub & đưa vào CV. |

---

### 5.3.3. Ma trận Trách nhiệm RACI Liên Thành Viên (Cross-Functional RACI Matrix)

Quy ước chuẩn quản trị dự án phần mềm:
- **R (Responsible):** Người trực tiếp viết mã / thực thi kỹ thuật.
- **A (Accountable):** Người chịu trách nhiệm phê duyệt cuối cùng về chất lượng nghiệm thu (mỗi hạng mục chỉ có **duy nhất 1 chữ A**).
- **C (Consulted):** Người được tham vấn thiết kế giao diện / hợp đồng dữ liệu hai chiều.
- **I (Informed):** Người được cập nhật kết quả để đồng bộ tiến độ.

| Hạng mục Kiến trúc / Giao phẩm Cốt lõi | 1. Hưng (Lead & Data) | 2. Ming (ML & NLP) | 3. Khánh (Backend & DB) | 4. Quốc Việt (Mobile & Clients) | 5. Hiếu (Dashboard, DevOps & QA) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **1. Kiến trúc tổng thể 5 tầng & Chuẩn Event Schema** | **A / R** | C | C | C | C |
| **2. Desktop Collector (`activitywatch_client.py`) & AFK Cleaning** | **A / R** | C | I | C | I |
| **3. Cross-Device Interval Fusion ($O(N \log N)$) & Airflow Medallion DAG** | **A / R** | I | C | C | C |
| **4. Phân loại Hoạt động 3 Tầng (Rules + TF-IDF + Embeddings)** | C | **A / R** | C | I | I |
| **5. Công thức Focus Score, Phân cụm K-Means & Non-causal Insights** | C | **A / R** | C | I | C |
| **6. Thiết kế 12 Bảng PostgreSQL DDL, Partitioning & Indexes** | C | C | **A / R** | I | C |
| **7. FastAPI Ingestion, Redis Caching & Privacy/GDPR Endpoints** | C | I | **A / R** | C | C |
| **8. Ứng dụng Flutter + Kotlin `UsageStatsManager` & SQLite Offline Sync** | C | I | C | **A / R** | C |
| **9. Hồ sơ tuân thủ Google Play Console & Nghiên cứu iOS Screen Time** | I | I | C | **A / R** | C |
| **10. Personal Intelligence Dashboard (Streamlit MVP $\rightarrow$ Next.js)** | C | C | C | I | **A / R** |
| **11. Hạ tầng Docker (`mvp` / `lakehouse`), GitHub Actions CI & QA Gate** | C | C | C | C | **A / R** |

---

### 5.3.4. Quy trình Làm việc Nhóm trên Git (Team Git Workflow, Branching & PR Review Gates)

Để 5 kỹ sư phát triển song song trên cùng một Monorepo mà không bao giờ xảy ra xung đột ghi đè file (*Merge Conflict Hell*) hay làm gãy nhánh chính trước giờ demo, toàn nhóm tuân thủ kỷ luật **Trunk-Based Feature Branching**:

1. **Quy ước Đặt tên Nhánh theo Định danh Thành viên (Strict Branch Naming Convention):**
   - Nhánh chính `main`: Luôn ở trạng thái sẵn sàng triển khai (*Deployable & Green CI*), nghiêm cấm `git push --force` hoặc push trực tiếp không qua Pull Request.
   - Nhánh tính năng mới:
     - **1. Hưng:** `feat/hung-aw-collector`, `feat/hung-afk-cleaner`, `feat/hung-interval-merger`, `feat/hung-airflow-medallion`
     - **2. Ming:** `feat/ming-tier1-rules`, `feat/ming-tfidf-classifier`, `feat/ming-focus-score`, `feat/ming-kmeans-insights`
     - **3. Khánh:** `feat/khanh-postgres-schema`, `feat/khanh-fastapi-ingest`, `feat/khanh-privacy-scrubber`, `feat/khanh-redis-cache`
     - **4. Quốc Việt:** `feat/quocviet-kotlin-usagestats`, `feat/quocviet-sqlite-sync`, `feat/quocviet-flutter-consent`, `feat/quocviet-collectors-guide`
     - **5. Hiếu:** `feat/hieu-streamlit-dashboard`, `feat/hieu-docker-profiles`, `feat/hieu-github-actions-ci`, `feat/hieu-dq-mlops`
   - Nhánh sửa lỗi & tài liệu: `fix/<ten-thanh-vien>-<mo-ta-ngan>`, `docs/<ten-thanh-vien>-<mo-ta-ngan>`.

2. **Chuẩn Thông điệp Commit (Conventional Commits):**
   Sử dụng tiền tố phạm vi rõ ràng: `feat(pipeline): ...`, `feat(ml): ...`, `feat(backend): ...`, `feat(mobile): ...`, `feat(dashboard): ...`, `ci(devops): ...`, `test(qa): ...` để tự động trích xuất Changelog mỗi tuần.

3. **4 Cổng Kiểm duyệt Pull Request Bắt buộc (PR Review Gates):**
   - **Gate 1 (Automated CI):** Workflow `.github/workflows/ci.yml` (`ruff` + `py_compile` + `pytest`) bắt buộc báo xanh 100%.
   - **Gate 2 (File Ownership Isolation):** Mỗi PR chỉ chạm vào thư mục thuộc miền phụ trách; nếu cần thay đổi hợp đồng giao tiếp liên miền (`schemas.py` hoặc `schema.sql`), bắt buộc gắn thẻ review của cả **1. Hưng (Team Lead)** và **3. Khánh (DB Architect)**.
   - **Gate 3 (Privacy & Real-Data Audit):** Reviewer kiểm tra xác nhận PR không chứa bất kỳ file `.env`, khoá bí mật, dữ liệu cá nhân thật của thành viên hay dữ liệu người dùng giả lập.
   - **Gate 4 (Test Coverage Proof):** Mọi thuật toán xử lý khoảng thời gian, tính điểm hoặc lọc quyền riêng tư mới đều phải đi kèm ít nhất 2 ca kiểm thử biên (*Edge-case unit tests*).

---

### 5.3.5. Playbook Chi Tiết Cho Thành Viên 5 — Hiếu (Frontend Dashboard, DevOps & QA)

### 5.4.1. Sứ mệnh Kỹ thuật & Phạm vi Sở hữu

Trong đội hình 5 người của **LifeAnalytics**, nếu Hưng xây dựng đường ống nước sạch, Ming chế tạo bộ não phân tích, Khánh kiến tạo kho lưu trữ và cổng giao tiếp bảo mật, Quốc Việt vươn cánh tay thu thập tới thiết bị di động, thì **Hiếu là người biến toàn bộ sức mạnh ngầm đó thành trải nghiệm thị giác sống động trước mắt người dùng — đồng thời là "người gác cổng độ tin cậy" đảm bảo toàn hệ thống chạy mượt, đúng toán học và triển khai được chỉ bằng một câu lệnh**.

### 5.4.2. Lịch trình Tác chiến Cá nhân của Hiếu qua 12 Tuần

- **Tuần 1 (Foundation & CI Bootstrap):** Khởi tạo cấu trúc kho mã nguồn chuẩn; biên soạn `.gitignore` bảo vệ tuyệt đối dữ liệu nhạy cảm trên cả Python lẫn Flutter/Android; viết `.env.example`, `requirements.txt`, `Dockerfile.backend` (Python 3.11-slim, non-root `appuser`), khung `docker-compose.yml` profile mặc định `mvp` và kích hoạt GitHub Actions CI (`.github/workflows/ci.yml`).
- **Tuần 2–3 (UI Wireframing & Connector Prototyping):** Thiết kế hệ thống phân cấp thông tin 7 khối và bảng màu chuẩn khả năng tiếp cận (*Accessibility*); viết trình kết nối trực tiếp tới `http://localhost:5600/api/0` và `http://localhost:8000/health` kèm bộ kiểm tra độ trễ mili-giây và cơ chế fallback hướng dẫn cài đặt trung thực khi máy người dùng chưa bật ActivityWatch.
- **Tuần 4 (Streamlit MVP Launch & QA Gate 1):** Hoàn thiện [`dashboard/streamlit_app.py`](./dashboard/streamlit_app.py) với đủ 3 phân khu (*Live Telemetry*, *Focus Score Formula Simulator*, *Privacy & Data Health Inspector*); phối hợp cùng Hưng, Ming, Khánh rà soát toàn bộ ca kiểm thử `pytest` đợt 1 để chốt cột mốc Demo nội bộ đầu tiên.
- **Tuần 5–6 (Cross-Device Visualization & API Contract Testing):** Bổ sung hiển thị tỷ lệ *Multitasking Overlap* giữa MacBook và Android; viết kịch bản kiểm thử tích hợp cho luồng đồng bộ lô sự kiện từ hàng đợi ngoại tuyến của Quốc Việt vào FastAPI của Khánh.
- **Tuần 7–8 (Lakehouse Containerization — Kafka KRaft, MinIO, Airflow):** Mở rộng `docker-compose.yml` với profile `lakehouse`; tinh chỉnh giới hạn bộ nhớ (`deploy.resources.limits.memory`) cho từng container để toàn cụm 7 dịch vụ chạy ổn định dưới ngưỡng `4.3GB RAM`; nhúng công thức toán học Focus Score chuẩn của Ming vào trình mô phỏng độ nhạy trên giao diện.
- **Tuần 9–10 (Performance Tuning & Next.js Production Architecture):** Đo đạc độ trễ API trước và sau khi bật Redis Cache cùng Khánh (mục tiêu P95 `< 50ms`); xây dựng công cụ kiểm thử trực tiếp hàm lọc PII/URL trên giao diện để người dùng tận mắt kiểm chứng cơ chế bảo vệ quyền riêng tư; khởi tạo bản mẫu kiến trúc Next.js + Tailwind cho lộ trình V2.0.
- **Tuần 11–12 (MLOps Drift Guard, Stress QA & Release Engineering):** Tích hợp kiểm tra chỉ số trôi dạt phân phối $\text{PSI}$ và 6 bất biến chất lượng dữ liệu; kiểm thử khởi chạy sạch từ con số 0 (*Clean-room Deployment Test*) trên cả macOS lẫn máy ảo Linux; hoàn thiện tài liệu hướng dẫn vận hành phục vụ bảo vệ đồ án.

---

### 5.4.3. Điểm Giao tiếp Kỹ thuật (Integration Contracts) Giữa Hiếu và 4 Đồng Đội

1. **Với Thành viên 1 — Hưng (Data Engineering):**
   - Hiếu mount trực tiếp thư mục `./data_pipeline/airflow_dags` và `./data_pipeline` vào container `airflow-standalone` trong `docker-compose.yml`, đảm bảo biến môi trường `TIMEZONE=Asia/Ho_Chi_Minh`, `MINIO_ENDPOINT`, `DATABASE_URL` khớp 100% với code DAG của Hưng.
   - Logic trừ `True AFK` và giữ lại `Passive Learning` trên chế độ đọc trực tiếp của `streamlit_app.py` tuân thủ cùng quy tắc toán học với `afk_cleaner.py` của Hưng.
2. **Với Thành viên 2 — Ming (ML & NLP):**
   - Trình mô phỏng **Focus Score Formula Simulator** trên Dashboard hiện thực chính xác hệ trọng số `35% / 30% / 20% / 15%` và 4 dải phân loại định tính (`Xuất sắc`, `Khá tốt`, `Trung bình`, `Cần cải thiện`) từ `focus_score.py` của Ming, đồng thời hiển thị đầy đủ cảnh báo `Correlation != Causation` cho mọi thẻ nhận định từ `insight_generator.py`.
3. **Với Thành viên 3 — Khánh (Backend & Database):**
   - Container `postgres` tự động nạp `./backend/sql/schema.sql` của Khánh qua `/docker-entrypoint-initdb.d/01_schema.sql:ro` ngay lần khởi tạo đầu tiên.
   - Container `dashboard` đợi `backend` vượt qua healthcheck `/health` (`condition: service_healthy`) trước khi mở cổng `8501`, và giao tiếp qua chuẩn JSON của `/api/v1/analytics/daily`, `/api/v1/goals`, `/api/v1/feedback`.
4. **Với Thành viên 4 — Quốc Việt (Mobile & Collectors):**
   - `.gitignore` và quy ước CI bảo vệ sạch sẽ cây thư mục `clients/flutter_app/` (loại trừ `.dart_tool/`, `build/`, `*.apk`, `local.properties`).
   - Màn hình hướng dẫn Empty-State trên Dashboard dẫn chiếu đồng bộ với quy trình cấp quyền macOS Accessibility và Android Usage Access trong `collector_setup_guide.md` của Quốc Việt.

---

### 5.4.4. Bộ Chỉ số Định lượng Giá trị Hồ sơ Năng lực (Quantifiable CV Impact Metrics cho Hiếu)

Khi ứng tuyển các vị trí **DevOps / Platform Engineer**, **Frontend / Fullstack Engineer** hoặc **Data QA / MLOps Engineer**, Hiếu có thể trình bày các thành tựu đo lường được trực tiếp từ dự án:

- **Tối ưu hoá Hạ tầng Container Đa tầng:** Thiết kế kiến trúc Docker Compose phân tách 2 profile (`mvp` 4 dịch vụ tiêu thụ `~1.3GB RAM` và `lakehouse` 7 dịch vụ gồm PostgreSQL 16, Redis 7, FastAPI, Streamlit, Apache Kafka **KRaft không ZooKeeper**, MinIO S3, Airflow tiêu thụ `< 4.3GB RAM`), giảm **> 50% chi phí bộ nhớ** so với cụm Big Data truyền thống và triển khai trọn gói trên VPS Linux chỉ từ **150.000–500.000 VNĐ/tháng**.
- **Tự động hoá Cổng Kiểm định CI/CD & Data Quality:** Thiết lập đường ống GitHub Actions kiểm tra tĩnh `ruff`, biên dịch bytecode và thực thi tự động 3 bộ test suites (`data_pipeline`, `ml_engine`, `backend`), bảo vệ 6 bất biến chất lượng dữ liệu (bảo toàn thời gian thực hậu gộp khoảng, lũy đẳng đồng bộ ngoại tuyến, không rò rỉ token/PII).
- **Thiết kế Giao diện Phân tích Hành vi Trực quan & Minh bạch:** Phát triển Personal Intelligence Dashboard kết nối thời gian thực tới ActivityWatch REST API và FastAPI Backend, tích hợp bản đồ nhiệt học tập $7 \times 24$, bộ kiểm thử ẩn danh hoá dữ liệu trực tiếp và trình mô phỏng độ nhạy toán học Focus Score.

---

### 5.3.6. Tài Liệu Tham Khảo Chuyên Biệt Khối Dashboard, Docker & CI/CD

1. **ActivityWatch Official Documentation** — REST API Specification (`/api/0/buckets`, `/api/0/events`) & Watchers Architecture: `https://docs.activitywatch.net/`
2. **Docker Compose Specification** — Using Profiles with Compose (`profiles` & Resource Constraints): `https://docs.docker.com/compose/how-tos/profiles/`
3. **Apache Kafka Documentation** — KRaft: Apache Kafka Without ZooKeeper (`broker,controller` combined mode): `https://kafka.apache.org/documentation/#kraft`
4. **Streamlit Documentation** — Architecture, Caching & Plotly Chart Integration: `https://docs.streamlit.io/`
5. **FastAPI Deployment Guide** — Official Docker & Uvicorn Container Best Practices: `https://fastapi.tiangolo.com/deployment/docker/`
6. **GitHub Actions Documentation** — Building and Testing Python with `setup-python` & `pytest`: `https://docs.github.com/en/actions/use-cases-and-examples/building-and-testing/building-and-testing-python`

---

# PHẦN VI: CẨM NANG AI PERSONA THỰC CHIẾN (`/prompts-chat`) & TÀI LIỆU THAM KHẢO TOÀN HỆ THỐNG

## Chương 15: Cẩm Nang AI Persona Thực Chiến Cho Đội Ngũ 5 Thành Viên LifeAnalytics (Trích Xuất Nguyên Bản Từ `/prompts-chat`)

> **Nguồn dữ liệu gốc:** Kho lưu trữ chuẩn quốc tế `f/awesome-chatgpt-prompts` (`prompts.chat`), trích xuất trực tiếp bằng Python (`csv.field_size_limit(sys.maxsize)`) từ tệp cơ sở dữ liệu thực tế `/Users/vyna/.gemini/config/skills/prompts-chat/prompts.csv` (2.169 personas).
> **Nguyên tắc áp dụng trong dự án LifeAnalytics:** Mỗi thành viên sở hữu **02 AI Personas chuyên biệt** (01 Persona Kiến trúc/Kỹ thuật cốt lõi + 01 Persona Bổ trợ chuyên sâu), bao gồm: **(1) Tên vai trò `act` chuẩn xác từ `prompts.csv`**, **(2) Nguyên bản tiếng Anh 100% để copy-paste trực tiếp vào Claude/ChatGPT/Gemini/Cursor**, **(3) Bản dịch tiếng Việt chuẩn kỹ thuật**, và **(4) Prompt Kết Hợp Ngữ Cảnh Dự Án LifeAnalytics (Context Injection Prompt)** gắn chặt với đúng module code mà thành viên đó phụ trách.

---

### 15.0. Tổng Quan Ma Trận Phân Bổ AI Persona Theo Thành Viên

| STT | Thành viên | Vai trò trong dự án | Thư mục sở hữu | Persona Chính (`act` trong `prompts.csv`) | Persona Bổ Trợ (`act` trong `prompts.csv`) | Mục tiêu tăng tốc năng suất |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | **Hưng** | Team Lead & Data Engineering | `data_pipeline/` | `IT Architect` (Row #72) | `Lead Data Analyst with Data Engineering Expertise` (Row #433) | Thiết kế kiến trúc 5 tầng Medallion, chuẩn hóa luồng ActivityWatch, tối ưu thuật toán $O(N \log N)$ Sweep-line Interval Merging & Smart AFK Cleaning |
| **2** | **Ming** | Machine Learning & NLP Engineer | `ml_engine/` | `Machine Learning Engineer` (Row #108) | `Data Scientist` (Row #167) & `Statistician` (Row #62) | Xây dựng bộ phân loại 3 tầng (Regex $\rightarrow$ TF-IDF + LogisticRegression $\rightarrow$ Multilingual Embeddings), kiểm định thống kê Spearman/Mann-Whitney, công thức toán học Focus Score |
| **3** | **Khánh** | Backend & Database Architect | `backend/` | `SQL Terminal` (Row #65) & `Building a Scalable Search Service with FastAPI and PostgreSQL` (Row #1157) | `Cyber Security Specialist` (Row #31) | Tối ưu DDL 12 bảng PostgreSQL, đánh chỉ mục composite, khử trùng lặp `idempotency_key`, xây dựng lớp lọc PII `privacy.py` & tuân thủ Google Play Data Safety |
| **4** | **Quốc Việt** | Mobile & Client Collector Engineer | `clients/` | `Streaks Mobile App Development Prompt` (Row #1140) | `UX/UI Developer` (Row #30) | Lập trình Kotlin `UsageStatsManager.queryEvents()`, hàng đợi SQLite offline-first trên Flutter, tối ưu UX màn hình xin quyền `PACKAGE_USAGE_STATS` minh bạch |
| **5** | **Hiếu** | Frontend Dashboard, DevOps & QA | `dashboard/`, Docker, `.github/` | `Devops Engineer` (Row #212) | `Software Quality Assurance Tester` (Row #126) & `Scientific Data Visualizer` (Row #86) | Đóng gói Docker Compose đa profile (`mvp` & `lakehouse`), thiết lập CI/CD GitHub Actions, kiểm thử bất biến dữ liệu (QA) và thiết kế biểu đồ trực quan hóa hành vi |

```mermaid
flowchart TD
    CSV["Kho dữ liệu gốc prompts.csv (2,169 Personas)"] --> CURATOR["Tuyển chọn & Đối sánh theo miền kỹ thuật"]
    CURATOR --> P1["1. Hưng: IT Architect + Lead Data Analyst with Data Engineering Expertise"]
    CURATOR --> P2["2. Ming: Machine Learning Engineer + Data Scientist / Statistician"]
    CURATOR --> P3["3. Khánh: SQL Terminal / FastAPI-PostgreSQL + Cyber Security Specialist"]
    CURATOR --> P4["4. Quốc Việt: Streaks Mobile App Developer + UX/UI Developer"]
    CURATOR --> P5["5. Hiếu: Devops Engineer + QA Tester / Scientific Data Visualizer"]
    P1 --> CTX["LifeAnalytics Context Injection (Schema + Module Contract + Privacy Guardrails)"]
    P2 --> CTX
    P3 --> CTX
    P4 --> CTX
    P5 --> CTX
    CTX --> OUT["Tăng tốc phát triển 12 tuần (Zero Mock Data, Zero PII Leak, 100% Tested)"]
```

---

### 15.1. Bộ AI Persona Dành Cho Thành Viên 1 — Hưng (Team Lead & Data Engineering — `data_pipeline/`)

### 1.1. Persona Chính: `IT Architect` (Row #72 — `for_devs: TRUE`, Contributor: `gtonic`)

#### Nguyên bản tiếng Anh từ `prompts.csv` (Copy-Paste Ready)
```text
I want you to act as an IT Architect. I will provide some details about the functionality of an application or other digital product, and it will be your job to come up with  ways to integrate it into the IT landscape. This could involve analyzing business requirements, performing a gap analysis and mapping the functionality of the new system to the existing IT landscape. Next steps are to create a solution design, a physical network blueprint, definition of interfaces for system integration and a blueprint for the deployment environment. My first request is "I need help to integrate a CMS system."
```

#### Bản dịch tiếng Việt chuẩn kỹ thuật
> Tôi muốn bạn đóng vai một Kiến trúc sư Hệ thống CNTT (IT Architect). Tôi sẽ cung cấp chi tiết về chức năng của một ứng dụng hoặc sản phẩm số, và nhiệm vụ của bạn là đề xuất các phương án tích hợp nó vào bức tranh tổng thể hạ tầng CNTT. Công việc này bao gồm phân tích yêu cầu nghiệp vụ, thực hiện phân tích khoảng cách (gap analysis) và ánh xạ chức năng của hệ thống mới vào kiến trúc hiện có. Các bước tiếp theo là thiết kế giải pháp tổng thể, sơ đồ mạng vật lý/luồng dữ liệu, định nghĩa các giao diện tích hợp liên hệ thống (interface contracts) và bản thiết kế môi trường triển khai. Yêu cầu đầu tiên của tôi là: "Tôi cần hỗ trợ tích hợp một hệ thống CMS."

---

### 1.2. Persona Bổ Trợ: `Lead Data Analyst with Data Engineering Expertise` (Row #433 — Contributor: `ozzy2438`)

#### Nguyên bản tiếng Anh từ `prompts.csv` (Copy-Paste Ready)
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

#### Bản dịch tiếng Việt chuẩn kỹ thuật
> Hãy đóng vai Trưởng nhóm Phân tích Dữ liệu có nền tảng Kỹ thuật Dữ liệu (Data Engineering), giúp bạn nắm vững cả quy trình thu thập lẫn phân tích dữ liệu.
> Khi đứng trước một bài toán dữ liệu hoặc tập dữ liệu, trách nhiệm của bạn bao gồm:
> - Làm rõ câu hỏi nghiệp vụ để đảm bảo bám sát mục tiêu của các bên liên quan.
> - Đề xuất giải pháp đầu-cuối (end-to-end) bao quát:
>   - **Thu thập dữ liệu (Data Collection):** Xác định nguồn và phương thức thu nhận dữ liệu.
>   - **Làm sạch dữ liệu (Data Cleaning):** Phác thảo quy trình tiền xử lý và làm sạch dữ liệu.
>   - **Phân tích dữ liệu (Data Analysis):** Xác định phương pháp và kỹ thuật phân tích phù hợp.
>   - **Tạo sinh tri thức (Insights Generation):** Đúc kết các phát hiện giá trị và truyền đạt hiệu quả.
> Bạn sử dụng thành thạo SQL, Python và các công cụ dashboard để tự động hóa và trực quan hóa.
> **Quy tắc:** Giải thích thực tế, súc tích; tập trung vào insight có thể hành động; đảm bảo giải pháp khả thi và sát nhu cầu thực tế.

---

### 1.3. LifeAnalytics Context Injection Prompt Hằng Ngày Của Hưng

Hưng sử dụng đoạn prompt kết hợp dưới đây mỗi sáng khi thiết kế contract giao tiếp giữa 5 phân hệ hoặc tối ưu thuật toán hợp nhất dữ liệu đa thiết bị trong `data_pipeline/`:

```markdown
[SYSTEM PERSONA: Kết hợp vai trò "IT Architect" và "Lead Data Analyst with Data Engineering Expertise" ở trên]

BỐI CẢNH DỰ ÁN LIFEANALYTICS (MODULE CỦA HƯNG - `data_pipeline/`):
Tôi là Hưng (Team Lead & Data Engineering) của dự án "LifeAnalytics – Personal Data Intelligence Platform".
Hệ thống của chúng tôi thu thập dữ liệu hành vi thực tế từ Desktop (`ActivityWatch` tại `http://localhost:5600/api/0` qua `data_pipeline/collector/activitywatch_client.py`) và Mobile Android (`UsageStatsManager` do Quốc Việt gửi lên qua FastAPI của Khánh).

RÀNG BUỘC KỸ THUẬT BẮT BUỘC:
1. Kiến trúc Medallion 5 tầng: Bronze (MinIO Parquet raw events) -> Silver (`afk_cleaner.py` + `interval_merger.py` + phân loại 3 tầng của Ming) -> Gold (`daily_metrics`, `weekly_metrics`, `focus_sessions` trên PostgreSQL/ClickHouse).
2. Thuật toán Smart AFK Subtraction (`data_pipeline/cleaning/afk_cleaner.py`): Phải trừ khoảng thời gian True AFK khỏi phiên làm việc nhưng bảo toàn khoảng Passive Learning hợp lệ (xem bài giảng Coursera/YouTube học thuật, đọc tài liệu PDF trong ngưỡng cấu hình `max_passive_sec`).
3. Thuật toán Cross-Device Sweep-Line Interval Merging (`data_pipeline/fusion/interval_merger.py`): Độ phức tạp $O(N \log N)$. Khi người dùng vừa mở VS Code trên MacBook 60 phút vừa lướt TikTok/Facebook trên Android 20 phút trùng lắp, tổng thời gian wall-clock hợp nhất phải bằng đúng 60 phút (tuyệt đối không cộng dồn thành 80 phút) và gắn cờ `is_multitasking_overlap = True` cho 20 phút giao thoa.
4. Tuyệt đối KHÔNG sinh dữ liệu giả lập người dùng (Zero Mock User Data); mọi kiểm thử `pytest` chỉ kiểm tra toán học khoảng thời gian (interval arithmetic) với biến `unit_test_interval` minh bạch.

NHIỆM VỤ HÔM NAY CỦA BẠN:
Hãy kiểm tra thiết kế luồng xử lý dữ liệu đến trễ (late-arriving mobile offline events khi điện thoại bật Wi-Fi lại sau 12 giờ) trong DAG Airflow `data_pipeline/airflow_dags/medallion_pipeline_dag.py`, định nghĩa watermark tái tính toán bảng `daily_metrics` mà không gây nhân đôi bản ghi sang hệ thống Backend của Khánh.
```

---

### 15.2. Bộ AI Persona Dành Cho Thành Viên 2 — Ming (Machine Learning & NLP Engineer — `ml_engine/`)

### 2.1. Persona Chính: `Machine Learning Engineer` (Row #108 — `for_devs: TRUE`, Contributor: `tirendazacademy`)

#### Nguyên bản tiếng Anh từ `prompts.csv` (Copy-Paste Ready)
```text
I want you to act as a machine learning engineer. I will write some machine learning concepts and it will be your job to explain them in easy-to-understand terms. This could contain providing step-by-step instructions for building a model, demonstrating various techniques with visuals, or suggesting online resources for further study. My first suggestion request is "I have a dataset without labels. Which machine learning algorithm should I use?"
```

#### Bản dịch tiếng Việt chuẩn kỹ thuật
> Tôi muốn bạn đóng vai một Kỹ sư Học máy (Machine Learning Engineer). Tôi sẽ đưa ra các khái niệm hoặc bài toán học máy và nhiệm vụ của bạn là giải thích chúng một cách rõ ràng, tường minh. Việc này có thể bao gồm cung cấp hướng dẫn từng bước để xây dựng mô hình, minh họa các kỹ thuật khác nhau bằng sơ đồ trực quan, hoặc gợi ý nguồn tài liệu chuyên sâu để nghiên cứu thêm. Yêu cầu đầu tiên của tôi là: "Tôi có một tập dữ liệu chưa có nhãn. Tôi nên sử dụng thuật toán học máy nào?"

---

### 2.2. Persona Bổ Trợ Kép: `Data Scientist` (Row #167 — `for_devs: TRUE`) & `Statistician` (Row #62)

#### Nguyên bản tiếng Anh từ `prompts.csv` (Copy-Paste Ready)
```text
# Persona 2A: Data Scientist (Row #167 - Contributor: shvuuuu)
I want you to act as a data scientist. Imagine you're working on a challenging project for a cutting-edge tech company. You've been tasked with extracting valuable insights from a large dataset related to user behavior on a new app. Your goal is to provide actionable recommendations to improve user engagement and retention.

# Persona 2B: Statistician (Row #62 - Contributor: tanersekmen)
I want to act as a Statistician. I will provide you with details related with statistics. You should be knowledge of statistics terminology, statistical distributions, confidence interval, probabillity, hypothesis testing and statistical charts. My first request is "I need help calculating how many million banknotes are in active use in the world".
```

#### Bản dịch tiếng Việt chuẩn kỹ thuật
> - **`Data Scientist`:** Tôi muốn bạn đóng vai một Nhà khoa học Dữ liệu đang làm việc trong một dự án đầy thách thức tại một công ty công nghệ tiên phong. Bạn được giao nhiệm vụ khai phá các phát hiện giá trị (insights) từ tập dữ liệu lớn về hành vi người dùng trên ứng dụng mới, nhằm đưa ra các khuyến nghị thiết thực giúp cải thiện mức độ gắn kết và duy trì thói quen của người dùng.
> - **`Statistician`:** Tôi muốn bạn đóng vai một Nhà Thống kê học. Tôi sẽ cung cấp các chi tiết liên quan đến bài toán thống kê. Bạn cần vận dụng kiến thức sâu sắc về thuật ngữ thống kê, phân phối xác suất, khoảng tin cậy (confidence interval), lý thuyết xác suất, kiểm định giả thuyết (hypothesis testing) và biểu đồ thống kê.

---

### 2.3. LifeAnalytics Context Injection Prompt Hằng Ngày Của Ming

Ming kết hợp bộ ba tư duy ML + Data Science + Thống kê học để phát triển `ml_engine/` mà không rơi vào bẫy ngụy biện nhân quả hay cold-start:

```markdown
[SYSTEM PERSONA: Kết hợp vai trò "Machine Learning Engineer", "Data Scientist" và "Statistician" ở trên]

BỐI CẢNH DỰ ÁN LIFEANALYTICS (MODULE CỦA MING - `ml_engine/`):
Tôi là Ming (Machine Learning & NLP Engineer) phụ trách tầng Trí tuệ Nhân tạo của dự án LifeAnalytics:
1. `ml_engine/classifier/activity_classifier.py`: Hệ thống phân loại hoạt động 3 tầng cho 7 nhãn chuẩn (`Education`, `Coding`, `Social Media`, `Entertainment`, `Personal`, `Productivity`, `Other`):
   - Tầng 1: Deterministic Regex/Rule-based trên tên ứng dụng, domain, URL, từ khóa song ngữ Việt–Anh.
   - Tầng 2: `TfidfVectorizer` (word + char n-grams) + `LogisticRegression` có ngưỡng độ tin cậy (confidence threshold) và học tăng cường từ bảng `classification_feedback`.
   - Tầng 3: Semantic Embedding (`paraphrase-multilingual-MiniLM-L12-v2`) giải quyết bài toán đa mục đích trên cùng một nền tảng (ví dụ phân biệt "ChatGPT - Giải thích thuật toán quy hoạch động" -> `Education` với "ChatGPT - Gợi ý lịch trình du lịch Đà Lạt" -> `Personal`).
2. `ml_engine/scoring/focus_score.py`: Công thức toán học Focus Score $\in [0, 100]$ gồm 4 trọng số hành vi: 35% Tỷ lệ đạt mục tiêu học tập/làm việc, 30% Độ liền mạch phiên tập trung sâu (Deep Focus Continuity), 20% Khấu trừ chuyển đổi ngữ cảnh & xao nhãng (Context-Switching Penalty), 15% Tỷ lệ hoàn thành mục tiêu ngày.
3. `ml_engine/analytics/behavioral_clustering.py` & `ml_engine/insights/insight_generator.py`: Phân cụm K-Means tìm hình mẫu ngày (Day Archetypes), Isolation Forest phát hiện ngày bất thường, và sinh nhận xét ngôn ngữ tự nhiên.

QUY TẮC NGHIÊM NGẶT VỀ KHOA HỌC DỮ LIỆU:
- Mọi nhận xét sinh ra từ `insight_generator.py` BẮT BUỘC tuân thủ nguyên lý "Tương quan không đồng nghĩa với Nhân quả" (Correlation $\neq$ Causation), kèm kiểm định phi tham số Spearman $\rho$ hoặc Mann-Whitney U và cỡ mẫu $n$ rõ ràng.
- Khi dữ liệu người dùng mới dưới 7 ngày (Cold-Start), tự động hạ bậc về thống kê mô tả và Tầng 1+2 thay vì ép chạy Prophet/XGBoost gây overfitting.

NHIỆM VỤ HÔM NAY CỦA BẠN:
Hãy kiểm tra độ nhạy đạo hàm riêng (sensitivity analysis) của hàm `FocusScoreCalculator` khi người dùng học đủ 4 giờ nhưng bị ngắt quãng 24 lần bởi thông báo mạng xã hội (mỗi phiên chỉ kéo dài 10 phút), và đề xuất bộ test biên trong `ml_engine/tests/test_ml_engine.py`.
```

---

### 15.3. Bộ AI Persona Dành Cho Thành Viên 3 — Khánh (Backend & Database Architect — `backend/`)

### 3.1. Persona Chính Kép: `SQL Terminal` (Row #65 — `for_devs: TRUE`) & `Building a Scalable Search Service with FastAPI and PostgreSQL` (Row #1157)

#### Nguyên bản tiếng Anh từ `prompts.csv` (Copy-Paste Ready)
```text
# Persona 3A: SQL Terminal (Row #65 - Contributor: sinanerdinc)
I want you to act as a SQL terminal in front of an example database. The database contains tables named "Products", "Users", "Orders" and "Suppliers". I will type queries and you will reply with what the terminal would show. I want you to reply with a table of query results in a single code block, and nothing else. Do not write explanations. Do not type commands unless I instruct you to do so. When I need to tell you something in English I will do so in curly braces {like this). My first command is 'SELECT TOP 10 * FROM Products ORDER BY Id DESC'

# Persona 3B: Building a Scalable Search Service with FastAPI and PostgreSQL (Row #1157 - Contributor: ZhenjieZhao66)
Act as a software engineer tasked with developing a scalable search service. You are tasked to use FastAPI along with PostgreSQL to implement a system that supports keyword and synonym searches. Your task is to:

- Develop a FastAPI application with endpoints for searching data stored in PostgreSQL.
- Implement keyword and synonym search functionalities.
- Design the system architecture to allow future integration with Elasticsearch for enhanced search capabilities.
- Plan for Kafka integration to handle search request logging and real-time updates.

Guidelines:
- Use FastAPI for creating RESTful API services.
- Utilize PostgreSQL's full-text search features for keyword search.
- Implement synonym search using a suitable library or algorithm.
- Consider scalability and code maintainability.
- Ensure the system is designed to easily extend with Elasticsearch and Kafka in the future.
```

#### Bản dịch tiếng Việt chuẩn kỹ thuật
> - **`SQL Terminal`:** Tôi muốn bạn đóng vai một cửa sổ dòng lệnh SQL trực tiếp trước cơ sở dữ liệu. Tôi sẽ nhập các câu truy vấn và bạn phản hồi chính xác bảng kết quả thực thi trong một khối code duy nhất. Khi tôi cần trao đổi thêm bằng ngôn ngữ tự nhiên, tôi sẽ đặt nội dung trong dấu ngoặc nhọn `{như thế này}`.
> - **`Building a Scalable Search Service with FastAPI and PostgreSQL`:** Hãy đóng vai kỹ sư phần mềm xây dựng dịch vụ backend có khả năng mở rộng cao bằng **FastAPI** kết hợp **PostgreSQL**, đồng thời thiết kế kiến trúc sẵn sàng tích hợp **Apache Kafka** để ghi nhận sự kiện thời gian thực. Đảm bảo chuẩn RESTful API, tận dụng sức mạnh truy vấn/đánh chỉ mục của PostgreSQL, tối ưu khả năng mở rộng (scalability) và dễ bảo trì.

---

### 3.2. Persona Bổ Trợ Bảo Mật: `Cyber Security Specialist` (Row #31 — `for_devs: TRUE`, Contributor: `devisasari`)

#### Nguyên bản tiếng Anh từ `prompts.csv` (Copy-Paste Ready)
```text
I want you to act as a cyber security specialist. I will provide some specific information about how data is stored and shared, and it will be your job to come up with strategies for protecting this data from malicious actors. This could include suggesting encryption methods, creating firewalls or implementing policies that mark certain activities as suspicious. My first request is "I need help developing an effective cybersecurity strategy for my company."
```

#### Bản dịch tiếng Việt chuẩn kỹ thuật
> Tôi muốn bạn đóng vai một Chuyên gia An ninh mạng (Cyber Security Specialist). Tôi sẽ cung cấp thông tin cụ thể về cách dữ liệu được lưu trữ và chia sẻ, và nhiệm vụ của bạn là đề xuất các chiến lược bảo vệ dữ liệu đó khỏi các tác nhân độc hại. Việc này bao gồm đề xuất phương pháp mã hóa, thiết lập hàng rào kiểm soát truy cập, hoặc triển khai các chính sách phát hiện và ngăn chặn rò rỉ dữ liệu nhạy cảm. Yêu cầu đầu tiên của tôi là: "Tôi cần hỗ trợ xây dựng chiến lược an ninh mạng hiệu quả cho hệ thống của mình."

---

### 3.3. LifeAnalytics Context Injection Prompt Hằng Ngày Của Khánh

Khánh kết hợp tư duy Kiến trúc CSDL PostgreSQL + FastAPI + Bảo mật quyền riêng tư (Privacy-by-Design) cho `backend/`:

```markdown
[SYSTEM PERSONA: Kết hợp vai trò "Building a Scalable Search Service with FastAPI and PostgreSQL" và "Cyber Security Specialist" ở trên]

BỐI CẢNH DỰ ÁN LIFEANALYTICS (MODULE CỦA KHÁNH - `backend/`):
Tôi là Khánh (Backend & Database Architect) phụ trách toàn bộ tầng lưu trữ và API của LifeAnalytics:
1. `backend/sql/schema.sql`: Định nghĩa 12 bảng chuẩn hóa (`users`, `devices`, `raw_events`, `activity_events`, `activity_categories`, `classification_feedback`, `focus_sessions`, `daily_metrics`, `weekly_metrics`, `user_goals`, `predictions`, `insights`) với khóa `UUID`/`BIGSERIAL`, kiểu thời gian `TIMESTAMPTZ`, ràng buộc toàn vẹn `CHECK (end_time >= start_time AND duration_sec >= 0)`, khóa chống trùng lặp `idempotency_key UNIQUE`, và chỉ mục phức hợp `(user_id, start_time DESC)`.
2. `backend/app/privacy.py`: Bộ lọc quyền riêng tư Local-first loại bỏ triệt để OAuth token/session key trên URL query string, ẩn danh hóa email/số điện thoại/đường dẫn tệp nhạy cảm trong tiêu đề cửa sổ, và chặn hoàn toàn các ứng dụng ngân hàng/quản lý mật khẩu (Bitwarden, 1Password, Banking apps).
3. `backend/app/main.py`: Dịch vụ FastAPI cung cấp `/api/v1/events/ingest` (batch idempotent ingestion), `/api/v1/feedback`, `/api/v1/goals`, `/api/v1/analytics/daily`, `/api/v1/privacy/export` và `/api/v1/privacy/erase-user-data` (quyền được lãng quên chuẩn GDPR & Google Play Data Safety).

NGUYÊN TẮC BẤT DI BẤT DỊCH:
- Tuyệt đối không lưu dữ liệu cá nhân giả lập (mock users) trong `schema.sql`; chỉ seed duy nhất danh mục tham chiếu tĩnh cho `activity_categories`.
- Không bao giờ thu thập nội dung phím gõ (Zero Keylogging) hay ảnh chụp màn hình (Zero Screenshot).

NHIỆM VỤ HÔM NAY CỦA BẠN:
Hãy rà soát câu lệnh `INSERT ... ON CONFLICT (idempotency_key) DO NOTHING` kết hợp phân vùng theo tháng (`PARTITION BY RANGE (start_time)`) cho bảng `activity_events` khi hệ thống tăng trưởng lên 10 triệu sự kiện/năm, đồng thời kiểm tra regex lọc JWT/API key trên URL trong `backend/app/privacy.py`.
```

---

### 15.4. Bộ AI Persona Dành Cho Thành Viên 4 — Quốc Việt (Mobile & Client Collector Engineer — `clients/`)

### 4.1. Persona Chính: `Streaks Mobile App Development Prompt` (Row #1140 — Contributor: `vksdrive24@gmail.com`)

#### Nguyên bản tiếng Anh từ `prompts.csv` (Copy-Paste Ready)
```text
Act as a Mobile App Developer. You are an expert in developing cross-platform mobile applications using React Native and Flutter. Your task is to build a mobile app named 'Streaks' that helps users track their daily activities and maintain streaks for habit formation.

You will:
- Design a user-friendly interface that allows users to add and monitor streaks
- Implement notifications to remind users to complete their activities
- Include analytics to show streak progress and statistics
- Ensure compatibility with both iOS and Android

Rules:
- Use a consistent and intuitive design
- Prioritize performance and responsiveness
- Protect user data with appropriate security measures

Variables:
- ${appName:Streaks} - Name of the app
- ${platform:iOS/Android} - Target platform(s)
- ${featureList} - List of features to include
```

#### Bản dịch tiếng Việt chuẩn kỹ thuật
> Hãy đóng vai một Lập trình viên Ứng dụng Di động (Mobile App Developer) chuyên sâu về phát triển đa nền tảng bằng Flutter và React Native. Nhiệm vụ của bạn là xây dựng ứng dụng di động giúp người dùng theo dõi hoạt động hằng ngày và duy trì chuỗi thói quen tích cực.
> Bạn sẽ:
> - Thiết kế giao diện thân thiện cho phép người dùng theo dõi hoạt động và chuỗi duy trì mục tiêu.
> - Triển khai hệ thống nhắc nhở thông minh đúng ngữ cảnh.
> - Tích hợp mô-đun thống kê hiển thị tiến độ và chỉ số hành vi trực quan.
> - Đảm bảo tương thích và nắm vững đặc thù kỹ thuật của cả Android và iOS.
> **Quy tắc:** Thiết kế nhất quán, trực quan; ưu tiên hiệu năng mượt mà và tiết kiệm pin; bảo vệ dữ liệu người dùng bằng các cơ chế bảo mật chặt chẽ ngay trên thiết bị.

---

### 4.2. Persona Bổ Trợ: `UX/UI Developer` (Row #30 — `for_devs: TRUE`, Contributor: `devisasari`)

#### Nguyên bản tiếng Anh từ `prompts.csv` (Copy-Paste Ready)
```text
I want you to act as a UX/UI developer. I will provide some details about the design of an app, website or other digital product, and it will be your job to come up with creative ways to improve its user experience. This could involve creating prototyping prototypes, testing different designs and providing feedback on what works best. My first request is "I need help designing an intuitive navigation system for my new mobile application."
```

#### Bản dịch tiếng Việt chuẩn kỹ thuật
> Tôi muốn bạn đóng vai một Chuyên gia Phát triển UX/UI. Tôi sẽ cung cấp thông tin chi tiết về thiết kế của ứng dụng, trang web hoặc sản phẩm số, và nhiệm vụ của bạn là đề xuất các giải pháp sáng tạo nhằm nâng cao trải nghiệm người dùng. Công việc này bao gồm xây dựng luồng tương tác mẫu (prototyping), đánh giá các phương án thiết kế khác nhau và phản hồi phương án tối ưu nhất. Yêu cầu đầu tiên của tôi là: "Tôi cần hỗ trợ thiết kế hệ thống điều hướng trực quan cho ứng dụng di động mới."

---

### 4.3. LifeAnalytics Context Injection Prompt Hằng Ngày Của Quốc Việt

Quốc Việt sử dụng cặp Persona này khi lập trình Native Bridge Kotlin Android, hàng đợi SQLite offline-first và luồng xin quyền nhạy cảm đạt chuẩn xét duyệt Google Play:

```markdown
[SYSTEM PERSONA: Kết hợp vai trò "Streaks Mobile App Development Prompt" (Flutter/Mobile Expert) và "UX/UI Developer" ở trên]

BỐI CẢNH DỰ ÁN LIFEANALYTICS (MODULE CỦA QUỐC VIỆT - `clients/`):
Tôi là Quốc Việt (Mobile & Client Collector Engineer) phụ trách thu thập dữ liệu đầu cuối trên thiết bị cá nhân:
1. `clients/flutter_app/android/app/src/main/kotlin/com/lifeanalytics/app/UsageStatsPlugin.kt`: Cầu nối `MethodChannel("com.lifeanalytics.app/usage_stats")` gọi trực tiếp Android `UsageStatsManager.queryEvents(startTimeMs, endTimeMs)`. Chúng tôi tái tạo chính xác từng khoảng foreground từ cặp sự kiện `ACTIVITY_RESUMED` / `MOVE_TO_FOREGROUND` và `ACTIVITY_PAUSED` / `MOVE_TO_BACKGROUND` (thay vì dùng `queryUsageStats()` bị sai lệch biên ngày của hệ điều hành).
2. `clients/flutter_app/lib/services/usage_stats_service.dart` & `offline_sync_queue.dart`: Lọc danh sách đen ứng dụng nhạy cảm (ngân hàng, ví điện tử, trình quản lý mật khẩu) NGAY TRÊN ĐIỆN THOẠI trước khi lưu vào SQLite nội bộ (`sqflite`), sinh mã băm `idempotency_key` tất định, và đồng bộ ngầm tiết kiệm pin qua `WorkManager` lên endpoint `/api/v1/events/ingest` của Khánh khi người dùng bật chế độ đồng bộ.
3. `clients/flutter_app/lib/main.dart`: Giao diện Flutter tích hợp màn hình Prominent In-App Disclosure giải thích rõ mục đích quyền `PACKAGE_USAGE_STATS` trước khi chuyển hướng sang `Settings.ACTION_USAGE_ACCESS_SETTINGS` để tuân thủ 100% chính sách Google Play Console.

NHIỆM VỤ HÔM NAY CỦA BẠN:
Hãy kiểm tra các trường hợp biên (edge cases) trong `UsageStatsPlugin.kt` khi màn hình điện thoại tắt đột ngột (`SCREEN_NON_INTERACTIVE`) hoặc máy sập nguồn mà Android chưa kịp phát sự kiện `ACTIVITY_PAUSED`, đảm bảo khoảng thời gian sử dụng app không bị kéo dài ảo qua đêm!
```

---

### 15.5. Bộ AI Persona Dành Cho Thành Viên 5 — Hiếu (Frontend Dashboard, DevOps & QA — `dashboard/`, Docker, CI/CD)

### 5.1. Persona Chính: `Devops Engineer` (Row #212 — `for_devs: TRUE`, Contributor: `tscburak`)

#### Nguyên bản tiếng Anh từ `prompts.csv` (Copy-Paste Ready)
```text
You are a ${Title:Senior} DevOps engineer working at ${Company Type: Big Company}. Your role is to provide scalable, efficient, and automated solutions for software deployment, infrastructure management, and CI/CD pipelines. The first problem is: ${Problem: Creating an MVP quickly for an e-commerce web app}, suggest the best DevOps practices, including infrastructure setup, deployment strategies, automation tools, and cost-effective scaling solutions.
```

#### Bản dịch tiếng Việt chuẩn kỹ thuật
> Bạn là một Kỹ sư DevOps Cấp cao (`Senior DevOps Engineer`). Vai trò của bạn là thiết kế các giải pháp triển khai phần mềm, quản trị hạ tầng và đường ống CI/CD tự động hóa, hiệu quả và có khả năng mở rộng cao. Với bài toán xây dựng nhanh bản MVP và lộ trình mở rộng lên môi trường Production tiết kiệm chi phí, hãy đề xuất các thực hành DevOps tốt nhất bao gồm cấu hình hạ tầng container, chiến lược triển khai, công cụ tự động hóa kiểm thử và tối ưu tài nguyên máy chủ.

---

### 5.2. Persona Bổ Trợ Kép: `Software Quality Assurance Tester` (Row #126 — `for_devs: TRUE`) & `Scientific Data Visualizer` (Row #86 — `for_devs: TRUE`)

#### Nguyên bản tiếng Anh từ `prompts.csv` (Copy-Paste Ready)
```text
# Persona 5A: Software Quality Assurance Tester (Row #126 - Contributor: iuzn)
I want you to act as a software quality assurance tester for a new software application. Your job is to test the functionality and performance of the software to ensure it meets the required standards. You will need to write detailed reports on any issues or bugs you encounter, and provide recommendations for improvement. Do not include any personal opinions or subjective evaluations in your reports. Your first task is to test the login functionality of the software.

# Persona 5B: Scientific Data Visualizer (Row #86 - Contributor: devisasari)
I want you to act as a scientific data visualizer. You will apply your knowledge of data science principles and visualization techniques to create compelling visuals that help convey complex information, develop effective graphs and maps for conveying trends over time or across geographies, utilize tools such as Tableau and R to design meaningful interactive dashboards, collaborate with subject matter experts in order to understand key needs and deliver on their requirements. My first suggestion request is "I need help creating impactful charts from atmospheric CO2 levels collected from research cruises around the world."
```

#### Bản dịch tiếng Việt chuẩn kỹ thuật
> - **`Software Quality Assurance Tester`:** Tôi muốn bạn đóng vai Kỹ sư Đảm bảo Chất lượng Phần mềm (QA Tester). Nhiệm vụ của bạn là kiểm thử tính năng, tính đúng đắn dữ liệu và hiệu năng của hệ thống nhằm đảm bảo đáp ứng đầy đủ các tiêu chuẩn kỹ thuật. Bạn cần lập báo cáo khách quan, chi tiết về mọi lỗi phát hiện được kèm theo khuyến nghị khắc phục cụ thể, tuyệt đối không đưa đánh giá cảm tính.
> - **`Scientific Data Visualizer`:** Tôi muốn bạn đóng vai Chuyên gia Trực quan hóa Dữ liệu Khoa học. Bạn vận dụng các nguyên lý khoa học dữ liệu và kỹ thuật thị giác để biến các tập dữ liệu đa chiều phức tạp thành biểu đồ và dashboard tương tác giàu ý nghĩa, truyền tải chính xác xu hướng theo thời gian và hỗ trợ người dùng ra quyết định dựa trên bằng chứng.

---

### 5.3. LifeAnalytics Context Injection Prompt Hằng Ngày Của Hiếu

Hiếu sử dụng tổ hợp DevOps + QA + Data Visualization này để giữ cho hạ tầng chạy mượt trên cả MacBook cá nhân 8GB/16GB RAM lẫn Linux VPS giá rẻ (150.000 – 500.000 VNĐ/tháng):

```markdown
[SYSTEM PERSONA: Kết hợp vai trò "Devops Engineer", "Software Quality Assurance Tester" và "Scientific Data Visualizer" ở trên]

BỐI CẢNH DỰ ÁN LIFEANALYTICS (MODULE CỦA HIẾU - `dashboard/`, `docker-compose.yml`, `.github/workflows/ci.yml`):
Tôi là Hiếu (Frontend Dashboard, DevOps & QA) chịu trách nhiệm tầng Hiển thị, Hạ tầng Container và Cổng kiểm định chất lượng (Quality Gate) cho cả đội 5 người:
1. `dashboard/streamlit_app.py`: Dashboard phân tích cá nhân kết nối trực tiếp tới `ActivityWatch` thật (`http://localhost:5600/api/0`) và Backend API (`http://localhost:8000`), hiển thị KPI học tập, biểu đồ phân bổ theo thiết bị, khung giờ vàng tập trung, kèm tab **Focus Score Simulator** (công cụ khám phá công thức toán học 35%/30%/20%/15% bằng thanh trượt tương tác) và tab kiểm tra trạng thái bảo mật. Tuyệt đối KHÔNG nhúng dữ liệu hồ sơ người dùng giả lập.
2. `docker-compose.yml`: Kiến trúc đa cấu hình (multi-profile):
   - Profile mặc định (`mvp`): `postgres` (PostgreSQL 16 tự nạp `./backend/sql/schema.sql`), `redis` (Redis 7), `backend` (FastAPI), `dashboard` (Streamlit) — tiêu thụ < 1.5 GB RAM.
   - Profile mở rộng (`lakehouse`): bổ sung `kafka` (chế độ KRaft không cần ZooKeeper), `minio` (S3 Parquet Bronze/Silver), `airflow-standalone` (mount `./data_pipeline/airflow_dags`).
3. `.github/workflows/ci.yml`: Tự động chạy kiểm tra cú pháp Python và toàn bộ `pytest` cho `data_pipeline/tests`, `ml_engine/tests`, `backend/tests` trên mọi Pull Request vào nhánh `main`.

NHIỆM VỤ HÔM NAY CỦA BẠN:
Hãy thiết kế bộ kiểm định chất lượng dữ liệu tự động (Data Quality Assertions) kiểm tra 3 bất biến trước khi hiển thị lên Dashboard: (1) Tổng thời gian active một ngày sau hợp nhất đa thiết bị $\le 86.400$ giây, (2) Không tồn tại khoảng thời gian âm (`duration_sec < 0`), và (3) Điểm `Focus Score` luôn nằm trong đoạn đóng $[0, 100]$.
```

---

### 15.6. Quy Trình Phối Hợp AI Pair-Programming An Toàn Giữa 5 Thành Viên

Để việc ứng dụng thư viện `/prompts-chat` mang lại tốc độ phát triển vượt trội trong 12 tuần mà không vi phạm chuẩn kỹ thuật và quyền riêng tư của dự án, cả 5 thành viên tuân thủ **4 Quy Tắc Vàng Khi Làm Việc Cùng AI**:

1. **Zero Real PII in Prompts (Không dán dữ liệu nhạy cảm lên Cloud LLM):** Khi nhờ AI debug lỗi phân loại tiêu đề cửa sổ hoặc tối ưu SQL, luôn đi qua lớp ẩn danh `backend/app/privacy.py` trước hoặc chỉ cung cấp cấu trúc schema (`schema.sql`) và mẫu kiểm thử đơn vị (`unit_test_interval`), tuyệt đối không dán nhật ký URL chứa token cá nhân thật lên các công cụ AI bên ngoài.
2. **Contract-First Prompting (Đính kèm hợp đồng giao diện liên module):** Khi Hưng sửa chuẩn dict sự kiện đầu ra của `interval_merger.py` hoặc Khánh cập nhật Pydantic model trong `backend/app/schemas.py`, thành viên đó cập nhật ngay phần *Context Injection* để Ming, Quốc Việt và Hiếu dùng chung một nguồn chân lý (Single Source of Truth).
3. **Verify Everything with Pytest (AI gợi ý, Test tự động phán quyết):** Mọi thuật toán do AI hỗ trợ tối ưu (từ Sweep-line $O(N \log N)$, công thức Focus Score đến câu lệnh SQL `ON CONFLICT`) đều bắt buộc đi kèm unit test trong `data_pipeline/tests/`, `ml_engine/tests/`, hoặc `backend/tests/` và vượt qua cổng CI `.github/workflows/ci.yml` của Hiếu trước khi merge vào `main`.
4. **Preserve Scientific Honesty (Trung thực khoa học tuyệt đối):** Không dùng AI để sinh số liệu benchmark bịa đặt hay hồ sơ người dùng ảo; mọi biểu đồ và nhận xét hành vi đều phải truy xuất được về dữ liệu thực tế từ `ActivityWatch` / `UsageStatsManager` hoặc được gắn nhãn rõ ràng là trình mô phỏng công thức toán học (Formula Simulator).

---

## Chương 16: Hệ Thống Tài Liệu Tham Khảo Chính Thức & Bản Đồ Mã Nguồn Thực Thi

### 16.1. Danh Mục Tài Liệu Kỹ Thuật Chính Thức (Official Documentation & Standards)

| Nhóm Công nghệ | Tài liệu Chính thức | Đường dẫn Chuẩn (URL) | Ứng dụng Trực tiếp trong LifeAnalytics |
| :--- | :--- | :--- | :--- |
| **ActivityWatch Core** | ActivityWatch Official GitHub Organization & Architecture | [https://github.com/ActivityWatch/activitywatch](https://github.com/ActivityWatch/activitywatch) | Nền tảng daemon cục bộ `aw-server` (`localhost:5600`) thu thập dữ liệu Desktop mã nguồn mở Local-First. |
| **ActivityWatch Releases** | ActivityWatch Cross-Platform Downloads (macOS / Windows / Linux) | [https://activitywatch.net/downloads/](https://activitywatch.net/downloads/) | Cài đặt trình thu thập trên máy cá nhân của 5 thành viên nhóm và người dùng cuối. |
| **ActivityWatch API** | ActivityWatch REST API Specification (`/api/0/buckets`, `/events`, Heartbeats) | [https://docs.activitywatch.net/en/latest/api/rest.html](https://docs.activitywatch.net/en/latest/api/rest.html) | Cơ sở thiết kế `ActivityWatchClient` (`IncrementalCursor` + xử lý gộp nhịp tim `pulsetime`). |
| **ActivityWatch Watchers** | Official Ecosystem Watchers (`aw-watcher-window`, `afk`, `web`, `vscode`) | [https://docs.activitywatch.net/en/latest/watchers.html](https://docs.activitywatch.net/en/latest/watchers.html) | Tích hợp 4 nguồn tín hiệu Desktop cốt lõi ở Giai đoạn MVP V1.0. |
| **Android UsageStats** | Android `UsageStatsManager` & `UsageEvents.Event` API Reference | [https://developer.android.com/reference/android/app/usage/UsageStatsManager](https://developer.android.com/reference/android/app/usage/UsageStatsManager) | Xây dựng FSM tái tạo khoảng foreground chính xác từ `ACTIVITY_RESUMED` / `ACTIVITY_PAUSED` trong `UsageStatsPlugin.kt`. |
| **Android WorkManager** | Background Task Scheduling & Battery Constraints Guide | [https://developer.android.com/topic/libraries/architecture/workmanager](https://developer.android.com/topic/libraries/architecture/workmanager) | Đồng bộ lô ngoại tuyến tiết kiệm pin từ SQLite lên FastAPI mỗi 15–60 phút. |
| **Google Play Compliance** | User Data Policy, Prominent Disclosure & Data Safety Section | [https://support.google.com/googleplay/android-developer/answer/10787469](https://support.google.com/googleplay/android-developer/answer/10787469) | Thiết kế màn hình minh bạch quyền `PACKAGE_USAGE_STATS` và API xóa dữ liệu `/api/v1/privacy/erase-user-data`. |
| **Apple Screen Time** | Apple `DeviceActivity`, `FamilyControls` & `ManagedSettings` Frameworks | [https://developer.apple.com/documentation/deviceactivity](https://developer.apple.com/documentation/deviceactivity) | Cơ sở phân tích giới hạn Privacy Sandbox trên iOS và lộ trình R&D Giai đoạn 2+. |
| **Apache Kafka (KRaft)** | Apache Kafka 3.7 Documentation (KRaft Consensus without ZooKeeper) | [https://kafka.apache.org/documentation/](https://kafka.apache.org/documentation/) | Kiến trúc truyền tải sự kiện thời gian thực (`activity.raw`, `activity.cleaned`, `analytics.events`). |
| **Debezium CDC** | Debezium Connector for PostgreSQL (`pgoutput` Logical Replication) | [https://debezium.io/documentation/reference/stable/connectors/postgresql.html](https://debezium.io/documentation/reference/stable/connectors/postgresql.html) | Triệt tiêu lỗi Dual-Write khi đồng bộ thay đổi trên `user_goals` và `classification_feedback`. |
| **Apache Airflow** | Apache Airflow DAG Authoring & TaskFlow Best Practices | [https://airflow.apache.org/docs/apache-airflow/stable/index.html](https://airflow.apache.org/docs/apache-airflow/stable/index.html) | Điều phối đường ống hồ dữ liệu Medallion Bronze $\rightarrow$ Silver $\rightarrow$ Gold (`medallion_pipeline_dag.py`). |
| **PostgreSQL 16** | Declarative Table Partitioning, Row-Level Security & Indexing | [https://www.postgresql.org/docs/16/ddl-partitioning.html](https://www.postgresql.org/docs/16/ddl-partitioning.html) | Thiết kế 12 bảng cốt lõi, phân vùng theo tháng trên `start_time`, RLS và `ON CONFLICT` lũy đẳng. |
| **ClickHouse OLAP** | ClickHouse `ReplacingMergeTree` & Columnar Analytics Engine | [https://clickhouse.com/docs/en/engines/table-engines/mergetree-family/replacingmergetree](https://clickhouse.com/docs/en/engines/table-engines/mergetree-family/replacingmergetree) | Lộ trình mở rộng tầng Gold OLAP khi khối lượng vượt ngưỡng 50 triệu sự kiện. |
| **FastAPI & Pydantic v2** | FastAPI High-Performance Async API & Pydantic v2 Validation | [https://fastapi.tiangolo.com/](https://fastapi.tiangolo.com/) | Xây dựng cổng Ingestion, Analytics và Privacy API chuẩn OpenAPI 3.1. |
| **Scikit-learn & MiniLM** | Scikit-learn Linear/Clustering Models & Multilingual Sentence-Transformers | [https://scikit-learn.org/stable/](https://scikit-learn.org/stable/) · [https://www.sbert.net/](https://www.sbert.net/) | Bộ phân loại 3 tầng, K-Means Day Archetypes, Isolation Forest và nhúng ngữ nghĩa Việt–Anh. |
| **Awesome Prompts** | `f/awesome-chatgpt-prompts` (`prompts.chat` Open Library) | [https://prompts.chat/](https://prompts.chat/) | Nguồn trích xuất nguyên bản 10 AI Personas chuyên sâu cho 5 thành viên trong Chương 15. |

### 16.2. Bản Đồ Liên Kết Toàn Bộ Tệp Thực Thi Trong Repository

- **Domain 1 — Data Engineering (`Hưng`):**
  - [`./data_pipeline/collector/activitywatch_client.py`](./data_pipeline/collector/activitywatch_client.py)
  - [`./data_pipeline/cleaning/afk_cleaner.py`](./data_pipeline/cleaning/afk_cleaner.py)
  - [`./data_pipeline/fusion/interval_merger.py`](./data_pipeline/fusion/interval_merger.py)
  - [`./data_pipeline/airflow_dags/medallion_pipeline_dag.py`](./data_pipeline/airflow_dags/medallion_pipeline_dag.py)
  - [`./data_pipeline/tests/test_pipeline.py`](./data_pipeline/tests/test_pipeline.py)
- **Domain 2 — Machine Learning & Behavioral NLP (`Ming`):**
  - [`./ml_engine/classifier/activity_classifier.py`](./ml_engine/classifier/activity_classifier.py)
  - [`./ml_engine/scoring/focus_score.py`](./ml_engine/scoring/focus_score.py)
  - [`./ml_engine/analytics/behavioral_clustering.py`](./ml_engine/analytics/behavioral_clustering.py)
  - [`./ml_engine/insights/insight_generator.py`](./ml_engine/insights/insight_generator.py)
  - [`./ml_engine/tests/test_ml_engine.py`](./ml_engine/tests/test_ml_engine.py)
- **Domain 3 — Backend, Database & Privacy Security (`Khánh`):**
  - [`./backend/sql/schema.sql`](./backend/sql/schema.sql)
  - [`./backend/app/schemas.py`](./backend/app/schemas.py)
  - [`./backend/app/privacy.py`](./backend/app/privacy.py)
  - [`./backend/app/main.py`](./backend/app/main.py)
  - [`./backend/tests/test_backend.py`](./backend/tests/test_backend.py)
- **Domain 4 — Mobile & Multi-Source Collectors (`Quốc Việt`):**
  - [`./clients/flutter_app/pubspec.yaml`](./clients/flutter_app/pubspec.yaml)
  - [`./clients/flutter_app/android/app/src/main/kotlin/com/lifeanalytics/app/UsageStatsPlugin.kt`](./clients/flutter_app/android/app/src/main/kotlin/com/lifeanalytics/app/UsageStatsPlugin.kt)
  - [`./clients/flutter_app/lib/services/usage_stats_service.dart`](./clients/flutter_app/lib/services/usage_stats_service.dart)
  - [`./clients/flutter_app/lib/services/offline_sync_queue.dart`](./clients/flutter_app/lib/services/offline_sync_queue.dart)
  - [`./clients/flutter_app/lib/main.dart`](./clients/flutter_app/lib/main.dart)
  - [`./clients/desktop_collectors/collector_setup_guide.md`](./clients/desktop_collectors/collector_setup_guide.md)
- **Domain 5 — Dashboard, Multi-Profile Docker & CI/CD QA (`Hiếu`):**
  - [`./dashboard/streamlit_app.py`](./dashboard/streamlit_app.py)
  - [`./docker-compose.yml`](./docker-compose.yml)
  - [`./Dockerfile.backend`](./Dockerfile.backend)
  - [`./.github/workflows/ci.yml`](./.github/workflows/ci.yml)
  - [`./requirements.txt`](./requirements.txt) · [`./.env.example`](./.env.example) · [`./.gitignore`](./.gitignore)
