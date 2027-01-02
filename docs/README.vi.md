# WiCam 1.6.6

**Biến điện thoại Android thành webcam và microphone cho máy tính.** WiCam hỗ trợ ghép nối bằng QR, tự tìm thiết bị trong mạng cục bộ, kết nối USB ADB, xem trước hình ảnh và điều khiển video/âm thanh.

- Phiên bản: `1.6.6`
- Android `versionCode`: `197`
- Tải bộ cài tại [GitHub Releases](https://github.com/Hero-Entertainment114/WiCam/releases).

## Tệp tải về

| Nền tảng | Tệp | Ghi chú |
|---|---|---|
| Android | `WiCam.apk` | Android 8.0 trở lên. Bản stable được ký số. |
| Windows 10/11 | `WiCam.exe` | Desktop x64. |
| Debian / Ubuntu | `WiCam-1.6.6-Linux-amd64.deb` | Cài ứng dụng và shortcut trong menu. |
| Linux x86_64 | `WiCam-1.6.6-Linux-x86_64.tar.gz` | Bản portable. |
| macOS Apple Silicon | `.zip` luôn có; `.dmg` nếu runner đủ dung lượng | Bản native ARM. |
| macOS Intel | `.zip` luôn có; `.dmg` nếu runner đủ dung lượng | Bản native Intel. |

Bản macOS từ workflow công khai chưa được ký và notarize nếu không cấu hình chứng chỉ. Gatekeeper có thể yêu cầu cho phép ứng dụng trong Privacy & Security. Nightly là bản thử nghiệm; APK debug chỉ dùng để test.

## Bắt đầu nhanh

1. Cài WiCam trên điện thoại và máy tính.
2. Kết nối hai thiết bị vào cùng Wi-Fi/LAN đáng tin cậy, hoặc dùng USB và bật USB debugging để sử dụng ADB.
3. Mở WiCam trên cả hai thiết bị.
4. Trên máy tính chọn **Connect phone** để tạo QR. Trên Android chọn **Scan QR** và quét mã.
5. Kiểm tra đúng tên máy tính, hoàn thành xác minh một lần. Không chấp thuận thiết bị hoặc chứng chỉ lạ.
6. Chọn camera, độ phân giải, FPS và microphone nếu cần, sau đó bắt đầu truyền.

## Chế độ kết nối

- **Wi-Fi/LAN:** cách ghép nối khuyến nghị, không cần Internet hay máy chủ relay.
- **USB ADB:** phương án thay thế trên thiết bị Android hỗ trợ ADB.
- **Local WebRTC:** thử nghiệm truyền video qua Wi-Fi/LAN trực tiếp, không hỗ trợ đường hầm USB/ADB. USB/ADB dùng MJPEG vì ADB chỉ chuyển tiếp TCP signaling, không chuyển tiếp media UDP của WebRTC. Nếu thương lượng LAN thất bại hoặc không nhận được frame đầu tiên, desktop tự chuyển về MJPEG. Chụp ảnh dùng frame mới nhất ở cả hai chế độ.
- **Global Connect:** kết nối xuyên mạng bằng rendezvous/STUN/TURN chưa có trong bản này. QR không tự làm cho hai thiết bị ở hai mạng bất kỳ có thể kết nối.

## Quyền riêng tư và bảo mật

- Pairing sử dụng lời mời ngắn hạn, PIN dùng một lần, thử thách xác minh gắn với nonce và ghim danh tính chứng chỉ TLS.
- Máy tính lưu danh tính thiết bị đã tin cậy trong thư mục cấu hình riêng của người dùng. Nếu chứng chỉ của thiết bị đã ghép đôi thay đổi, WiCam yêu cầu xác nhận thủ công.
- Desktop tự tìm thiết bị lân cận khi đang rảnh và làm mới danh sách mỗi 15 giây. Tìm thấy thiết bị không đồng nghĩa tự động chấp nhận hay ghép đôi.
- Desktop theo dõi chứng chỉ, installation ID và trạng thái phản hồi. Khi danh tính không khớp, kiểm tra thất bại liên tiếp 4 lần hoặc phản hồi chậm từ 2,5 giây trong 4 lần liên tiếp, media sẽ dừng và cần người dùng kết nối lại.
- Android giới hạn số lần gửi token sai và có thể hiển thị cảnh báo bảo mật.
- Video/âm thanh không được tải lên dịch vụ lưu trữ media đám mây của WiCam. Chế độ LAN giữ media trong mạng cục bộ; USB ADB truyền qua USB.
- Chỉ ghép nối trên mạng đáng tin cậy. Hãy xem yêu cầu pairing hoặc chứng chỉ lạ là đáng ngờ cho đến khi xác minh.

## Cập nhật

WiCam kiểm tra GitHub Stable Release. Mỗi release có `build-info.json` với build code tăng đơn điệu. Trình cập nhật so sánh build code trước, rồi mới dùng SemVer làm phương án tương thích cho release cũ. Nhờ đó bản có tên phiên bản thấp hơn nhưng build code cao hơn vẫn được nhận là bản mới.

## Build từ source

Android cần JDK 17, Android SDK platform 36, Build Tools 36.0.0 và Gradle 8.13. Desktop khuyến nghị Python 3.12. Push lên `main` hoặc tạo tag đúng phiên bản như `v1.6.6` để GitHub Actions chạy kiểm thử và tạo bộ cài cho Android, Windows, Linux và macOS. Stable release yêu cầu Android signing keystore. Xem [hướng dẫn cấu hình CI](CI-RELEASE.md).

## Khắc phục sự cố

- Không tìm thấy điện thoại: kiểm tra cùng mạng LAN, firewall và tìm thiết bị lại.
- QR hết hạn: tạo QR mới. Mã chỉ dùng một lần.
- Chứng chỉ thay đổi: xác minh điện thoại thật trước khi chấp thuận.
- USB không hiện: chấp thuận yêu cầu USB debugging và cài ADB.
- Không có âm thanh: cấp quyền microphone trên Android và chọn thiết bị output trên desktop.
- WebRTC không kết nối: tắt Local WebRTC để dùng luồng mặc định.

Xem thêm: [README tiếng Anh](../README.md), [Thiết lập OBS](../OBS-SETUP.md), [Bảo mật](SECURITY.md).
