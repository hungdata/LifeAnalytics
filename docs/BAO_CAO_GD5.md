# Báo cáo Giai đoạn 5 — Trực quan hóa Hành vi, Mô hình Nhịp độ Cá nhân & Đánh giá Thực nghiệm (`LifeAnalytics`)

**Người phụ trách:** Hiếu (`hieutruong123az-spec`)  
**Phạm vi chính:** `ml_engine/analytics/behavioral_analytics.py`, `backend/app/main.py`, `dashboard/streamlit_app.py`, `evaluation/stage5_benchmark.py`, `ml_engine/tests/test_stage5_analytics.py`

---

## 1. Các giới hạn kỹ thuật đã xác định và khắc phục

### 1.1. Sai lệch `avg_session_min` và trạng thái rỗng (`0s`)
- **Trước đây:**
  - Trong `_build_live_status_payload` (`backend/app/main.py`), công thức `max(avg_sess_min, min(focus_work_hours * 60.0, 45.0))` ép sàn độ dài phiên trung bình lên tới `45.0` phút ngay cả khi người dùng làm việc rời rạc nhiều mảnh ngắn, và trường `avg_session_min` chưa được trả về trong `today`.
  - Trong `get_daily_analytics`, `avg_sess_min` chia cho tổng **tất cả** sự kiện (`len(user_events)`, bao gồm cả xao nhãng/trung tính).
  - Trên Dashboard (`render_today_tab`), khi chưa có hoạt động (`0s`), giao diện hiển thị `"Cần tăng nhịp"` và `"Điểm tập trung 20.0"`.
- **Đã sửa:**
  - Bổ sung `compute_real_avg_session_min` tính trung bình và phiên dài nhất chỉ trên các phiên hiệu quả (`productivity_level > 0`), bỏ hoàn toàn việc ép sàn `45.0`.
  - Trả về `avg_session_min` và `longest_session_min` trong `/api/v1/live/status` và `avg_session_min` trong `/api/v1/analytics/daily`.
  - Trên Tab Hôm nay, khi `total_active_sec <= 0`, hiển thị `"Chưa có dữ liệu"` và `"Điểm tập trung --"`.

### 1.2. Sai lệch phân bổ theo khung giờ (`hourly_buckets`) và mốc thời gian `live_top`
- **Trước đây:** Toàn bộ `duration_sec` của một phiên bị cộng dồn vào `start_time.hour`. Một phiên Deep Work 90 phút từ `09:50` đến `11:20` bị dồn cả 90 phút vào cột `09h` (vượt ngưỡng 60 phút/giờ) và bỏ trống `10h`, `11h`.
- **Đã sửa:** Bổ sung `split_interval_by_hour` và `aggregate_hourly_buckets_for_date` cắt chính xác từng khoảng thời gian qua ranh giới giờ và ranh giới nửa đêm (`09:50–11:20` → `09h: 10p`, `10h: 60p`, `11h: 20p`). Đồng thời Tab Phân tích ưu tiên dùng `timeline_segments` có dấu thời gian thật thay vì gán chung `now()`.

---

## 2. Cá nhân hóa Mô hình Nhịp độ (`Adaptive Goal Pace`)

- **Trước đây:** `_build_live_status_payload` dùng công thức cố định `(now_local.hour - 7) / 14.0`, giả định mọi người làm việc từ `07:00` đến `21:00`, khiến người học/làm ca tối dễ bị gắn nhãn `"Tight pace"`.
- **Giải pháp (`build_chronotype_profile` & `compute_adaptive_goal_pace`):**
  - Tổng hợp phân phối giờ hiệu quả lịch sử (loại trừ ngày hiện tại để không tự gây lệch) thành hàm phân phối tích lũy 24 giờ (*CDF*) và phân loại chronotype (`Buổi sáng`, `Buổi chiều`, `Tối / Đêm`, `Cân bằng cả ngày`).
  - Áp dụng trộn mịn (*Bayesian shrinkage*) với trọng số `w = min(1.0, active_days / 5.0)` giữa CDF cá nhân và đường cơ sở mặc định:
    - Nếu người dùng có dữ liệu lịch sử (`active_days >= 1`, tổng `>= 30` phút hiệu quả), kỳ vọng `expected_hours_by_now` bám theo thói quen giờ hoạt động riêng của họ.
    - Giữ nguyên hợp đồng API `goal_pace_message ∈ {"Goal met!", "On pace", "Tight pace"}` và bổ sung `goal_pace_detail` (`mode`, `expected_fraction`, `expected_hours_by_now`, `chronotype_label`, `peak_hour`).

---

## 3. Trực quan hóa Hành vi nâng cao trên Dashboard

Bổ sung API `GET /api/v1/analytics/trends` và 2 nhóm trực quan mới trên Tab **Phân tích & Cố vấn AI** (`dashboard/streamlit_app.py`):
1. **Luồng chuyển dịch ngữ cảnh (*Context-Switch Flow*):**
   - `extract_context_transitions` trích xuất chuỗi chuyển đổi liên tiếp (`source -> target`, khoảng trễ `<= 300s`) và phân loại thành `distraction_leak` (trượt từ `+1/+2` sang `-1/-2`), `recovery`, `productive_shift`, `other`.
   - Hiển thị biểu đồ **Plotly Sankey** tô đỏ các luồng trượt sang xao nhãng, kèm bảng chi tiết số lần và thời lượng đích.
2. **Xu hướng 14 ngày & Nhịp độ cá nhân:**
   - `build_multiday_trend` tổng hợp chuỗi 14 ngày (giờ tập trung, giờ xao nhãng, Focus Score, trung bình 7 ngày gần nhất và chênh lệch với 7 ngày trước).
   - Hiển thị 4 chỉ số tổng quan + biểu đồ kết hợp cột/đường Plotly (`Focus Hours`, `Distracting Hours`, `Focus Score`).

---

## 4. Kết quả Đánh giá Thực nghiệm & Ablation (`python -m evaluation.stage5_benchmark`)

Chạy trực tiếp trên bộ kiểm chuẩn `evaluation/stage5_benchmark.py`:

1. **Độ chính xác bộ phân loại 5 mức (`-2..+2`, 32 mẫu kiểm chuẩn đa dạng ngữ cảnh):**
   - **Accuracy:** `93.75%` (`30/32`)
   - **Macro Precision:** `0.9485` · **Macro Recall:** `0.9333` · **Macro F1:** `0.9323`
   - *Phân tích lỗi quan sát được (2 mẫu):* `chatgpt.com` kèm tiêu đề `"Review SQL query optimization"` được xếp `+2 Coding` (thay vì `+1`), và `"facebook - Google Search"` rơi về `0 Other` (thay vì `+1`), cho thấy hướng cải thiện tiếp theo ở tầng rule/ML của GĐ 3.

2. **Ablation Study Pipeline làm sạch & chia khung giờ:**
   - Tổng thời lượng thô: `105.0 phút` → sau lọc AFK (bảo toàn *Passive Reading* PDF 20p): `90.0 phút` → sau Sweep-Line hợp nhất trùng 25p: `80.0 phút` (**giảm `23.81%` sai số cộng trùng**).
   - Phiên vắt ngang giờ `09:50–11:20` (`90.0 phút`): phương pháp cũ gây tràn `30.0 phút` vượt trần 60p tại cột `09h`; thuật toán tách biên giờ phân bổ chính xác `09h: 10.0p`, `10h: 60.0p`, `11h: 20.0p` (sai số tràn = `0.0 phút`).

3. **So sánh thực nghiệm A/B (Baseline không khiên vs. Bật Hyper Focus Shield trên kịch bản chuẩn):**
   - Độ dài phiên hiệu quả trung bình: `13.67 phút` → `40.0 phút` (**`+26.33 phút`**)
   - Tần suất rời mạch xao nhãng: `2.65 lần/giờ` → `0.47 lần/giờ` (**`-2.18 lần/giờ`**)
   - Productivity Pulse: `58.1` → `89.1` (**`+31.0`**)
   - Focus Score: `18.9` → `56.0` (**`+37.1`**)

*(Ngoài ra có thể chạy `python -m evaluation.stage5_benchmark --export-json <file_export.json>` để xuất chỉ số trên log thực tế xuất từ `/api/v1/privacy/export`.)*
