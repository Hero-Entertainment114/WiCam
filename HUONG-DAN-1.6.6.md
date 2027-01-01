# WiCam 1.6.6 · Hướng dẫn người dùng

WiCam biến điện thoại Android thành webcam và microphone cho máy tính. Cài ứng dụng trên cả hai thiết bị, kết nối cùng mạng LAN hoặc dùng USB ADB, sau đó ghép đôi bằng QR.

## Kết nối

1. Mở WiCam trên điện thoại và máy tính.
2. Trên máy tính chọn **Connect phone** để tạo QR.
3. Trên Android chọn **Scan QR**, quét mã và kiểm tra tên máy tính.
4. Hoàn thành xác minh bảo mật một lần.
5. Chọn camera, độ phân giải, FPS và microphone, sau đó bắt đầu.

QR có thời hạn và chỉ dùng một lần. Nếu hết hạn, hãy tạo mã mới.

## Bảo mật

WiCam ghim chứng chỉ TLS và lưu danh tính thiết bị đã ghép đôi trên máy tính. Khi chứng chỉ hoặc installation ID thay đổi bất thường, ứng dụng sẽ dừng phiên media cục bộ và yêu cầu xác nhận trước khi ghép nối lại. Không chấp thuận thiết bị hoặc chứng chỉ không nhận ra.

## Chế độ truyền

- Wi-Fi/LAN là phương thức khuyến nghị.
- USB ADB là phương án thay thế trên thiết bị tương thích.
- Local WebRTC chỉ là thử nghiệm trong LAN; MJPEG vẫn là đường tương thích mặc định.
- Global Connect xuyên mạng chưa có trong 1.6.6.

## Cập nhật

Bản phát hành ổn định sử dụng `build-info.json` và `VERSION_CODE` để xác định bản mới. Android và desktop ưu tiên build code tăng đơn điệu, không chỉ dựa vào tên phiên bản.

Tải cài đặt từ [GitHub Releases](https://github.com/Hero-Entertainment114/WiCam/releases). Xem [README tiếng Việt](docs/README.vi.md) để biết thêm về cài đặt và khắc phục sự cố.
