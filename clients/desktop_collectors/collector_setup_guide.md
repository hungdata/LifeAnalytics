# Hướng Dẫn Cài Đặt & Vận Hành Hệ Sinh Thái Client Collectors — LifeAnalytics

Tài liệu vận hành chính thức dành cho người dùng và kỹ sư phát triển **LifeAnalytics (Understand Your Life Through Data)** nhằm thiết lập các bộ thu thập dữ liệu thực tế (100% Real Telemetry, Local-First, Privacy-First) trên máy tính cá nhân (**macOS / Windows / Linux**), trình duyệt web, **VS Code**, và **Google Calendar Read-Only API**.

> **Cam kết Bảo mật & Quyền riêng tư (Core Privacy Guarantee):**
> - **Zero Keylogging & Zero Screenshots:** Không bao giờ ghi phím bấm, không chụp màn hình, không đọc nội dung chat/email.
> - **Local-First tại `localhost:5600`:** Toàn bộ dữ liệu ActivityWatch mặc định nằm cục bộ trong SQLite trên máy của bạn; chỉ những sự kiện đã qua bộ lọc ẩn danh hoá (`privacy.py`) mới được đồng bộ sang LifeAnalytics khi bạn bật đồng bộ.

---

## 1. Cài Đặt ActivityWatch Core (`aw-server`, `aw-watcher-window`, `aw-watcher-afk`)

ActivityWatch cung cấp daemon nền siêu nhẹ (< 40 MB RAM, < 0.5% CPU) chạy REST API cục bộ tại `http://localhost:5600/api/0`.

### 1.1. Trên macOS (Apple Silicon M1/M2/M3/M4 & Intel)

1. **Cài đặt qua Homebrew Cask (Khuyên dùng):**
   ```bash
   brew install --cask activitywatch
   ```
   *(Hoặc tải bản `.dmg` chính thức `v0.13+` từ GitHub Releases của ActivityWatch và kéo `ActivityWatch.app` vào `/Applications`).*

2. **Cấp quyền Accessibility & Automation (BẮT BUỘC trên macOS Ventura / Sonoma / Sequoia):**
   Nếu thiếu bước này, macOS sẽ chặn việc đọc tên ứng dụng và tiêu đề cửa sổ đang mở (`app` / `title` sẽ bị rỗng hoặc `unknown`):
   - Mở **System Settings** -> **Privacy & Security** -> **Accessibility**.
   - Bấm dấu `+` (hoặc bật công tắc) cho **`ActivityWatch.app`** (nếu chạy qua terminal binary rời, cấp quyền cho `aw-watcher-window`).
   - Mở **System Settings** -> **Privacy & Security** -> **Automation** -> dưới mục `ActivityWatch`, bật quyền điều khiển **`System Events`** để cho phép lấy tiêu đề cửa sổ hiện hành mà không cần quyền Screen Recording.

3. **Khởi chạy và bật tự động mở cùng hệ điều hành:**
   - Mở `ActivityWatch` từ Spotlight, biểu tượng đồng hồ sẽ xuất hiện trên thanh Menu Bar góc phải.
   - Click biểu tượng ActivityWatch -> bật **Launch at Login**.

4. **Kiểm chứng kết nối dữ liệu thực qua Terminal:**
   ```bash
   curl -s http://localhost:5600/api/0/buckets/ | python3 -m json.tool
   ```
   Kết quả hợp lệ sẽ trả về ít nhất 2 bucket mặc định:
   - `aw-watcher-window_<hostname>`: Ghi nhận `app` và `title` cửa sổ đang active.
   - `aw-watcher-afk_<hostname>`: Ghi nhận trạng thái `not-afk` / `afk` dựa trên tín hiệu bàn phím/chuột (mặc định timeout 180 giây không thao tác = `afk`).

---

### 1.2. Trên Windows 10 / Windows 11

1. Tải gói cài đặt `activitywatch-v0.13.x-windows-x86_64-setup.exe` và chạy trình cài đặt với tuỳ chọn **Add to Startup**.
2. Kiểm tra biểu tượng ActivityWatch dưới System Tray (khay hệ thống góc dưới phải).
3. Kiểm chứng REST API bằng PowerShell:
   ```powershell
   Invoke-RestMethod -Uri "http://localhost:5600/api/0/info"
   ```
   Đảm bảo `testing: false` và cổng `5600` chỉ lắng nghe trên giao diện loopback `127.0.0.1` (không mở ra mạng LAN công cộng).

---

### 1.3. Trên Linux (Ubuntu / Fedora / Arch)

1. Giải nén gói `activitywatch-linux-x86_64.zip` vào `/opt/activitywatch` hoặc cài qua AUR (`activitywatch-bin`).
2. **Lưu ý quan trọng giữa X11 và Wayland:**
   - **X11:** Mặc định `aw-watcher-window` và `aw-watcher-afk` hoạt động ngay lập tức.
   - **Wayland (GNOME 45+ / KDE Plasma 6):** Do cơ chế cô lập cửa sổ của Wayland, cần cài đặt watcher tương ứng như **`aw-awatcher`** (hỗ trợ `ext-idle-notify-v1` + GNOME/KWin window extension) để ghi nhận chính xác tiêu đề cửa sổ và trạng thái AFK.
3. Cấu hình tự khởi chạy nền qua `systemd --user`:
   ```ini
   # ~/.config/systemd/user/activitywatch.service
   [Unit]
   Description=ActivityWatch Local Telemetry Server
   After=graphical-session.target

   [Service]
   ExecStart=/opt/activitywatch/aw-qt --no-gui
   Restart=on-failure
   RestartSec=5

   [Install]
   WantedBy=default.target
   ```
   Kích hoạt:
   ```bash
   systemctl --user daemon-reload
   systemctl --user enable --now activitywatch.service
   ```

---

## 2. Cài Đặt Browser Extension (`aw-watcher-web`)

Ở tầng hệ điều hành, `aw-watcher-window` chỉ biết bạn đang dùng `Google Chrome` cùng tiêu đề tab. Việc cài thêm **`aw-watcher-web`** giúp bộ phân loại 3 tầng của Ming (`ml_engine/classifier/activity_classifier.py`) phân biệt chính xác domain học tập (`coursera.org`, `arxiv.org`, `leetcode.com`, `docs.python.org`) với giải trí (`youtube.com/shorts`, `facebook.com`, `netflix.com`).

1. **Cài đặt tiện ích mở rộng:**
   - **Chrome / Brave / Edge:** Cài đặt **ActivityWatch Web Watcher** từ Chrome Web Store.
   - **Firefox:** Cài đặt **ActivityWatch Web Watcher** từ Firefox Add-ons.
2. **Quy tắc Quyền riêng tư mặc định:**
   - **Không bật quyền "Allow in Incognito / Private Windows":** Đảm bảo mọi phiên duyệt web ẩn danh hoàn toàn không bao giờ được ghi nhận.
   - Khi đồng bộ vào LifeAnalytics Backend (`backend/app/privacy.py`), mọi query parameter nhạy cảm trên URL (`?token=...`, `?code=...`, `?session_id=...`, `?key=...`) đều tự động bị cắt bỏ trước khi lưu trữ, chỉ giữ lại scheme + domain + đường dẫn sạch.
3. **Kiểm chứng Bucket trình duyệt:**
   Mở vài trang tài liệu kỹ thuật trong 30 giây, sau đó kiểm tra:
   ```bash
   curl -s http://localhost:5600/api/0/buckets/ | grep "aw-watcher-web"
   ```
   Bạn sẽ thấy bucket dạng `aw-watcher-web-chrome_<hostname>` kèm các bản ghi chứa `url`, `title`, `audible` (tab đang phát âm thanh — tín hiệu quan trọng để `afk_cleaner.py` của Hưng nhận diện **Passive Learning** khi bạn xem video bài giảng mà không chạm chuột!).

---

## 3. Cài Đặt VS Code Extension (`aw-watcher-vscode`)

Giúp LifeAnalytics đo lường sâu năng suất lập trình (ngôn ngữ lập trình, tên dự án, thời lượng Deep Coding liên tục) thay vì chỉ biết cửa sổ VS Code đang mở.

1. **Cài đặt nhanh qua dòng lệnh:**
   ```bash
   code --install-extension activitywatch.aw-watcher-vscode
   ```
2. **Cấu hình tối ưu trong VS Code `settings.json`:**
   Mở Command Palette (`Cmd+Shift+P` / `Ctrl+Shift+P`) -> **Preferences: Open User Settings (JSON)** và thêm:
   ```json
   {
     "aw-watcher-vscode.serverUrl": "http://localhost:5600",
     "aw-watcher-vscode.maxHeartbeatsPerSec": 1
   }
   ```
3. **Cấu trúc sự kiện thu được trong bucket `aw-watcher-vscode_<hostname>`:**
   ```json
   {
     "timestamp": "2026-12-03T08:30:00.000Z",
     "duration": 245.4,
     "data": {
       "language": "python",
       "project": "Life_analysis",
       "file": "interval_merger.py"
     }
   }
   ```
   > **Lưu ý Bảo mật:** Bộ thu thập của LifeAnalytics (`activitywatch_client.py` & `privacy.py`) tự động rút gọn đường dẫn tuyệt đối chứa tên người dùng hệ điều hành (ví dụ `/Users/nguyenvana/secret_repo/main.py` -> chỉ giữ basename `main.py` và tên thư mục dự án `secret_repo`), đồng thời loại bỏ các file `.env`, `*.pem`, `id_rsa`.

---

## 4. Tích Hợp Google Calendar OAuth2 (Read-Only Planned vs. Actual Sync)

Để trả lời câu hỏi phân tích hành vi nâng cao: *"Mức độ tuân thủ lịch tự học đã lên kế hoạch trên Google Calendar so với thời gian học thực tế trên máy tính là bao nhiêu phần trăm?"*, LifeAnalytics sử dụng quyền **chỉ đọc (`calendar.readonly`)**.

### 4.1. Khởi tạo OAuth 2.0 Client trên Google Cloud Console

1. Truy cập [Google Cloud Console](https://console.cloud.google.com/), tạo project `LifeAnalytics-Personal`.
2. Vào **APIs & Services -> Library**, tìm và bật **Google Calendar API**.
3. Vào **APIs & Services -> OAuth consent screen**:
   - Chọn **External** (ở chế độ Testing cá nhân, thêm email của chính bạn vào danh sách **Test users** — hoàn toàn miễn phí 0đ và không cần chờ xác minh công khai).
   - Chỉ khai báo duy nhất 1 scope tối thiểu:
     `https://www.googleapis.com/auth/calendar.readonly`
4. Vào **APIs & Services -> Credentials -> Create Credentials -> OAuth client ID**:
   - Application type: **Desktop app**.
   - Tải file JSON về và lưu **bên ngoài thư mục Git** với quyền truy cập giới hạn chỉ cho chủ sở hữu máy:
     ```bash
     mkdir -p ~/.config/lifeanalytics
     mv ~/Downloads/client_secret_*.json ~/.config/lifeanalytics/gcal_credentials.json
     chmod 600 ~/.config/lifeanalytics/gcal_credentials.json
     ```

### 4.2. Cơ chế Đồng bộ Tăng trưởng (`syncToken`) & Đối sánh Kế hoạch - Thực tế

- **Lần chạy đầu tiên:** Tải các sự kiện lịch trong cửa sổ 30 ngày gần nhất (`singleEvents=True`, mở rộng các lịch lặp lại hàng tuần `RRULE`), lưu lại `nextSyncToken` từ phản hồi của Google API.
- **Các lần đồng bộ sau (mỗi 30 phút):** Truyền `syncToken` để chỉ kéo về các block lịch mới tạo, đổi giờ hoặc bị huỷ (`status == "cancelled"`), giảm 98% băng thông và độ trễ.
- **Quy ước đặt tên Block Lịch gợi ý cho sinh viên & kỹ sư:**
  - `[Study] Giải tích / Machine Learning` -> đối sánh với tổng thời lượng nhóm `Education` + `Coding` trong cùng khung giờ `[start, end]`.
  - `[Deep Work] Đồ án tốt nghiệp` -> kiểm tra tỷ lệ phiên tập trung không bị gián đoạn bởi điện thoại (`multitasking_overlap_sec == 0`).

---

## 5. Bảng Kiểm Chứng Nhanh & Xử Lý Sự Cố (Troubleshooting)

| Triệu chứng | Nguyên nhân phổ biến | Cách khắc phục triệt để |
| :--- | :--- | :--- |
| `app` hiện đúng nhưng `title` luôn rỗng `""` trên macOS | Thiếu quyền **Accessibility** hoặc sau khi cập nhật ActivityWatch chữ ký app thay đổi | Vào **System Settings -> Privacy & Security -> Accessibility**, tắt rồi bật lại công tắc `ActivityWatch.app`, sau đó khởi động lại ActivityWatch. |
| Dashboard báo `Offline` dù đã mở ActivityWatch | Xung đột cổng `5600` hoặc chạy nhầm chế độ `--testing` (cổng `5666`) | Kiểm tra bằng `lsof -i :5600`. Đảm bảo biến môi trường `ACTIVITYWATCH_URL=http://localhost:5600` trong `.env`. |
| Xem video bài giảng dài 45 phút bị tính là `AFK` | `aw-watcher-afk` thấy không có thao tác chuột/phím sau 180 giây | Cài đặt `aw-watcher-web` (gửi cờ `audible: true`) kết hợp bộ lọc **Smart AFK Whitelist** trong `data_pipeline/cleaning/afk_cleaner.py` để giữ nguyên thời gian học thụ động hợp lệ. |
| Lệch múi giờ 7 tiếng trên biểu đồ ngày | ActivityWatch lưu timestamp chuẩn UTC (`Z`), chưa quy đổi về giờ địa phương khi gom nhóm theo ngày | Đảm bảo cấu hình `TIMEZONE=Asia/Ho_Chi_Minh` trong `.env`; pipeline chuẩn hoá lưu UTC trong DB nhưng cắt ranh giới ngày (`metric_date`) theo `Asia/Ho_Chi_Minh` (`UTC+07:00`). |
| Lo ngại lộ URL nhạy cảm khi chia sẻ màn hình hoặc đồng bộ | URL chứa query token đăng nhập nội bộ | Bật bộ lọc `backend/app/privacy.py` (mặc định luôn bật) và thêm domain nội bộ vào danh sách loại trừ riêng tư. |
