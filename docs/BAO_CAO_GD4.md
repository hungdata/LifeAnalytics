# Báo cáo GĐ 4: Đo chú ý và can thiệp chống xao nhãng

**Quốc Việt · 17/12/2026 · [PR số 1](https://github.com/hungdata/LifeAnalytics/pull/1)**

Code của GĐ 4 đã xong và chờ review. Phần chặn mềm chưa chạy trên bản online vì backend chưa được triển khai lại. Còn thiếu số liệu từ phiên thật để so sánh chặn cứng với chặn mềm.

## 1. Kết quả theo README

| Hướng nghiên cứu | Trước đây | Hiện tại |
| --- | --- | --- |
| Đo chú ý đa tín hiệu | Đồng hồ chỉ dừng khi tab bị ẩn; rời máy mà tab còn mở vẫn được tính giờ | Chỉ tính giờ khi tab hiển thị, cửa sổ đang được chọn và có tương tác trong 60 giây gần nhất |
| Can thiệp thích ứng (JITAI) | Chỉ có chặn cứng | Có thêm chặn mềm và công cụ so sánh hai chế độ; **chưa có số liệu** |
| Động lực học phiên tập trung | Chưa có | Ghi chuỗi tập trung dài nhất, số lần ngắt mạch; nhắc lấy lại nhịp khi quay lại |

## 2. Cách hoạt động

### Đo chú ý trong Focus Room

- Quá 60 giây không có tương tác, đồng hồ dừng và trừ lại khoảng thời gian đó.
- Chế độ *Đọc tài liệu* không cần thao tác liên tục. Sau 5 phút không thao tác, app hỏi "Bạn vẫn đang đọc tài liệu chứ?" và chờ 30 giây.
- Mỗi phiên lưu riêng thời gian tập trung và thời gian không chú ý.

### Chặn mềm thích ứng

Mặc định vẫn là chặn cứng. Người dùng bật chặn mềm bằng ô *Chặn mềm thích ứng (JITAI)* cạnh nút *Bật Hyper Focus*. Khi mở trang bị chặn:

1. Trang khiên hiện lời nhắc và đếm ngược 10 giây.
2. Nếu vẫn cần mở, người dùng nhập lý do, ít nhất 5 ký tự.
3. Trang đó được mở trong 2 phút rồi bị chặn lại.
4. Lượt thứ hai phải chờ 20 giây. Hết 2 lượt, phiên quay về chặn cứng.

Trong phiên chặn mềm, nút *Mở tạm 2 phút* cũ bị từ chối vì nó bỏ qua bước nêu lý do. Ở chế độ chặn cứng, nút này vẫn dùng như trước.

### So sánh hai chế độ

Backend ghi từng lần chặn và kết quả sau đó. Tab *Hôm nay* hiện ba tỷ lệ cho mỗi chế độ: quay lại làm việc, xin mở tạm và tắt khiên. Quay lại làm việc hoặc tắt khiên chỉ được tính nếu xảy ra trong 2 phút sau khi bị chặn.

### Nhận diện web giải trí

1. **Danh sách có sẵn** trong app, ví dụ Facebook, TikTok, Netflix.
2. **Bộ quy tắc trên backend**, xét tên miền, tiêu đề và từ khoá.
3. **AI**, chỉ được hỏi khi quy tắc không chắc. PR này cho AI đánh giá cả website và nhớ kết quả theo tên miền.

Không cần thêm API key. Key OpenAI đã đặt trên backend vẫn dùng được; PR chỉ hỗ trợ thêm key OpenRouter cho ai muốn dùng. Nếu không có key, web giải trí ít phổ biến có thể không bị chặn.

## 3. Lỗi app Windows đã sửa

Hai lỗi đầu xuất hiện khi chạy app thật và có trong bản v2.2 đang phát hành.

| Lỗi | Nguyên nhân | Cách sửa |
| --- | --- | --- |
| Facebook chỉ bị chặn lần đầu | App nhớ địa chỉ theo tên tab và không bao giờ xoá, nên nhầm tab Facebook với trang khiên | Địa chỉ ghi nhớ hết hạn sau 1 giây |
| Bảng ở khay hệ thống bị nháy | App xoá và vẽ lại cả bảng khoảng 2 giây một lần | Chỉ cập nhật phần thay đổi |
| Chạy test xong, app tưởng đã đăng nhập | Một test ghi token giả vào registry thật của máy | Test không còn ghi vào registry |

## 4. Thay đổi ở module của thành viên khác

Nhờ các bạn phụ trách xem giúp phần của mình.

| Module | Phụ trách | Thay đổi |
| --- | --- | --- |
| `backend/` | Khánh | API cấp lượt mở 2 phút có lý do; ghi kết quả từng lần chặn; chặn web được xếp loại giải trí |
| `dashboard/` | Hiếu | Ô chọn chặn mềm, màn hình đếm ngược, dòng so sánh hai chế độ; lượt mở đi theo tài khoản Google đang đăng nhập |
| `windows_app/`, `desktop_agent/`, `macos_app/` | Hưng | Cho mở trang đang có lượt 2 phút rồi chặn lại khi hết hạn; các lỗi Windows ở mục 3 |
| `ml_engine/` | Ming | AI đánh giá cả website và nhớ theo tên miền; hỗ trợ OpenRouter |

## 5. Kiểm thử

**Đã kiểm tra**

- 89/89 test qua trên Windows.
- Chạy backend và dashboard trên máy: đếm ngược, cấp lượt mở, hết 2 lượt quay về chặn cứng, đồng hồ trừ lại thời gian không tương tác.
- Chế độ bắt buộc đăng nhập: lượt mở chỉ có tác dụng với đúng tài khoản được cấp.
- App Windows đóng gói, chạy với Chrome, tài khoản Google thật và backend online, ở chế độ chặn cứng. Lượt thử cuối chặn 5/5 lần mở Facebook trong dưới 1 giây. Lượt trước đó có 2/5 lần không ghi nhận được chặn: một lần Facebook không hiện ở cửa sổ phía trước, một lần chưa rõ nguyên nhân.
- App macOS biên dịch được và qua bài tự kiểm tra của khiên trên máy macOS của GitHub.

**Chưa kiểm tra**

- Chặn mềm với backend online.
- App macOS với trình duyệt thật.
- Gọi AI bằng key OpenRouter thật.

**Giới hạn đã biết:** nếu trình duyệt chưa đăng nhập Google vào dashboard, lượt mở 2 phút không tới được app trên máy.

## 6. Việc cần làm tiếp

1. **Nhóm trưởng:** review và gộp PR số 1.
2. **Nhóm trưởng:** triển khai lại backend trên Render. Khi kiểm tra ngày 17/12, bản online cũ hơn `main` và chưa có API của nút *Mở tạm 2 phút*.
3. **Nhóm trưởng:** phát hành bản app mới để người dùng v2.2 nhận được các bản sửa ở mục 3.
4. **Quốc Việt:** thử chặn mềm trên bản online.
5. **Quốc Việt:** chạy phiên thật ở cả hai chế độ để lấy số liệu so sánh.
