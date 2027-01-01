# WiCam 1.6.3 · Ghi chú sửa lỗi và sử dụng

## Windows Desktop

- Giao diện desktop được sắp xếp lại theo hướng studio tối giản: trạng thái kết nối, vùng preview lớn, khu vực cấu hình và tab Gửi riêng. Màu tối và điểm nhấn teal lấy cảm hứng từ PhoneBox, không phải bản sao giao diện của ứng dụng khác.
- Tab Gửi hiển thị lỗi khởi tạo camera/TLS bằng hộp thoại dễ đọc.
- `cryptography` là dependency bắt buộc để tạo chứng chỉ TLS cho luồng gửi từ Windows. `run.bat`, `send.bat`, `run.sh` và `send.sh` tự phát hiện thiếu package và cài lại `windows/requirements.txt` trong virtual environment.
- Nếu đã chạy trực tiếp bằng Python bên ngoài launcher và package bị thiếu, chạy `windows/install.bat`, hoặc thực hiện lệnh cài `cryptography>=42` bằng đúng interpreter đang chạy WiCam.

## Android: camera khi đưa ứng dụng về nền

- Streaming chạy trong `LifecycleService`, không phụ thuộc vòng đời cửa sổ MainActivity. `onStop()` chỉ tháo Preview Surface và ngắt phần receiver đang xem; không dừng camera sender, microphone hoặc server đang phát.
- Khi Activity về nền, CameraX chuyển sang graph chỉ có `ImageAnalysis`, tránh giữ Preview Surface đã bị hệ thống hủy. Khi mở lại app, Preview được gắn lại.
- Camera watchdog phát hiện trường hợp luồng hình ngừng cập nhật khi có máy nhận; nó bind lại camera graph, không chủ động dừng audio hoặc TLS server.
- Timestamp camera được đánh dấu volatile do được đọc từ watchdog thread và ghi từ camera executor.
- Android vẫn có thể chấm dứt service nếu người dùng Force stop, thu hồi quyền, hệ điều hành/nhà sản xuất áp dụng giới hạn nền mạnh hoặc phần cứng camera gặp lỗi. Nên kiểm tra cài đặt pin cho WiCam trên thiết bị thật.

## Mã hóa, ghép đôi và tín hiệu

- Luồng video, audio, PIN ghép đôi, session polling và lệnh đổi vai trò dùng HTTPS/TLS. Client chỉ gửi PIN/token sau khi xác nhận mã SHA-256 của certificate; sau đó pin chính xác certificate DER.
- TLS server trên Android và Windows yêu cầu tối thiểu TLS 1.2. Android giữ khóa riêng trong Android Keystore; Windows giữ khóa riêng trong `~/.wicam-tls/`.
- PIN 6 số dùng một lần, có hạn dùng và khóa tạm sau các lần nhập sai. Token phiên bảo vệ các endpoint media/control.
- UDP discovery chỉ quảng bá thông tin tìm thiết bị cơ bản. Không gửi PIN, token hoặc media qua UDP.
- Endpoint OBS relay trên Windows chỉ bind `127.0.0.1`; nó dùng HTTP loopback để OBS Browser Source truy cập nội bộ. Kết nối giữa hai thiết bị vẫn được mã hóa.

## Build và kiểm tra

- Android: JDK 17, Android SDK Platform 36, Build Tools 36.0.0, Gradle 8.13. Dùng `:app:assembleDebug`, `:app:testDebugUnitTest` và `:app:lintDebug`.
- Windows: Python 3.10+, chạy `windows/install.bat` một lần rồi mở WiCam bằng `windows/run.bat`.
- `README.md` là hướng dẫn kỹ thuật chính và có mô tả kiến trúc, cài đặt, ADB, OBS, TLS, kiểm thử và giới hạn.

## Giới hạn xác nhận của bản source này

Đã chạy Python compile, 91 test Python/Windows, kiểm tra YAML workflow, XML AndroidManifest và mở/render giao diện Tk trong Xvfb. Môi trường sửa source không có Android SDK/Gradle, thiết bị Android, Windows desktop thật hoặc OBS, vì vậy chưa xác nhận được APK build/lint hay hành vi camera nền trên phần cứng. Cần chạy GitHub Actions và thử trực tiếp Android + Windows + OBS trước khi coi đây là bản phát hành ổn định.

## Build hotfix: Updater.kt / Kotlin @Volatile

- Sửa lỗi biên dịch Release tại `Updater.kt`: Kotlin không cho phép đặt `@Volatile` trên biến cục bộ trong hàm `install()`.
- Thay biến cờ hủy tải bằng `AtomicBoolean`; callback nút Hủy gọi `set(true)`, luồng tải kiểm tra `get()`. Cách này hợp lệ với Kotlin/JVM và bảo đảm cập nhật cờ an toàn giữa UI thread và worker thread.
- Không thay đổi versionName/versionCode.
