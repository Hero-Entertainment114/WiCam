# WiCam

**Biến điện thoại Android thành webcam cho máy tính Windows.** WiCam cũng có thể gửi camera của máy tính đến một thiết bị WiCam khác.

[Tải phiên bản mới nhất](https://github.com/Hero-Entertainment114/WiCam/releases/latest) · [Báo lỗi](https://github.com/Hero-Entertainment114/WiCam/issues)

## WiCam có thể làm gì?

- Dùng camera điện thoại Android làm nguồn hình ảnh trực tiếp trên máy tính Windows.
- Kết nối qua cùng mạng Wi-Fi hoặc cáp USB với Android USB debugging và ADB.
- Ghép đôi bằng cách quét mã QR hoặc dùng quy trình PIN.
- Gửi camera và microphone của máy tính đến một thiết bị WiCam khác.
- Nhận âm thanh từ microphone điện thoại trên máy tính.
- Chọn độ phân giải và FPS xem trước, xoay/lật hình ảnh và lưu ảnh chụp.
- Sao chép URL OBS Browser Source cho các phiên video được hỗ trợ.
- Dùng chế độ Chỉ âm thanh khi không cần hình ảnh.
- Chọn giao diện English, Tiếng Việt, Nhật, Hàn hoặc Trung giản thể.

## Tải xuống

Mở trang [WiCam Releases](https://github.com/Hero-Entertainment114/WiCam/releases).

| Tệp | Chức năng |
|---|---|
| `WiCam.exe` | Ứng dụng WiCam trên Windows |
| `WiCam.apk` | Ứng dụng Android có chữ ký phát hành để cài đặt và cập nhật thông thường |
| `WiCam-debug.apk` | Bản thử nghiệm; có thể không cài đè được lên ứng dụng có chữ ký khác |

Bản phát hành **Nightly** là bản xem trước. Khi có bản phát hành đánh số phiên bản, hãy ưu tiên dùng bản đó cho nhu cầu hằng ngày.

## Cài đặt WiCam

### Android

1. Tải `WiCam.apk` về điện thoại.
2. Mở APK và cho phép cài đặt từ nguồn đó khi Android yêu cầu.
3. Mở WiCam và cấp quyền Camera, Microphone khi sử dụng các chức năng tương ứng.
4. Giữ WiCam mở trong lần ghép đôi đầu tiên.

WiCam hiện yêu cầu Android 8.0 (API 26) trở lên.

### Windows

1. Tải `WiCam.exe` từ Releases.
2. Lưu tệp vào thư mục mà bạn có thể giữ lại cài đặt và công cụ USB đã tải.
3. Chạy `WiCam.exe`.
4. Khi Windows hỏi về quyền giao tiếp trên mạng riêng, hãy cho phép nếu bạn muốn dùng chức năng tìm thiết bị qua Wi-Fi nội mạng.

Nếu muốn chạy từ mã nguồn, cài Python 3.10 trở lên, chạy `windows/install.bat`, sau đó `windows/run.bat`.

## Kết nối điện thoại với Windows

### Ghép đôi QR qua Wi-Fi

1. Kết nối điện thoại và máy tính vào cùng một mạng Wi-Fi nội bộ.
2. Mở WiCam trên cả hai thiết bị. Trên Android, bắt đầu phát camera để điện thoại có thể được tìm thấy.
3. Trong WiCam Windows, mở tab **Nhận** và chọn **Kết nối bằng mã QR**.
4. Dùng WiCam trên điện thoại quét mã QR do ứng dụng máy tính hiển thị.
5. Kiểm tra tên máy tính trên điện thoại và chỉ chấp nhận khi đúng là máy tính của bạn.
6. So sánh mã xác minh dùng một lần trên điện thoại với mã ứng viên trên PC. PC hiển thị tối đa bốn mã, lần lượt từng mã một. Chỉ chọn **Hai mã khớp nhau** khi chúng giống hệt nhau. Mỗi mã chỉ xuất hiện một lần.
7. Nhập PIN sáu chữ số trên điện thoại nếu phương thức kết nối yêu cầu.

Lời mời QR hết hạn nhanh và chỉ dùng được một lần. QR chứa thông tin kết nối, không chứa khóa riêng dài hạn hoặc nội dung media.

### Kết nối USB bằng ADB

1. Trên Android, bật **Tùy chọn nhà phát triển** và **Gỡ lỗi USB**.
2. Kết nối điện thoại với Windows bằng cáp USB có truyền dữ liệu.
3. Mở khóa điện thoại và chấp nhận yêu cầu cấp quyền gỡ lỗi USB.
4. Trong WiCam Windows, chọn **USB · ADB**, chọn điện thoại và kết nối bằng PIN sáu chữ số.

WiCam chỉ tạo port forward cho kết nối của chính ứng dụng. WiCam không bật ADB qua mạng và không tự cài ứng dụng lên điện thoại.

### Ghép đôi Wi-Fi thủ công

Khi không thể quét QR, chọn điện thoại trong danh sách thiết bị rồi nhập PIN sáu chữ số đang hiển thị trong ứng dụng Android. Hai thiết bị phải truy cập được nhau trong cùng mạng nội bộ.

## Sử dụng điều khiển hình ảnh và âm thanh

- Chọn độ phân giải và FPS xem trước trong tab Nhận của Windows.
- Hãy bắt đầu với độ phân giải thấp trên điện thoại đời cũ hoặc mạng Wi-Fi đang tải cao. Tăng chất lượng sau khi hình ảnh ổn định.
- Bật **Phát microphone điện thoại trên máy tính này** để nhận âm thanh từ điện thoại.
- Dùng chế độ **Chỉ âm thanh** trên Android khi chỉ cần microphone. Ở chế độ này camera không được khởi tạo.
- Dùng tab Gửi trên Windows để chia sẻ camera và microphone của máy tính với thiết bị WiCam khác.

Độ phân giải và FPS thực tế phụ thuộc vào camera, bộ mã hóa Android, máy tính Windows và mạng. Thiết lập đã chọn không đảm bảo mọi điện thoại đều duy trì được cùng chất lượng.

## OBS Studio

Với các phiên video được hỗ trợ, sao chép **OBS Browser Source URL** trong WiCam Windows và dán vào nguồn Browser Source của OBS. Giữ WiCam chạy trong khi OBS sử dụng nguồn cục bộ. URL OBS chỉ dành cho máy Windows hiện tại, không nên chia sẻ công khai.

Phiên Chỉ âm thanh không cung cấp Browser Source hình ảnh. Để đưa âm thanh microphone điện thoại vào OBS, chọn thiết bị phát hoặc thiết bị cáp âm thanh ảo phù hợp trong Windows rồi cấu hình OBS thu thiết bị đó.

## Bảo mật và quyền riêng tư

- Ghép đôi sử dụng PIN dùng một lần có thời hạn ngắn và thử thách xác minh trực quan riêng cho từng phiên.
- Yêu cầu ghép đôi qua QR phải được xác nhận trên điện thoại.
- Chứng chỉ TLS được pin trong các luồng ghép đôi thiết bị được hỗ trợ.
- Thử thách trực quan là bước xác nhận của người dùng, không thay thế TLS, PIN hoặc việc kiểm tra cẩn thận yêu cầu ghép đôi.
- Không chấp nhận yêu cầu ghép đôi mà bạn không khởi tạo. Không chia sẻ ảnh chụp có QR đang hoạt động, PIN hoặc URL phiên.
- Trong bản hiện tại, video và âm thanh truyền qua kết nối cục bộ. Global Connect xuyên các mạng Internet khác nhau chưa khả dụng.

## Khắc phục sự cố

**Không tìm thấy điện thoại trên Windows**

- Kiểm tra hai thiết bị có cùng mạng Wi-Fi và mạng đó có cho phép các thiết bị liên lạc trực tiếp hay không.
- Cho phép WiCam qua Windows Firewall trên mạng riêng.
- Với USB, dùng cáp có truyền dữ liệu, bật USB debugging và chấp nhận hộp thoại RSA.

**Ghép đôi QR thất bại**

- Tạo lời mời QR mới và quét trước khi hết hạn.
- Kiểm tra tên máy tính và mã xác minh trên cả hai thiết bị.
- Cập nhật ứng dụng Android và Windows lên các bản tương thích.

**Hình ảnh giật hoặc đứng**

- Giảm độ phân giải hoặc FPS.
- Đến gần bộ phát Wi-Fi hơn hoặc dùng USB ADB.
- Đóng các ứng dụng camera/video khác đang sử dụng camera điện thoại.
- Kiểm tra điện thoại có quá nóng hoặc bị giới hạn bởi chế độ tiết kiệm pin hay không.

**Không có âm thanh microphone**

- Cấp quyền Microphone cho WiCam trên Android.
- Chọn thiết bị phát đang khả dụng trong WiCam Windows.
- Với OBS, kiểm tra thiết bị âm thanh Windows đã được thêm vào nguồn âm thanh của OBS.

## Giới hạn kết nối hiện tại

Bản hiện tại hỗ trợ Wi-Fi nội mạng và USB ADB. Kết nối Internet giữa hai thiết bị ở các mạng khác nhau, relay công khai và Media Engine Local WebRTC hoàn chỉnh chưa nằm trong bản ổn định. Khả năng USB Network còn tùy thuộc điện thoại và cách thiết bị triển khai USB tethering.

## Ngôn ngữ

- [English](../README.md)
- [Tiếng Việt](README.vi.md)
- [日本語](README.ja.md)
- [한국어](README.ko.md)
- [简体中文](README.zh.md)

---

WiCam được cung cấp theo hiện trạng. Luôn tải ứng dụng từ trang Releases chính thức.

## WebRTC nội bộ thử nghiệm

WiCam có tùy chọn Local WebRTC thử nghiệm để truyền video trực tiếp trong cùng mạng LAN. Trên Windows, cài WiCam bằng `windows/install.bat`, sau đó chạy `windows/install-webrtc.bat` (yêu cầu Python 3.11 trở lên) và bật **Thử nghiệm Local WebRTC (chỉ mạng LAN)** trong phần chất lượng hình ảnh. Đây là đường truyền video thử nghiệm; âm thanh vẫn sử dụng kênh hiện tại. Nếu cần ổn định, hãy tắt tùy chọn này để quay về MJPEG.

Kết nối xuyên Internet và TURN relay chưa được hỗ trợ.
