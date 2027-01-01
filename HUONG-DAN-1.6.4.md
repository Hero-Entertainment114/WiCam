# WiCam 1.6.4 · Ghi chú nâng cấp

## Phiên bản

- Android `versionName`: **1.6.4**
- Android `versionCode`: **12**
- Windows update checker: **1.6.4**
- Giữ nguyên version trong suốt quá trình hoàn thiện source; chỉ dùng tag `v1.6.4` khi build Release qua CI.

## Bảo mật theo từng lần ghép đôi

Mỗi lần bắt đầu ghép đôi, thiết bị nhận tạo nonce ngẫu nhiên 128-bit. Hai phía dùng nonce và DER certificate TLS của thiết bị phát để tạo cùng một bộ bốn mã mới, mỗi mã có dạng `XXXX-XXXX`. Một mã được đánh dấu `◆` trên thiết bị phát; thiết bị nhận hiển thị bốn lựa chọn và hỏi **“Chọn mã khác biệt”**. Người dùng so sánh hai màn hình rồi chọn lựa chọn mang dấu đó.

Trình tự ghép đôi:

1. Thiết bị nhận mở kết nối TLS, lấy certificate và pin chính xác certificate đó.
2. Thiết bị nhận tạo nonce; endpoint `/challenge` trả bộ bốn mã từ certificate + nonce.
3. Hai phía so sánh bộ mã. Nếu khác nhau, người dùng phải hủy.
4. Thiết bị nhận chọn vị trí có dấu `◆`; `/challenge/verify` chỉ chấp nhận một lần và hết hạn sau 60 giây.
5. Chỉ sau khi challenge hợp lệ, client gửi PIN 6 chữ số dùng một lần tới `/pair`.
6. Server tiêu thụ PIN, xóa challenge và cấp access token phiên qua TLS.

Bước bốn mã là xác minh trực quan có người tham gia, **không thay thế** TLS pinning hoặc PIN và không nên xem là một cơ chế mật mã độc lập. Các endpoint challenge không cấp token phiên. Token chỉ được cấp sau khi challenge và PIN hợp lệ.

### Các luồng đã được áp dụng

- Windows Receiver kết nối Android Sender qua Wi-Fi.
- Windows Receiver kết nối Android Sender qua USB ADB. ADB phải hiển thị trạng thái `device` và người dùng đã chấp thuận RSA authorization; sau đó vẫn chạy TLS pinning + challenge + PIN như Wi-Fi.
- Android Receiver kết nối Windows Sender.
- Trang ghép đôi trong browser trên Android và Windows. Trang browser tạo nonce bằng Web Crypto, hiển thị bốn lựa chọn, xác minh challenge rồi mới gửi PIN. URL token trực tiếp không còn là phương thức ghép đôi mới.
- Đảo chiều trong một phiên đã xác thực vẫn sử dụng thông tin certificate/token của phiên hiện hành, không tạo pairing mới.

## Chỉ truyền âm thanh

- Trên Android, đổi sang **Chế độ: Chỉ truyền âm thanh** rồi bắt đầu phát. Chế độ này yêu cầu quyền microphone, không khởi động camera và không phát hành URL video/OBS.
- Windows kiểm tra trạng thái `audio_only` và thiết bị output trước khi hiển thị challenge/tiêu thụ PIN. Nếu không có output, ghép đôi dừng ở bước preflight; PIN không bị sử dụng.
- Khi thiết bị Android báo `audio_only`, Windows tự bật nhận audio và dùng output đang chọn (ưu tiên thiết bị được chọn trong danh sách, nếu không thì dùng output khả dụng đầu tiên). Người dùng vẫn có thể chọn thiết bị âm thanh ảo như VB-CABLE để đưa âm thanh vào ứng dụng họp.
- Chế độ audio-only hiện hỗ trợ Android gửi sang Windows Receiver. Trang Browser/OBS không cung cấp audio-only.

## Kết nối qua Internet / khác mạng

**Chưa triển khai trong 1.6.4.** Để kết nối qua hai mạng khác nhau mà vẫn hoạt động như LAN cần signaling/rendezvous, STUN/TURN hoặc relay, máy chủ công khai, xác thực server và giới hạn băng thông/chống lạm dụng. Repository hiện không có backend relay do WiCam quản lý. Không tự mở cổng router hoặc chuyển media qua relay công cộng không rõ nguồn chỉ để giả lập tính năng.

## Kiểm tra đã chạy

- `python -m compileall -q windows`: PASS.
- `python -m pytest -q windows/tests`: **110 tests PASS** (cập nhật số cuối cùng sau khi chạy bộ test đầy đủ ở bản source đóng gói).
- Windows Tkinter UI init/render/close trong Xvfb: PASS, cửa sổ khởi tạo ở 1320×820.
- Browser pairing flow với HTTPS test server: PASS qua create challenge → verify → pair; gọi `/pair` không có challenge trả về 403.
- Challenge vector Python và Kotlin `Tls.sessionChallenge`: trùng kết quả.
- YAML workflow / XML Manifest / ZIP integrity: kiểm tra riêng trước khi đóng gói.

## Giới hạn xác nhận

Môi trường chỉnh sửa không có Android SDK, Gradle executable/wrapper hoặc thiết bị Android thật. Vì vậy **chưa xác nhận** `assembleRelease`, Android Lint, quá trình cài APK, CameraX trên nền, microphone thực tế, USB ADB trên Windows, hoặc tương thích browser với mọi trình duyệt. Không coi source này là APK Release đã build thành công trước khi GitHub Actions hoàn tất toàn bộ Android build/unit test/lint. Sau khi CI thành công, cần thử Wi-Fi, USB ADB, Home → mở lại app và Audio Only trên thiết bị thật.
