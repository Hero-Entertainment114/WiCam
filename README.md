# WiCam 1.6.4

**WiCam** biến điện thoại Android hoặc webcam/microphone của máy tính thành nguồn camera qua mạng nội bộ. Ứng dụng hỗ trợ **Wi-Fi**, **USB ADB**, xem trước trên Windows, truyền âm thanh và kết nối OBS.

> Phiên bản trong source: `1.6.4` · `versionCode = 12` · `minSdk = 26` · `targetSdk = 35`.

## Điểm mới trong source 1.6.4

### Windows Desktop

- Làm mới giao diện theo hướng desktop studio: thanh thương hiệu/trạng thái, vùng cấu hình riêng, khu vực live preview rộng, thẻ số liệu và các nút thao tác có phân cấp rõ ràng. Tông tối, khoảng cách thoáng và màu nhấn teal lấy cảm hứng từ PhoneBox; đây là giao diện WiCam riêng, không phải bản sao từng pixel.
- Tab **Gửi** được sắp xếp lại thành phần cấu hình, thông tin ghép nối và preview.
- Khi thiếu `cryptography`, thao tác **Bắt đầu gửi** đưa ra hướng dẫn cài đặt cụ thể thay vì chỉ để lộ traceback `No module named 'cryptography'`.
- `run.bat`, `send.bat`, `run.sh` và `send.sh` tự kiểm tra thư viện TLS trong virtual environment; nếu thiếu, chúng thử cài lại dependencies từ `requirements.txt` trước khi chạy.
- Chạy `install.bat` sau khi cập nhật source để đồng bộ toàn bộ gói phụ thuộc. Trình chạy tự sửa dependency chỉ kiểm tra gói `cryptography`; các lỗi cài đặt khác vẫn cần chạy lại installer.

### Android: giữ camera khi quay về màn hình chính

- `StreamingService` là foreground service độc lập với Activity; `onStop()` không gọi `stopStreamingNow()`.
- Khi Activity về nền, Preview Surface được tháo và camera graph chuyển sang **ImageAnalysis-only**. Như vậy CameraX không còn giữ một Preview use-case gắn với Surface của Activity đã bị hủy.
- Khi mở WiCam lại, Preview use-case được gắn lại cùng ImageAnalysis.
- Watchdog kiểm tra trạng thái camera khi có viewer video. Nếu không có frame mới trong thời gian giới hạn, service thử bind lại camera graph mà không dừng microphone hoặc máy chủ. Timestamp được chia sẻ an toàn giữa camera executor và main thread.
- CameraX callback được kiểm tra `streaming` trước khi bind để tránh khởi tạo camera muộn sau khi người dùng đã dừng phát.
- Đây là cơ chế phục hồi ở tầng ứng dụng. Hành vi nền vẫn phụ thuộc Android, quyền camera/microphone, chính sách pin và firmware của từng hãng; cần thử trên thiết bị thật.

### Mã hóa và tín hiệu

- Video, âm thanh, ghép đôi, session polling và tín hiệu đảo chiều `/session`/`/switch` đi qua **HTTPS/TLS**.
- TLS yêu cầu tối thiểu **TLS 1.2**. Android dùng cặp khóa/chứng chỉ trong Android Keystore; Windows tạo chứng chỉ EC tự ký và lưu trong `~/.wicam-tls/`.
- Mỗi lần ghép đôi tạo nonce ngẫu nhiên 128-bit. Từ nonce và DER certificate của TLS, hai đầu độc lập tạo một bộ bốn mã phiên mới; màn hình thiết bị phát đánh dấu `◆`, thiết bị nhận chọn mã khác biệt tương ứng. Challenge hết hạn sau 60 giây và chỉ được xác minh một lần.
- Challenge mới được dùng cho cả Wi-Fi, USB ADB, Android Receiver và các trang ghép đôi trong trình duyệt. Trang trình duyệt không còn gửi PIN trực tiếp; phải tạo nonce, chọn mã phiên, xác minh challenge rồi mới gửi PIN.
- Windows pin chính xác DER certificate trước khi gửi dữ liệu ghép đôi. Android Receiver cũng pin certificate TLS khi nhận kết nối từ Windows. USB ADB yêu cầu thêm trạng thái ADB `device` đã được người dùng ủy quyền RSA; sau đó vẫn phải qua TLS pinning, challenge và PIN như Wi-Fi.
- PIN ghép đôi là mã 6 chữ số dùng một lần, có thời hạn và giới hạn số lần thử. Sau khi ghép đôi, access token phiên được trao qua TLS và dùng cho endpoint video/audio/control.
- Thử thách bốn mã là bước kiểm tra trực quan có người dùng tham gia, không thay thế TLS pinning hoặc PIN và không nên được xem là cơ chế mật mã độc lập.
- UDP discovery chỉ phát thông tin khám phá tối thiểu (tên thiết bị, IP, cổng và cờ yêu cầu ghép đôi). Discovery không chứa PIN, session token hay nội dung media. PIN không được gửi qua UDP.
- OBS relay trên Windows chỉ bind `127.0.0.1` vì Browser Source cục bộ không cần phơi endpoint relay ra LAN. Luồng giữa điện thoại và WiCam vẫn được mã hóa; relay loopback trên cùng máy là HTTP.
- Android tắt `usesCleartextTraffic` cho các kết nối ứng dụng. Server vẫn có thể trả redirect cho client nhập nhầm `http://`; nội dung video/audio không được phục vụ qua HTTP.

## WiCam Connect Core v1 · prototype giai đoạn 1

Source này bổ sung lớp ghép nối QR theo hướng tương thích ngược:

- Windows hiển thị mã QR ngắn hạn trong mục **Kết nối nhanh bằng QR** khi đã tìm thấy điện thoại qua Wi-Fi.
- Android chọn **Quét QR từ WiCam PC**, quét mã và xác nhận tên máy tính trước khi cho phép ghép đôi.
- Lời mời QR hết hạn sau 120 giây, dùng một lần, chỉ chứa endpoint LAN, fingerprint TLS, ID cài đặt desktop và ticket ngẫu nhiên 128-bit. Không chứa PIN, session token hoặc khóa riêng.
- Windows vẫn lấy chứng chỉ từ kết nối TLS thật và so fingerprint với QR trước khi gửi dữ liệu. Thử thách bốn mã hiện có vẫn bắt buộc.
- USB ADB và APK cũ tiếp tục dùng ghép đôi PIN hiện tại. QR trong giai đoạn 1 chỉ bật cho Wi-Fi LAN.
- Danh tính desktop là UUID cài đặt, không phải khóa xác thực. Ticket chờ và phê duyệt được giữ trong RAM, mất khi service khởi động lại. Kết nối lại đáng tin cậy và danh sách thiết bị đã lưu sẽ được hoàn thiện ở giai đoạn sau.

Hợp đồng dữ liệu: [`protocol/WICAM_CONNECT_CORE_V1.md`](protocol/WICAM_CONNECT_CORE_V1.md) và [`protocol/WICAM_CONNECT_INVITE_V1.schema.json`](protocol/WICAM_CONNECT_INVITE_V1.schema.json).

Đây là phần triển khai thử nghiệm của Connect Core, không thay đổi phiên bản phát hành. Android Gradle build và kiểm thử trên thiết bị thật vẫn cần được chạy trước khi coi QR flow là đã xác minh hoàn chỉnh.

## Kiến trúc

```text
Android camera + microphone
        │
        ├── USB ADB port-forward ─┐
        └── Wi-Fi LAN ────────────┤
                                  ▼
                         TLS + one-time PIN
                                  │
                           WiCam Windows
                                  │
              ┌───────────────────┴──────────────────┐
              ▼                                      ▼
      Live preview / audio                    OBS Browser Source
                                                     │
                                              OBS Virtual Camera
                                                     │
                                      Discord / Zoom / Meet / Teams...
```

WiCam không ghi trực tiếp vào OBS Virtual Camera bằng `pyvirtualcam`. OBS quản lý thiết bị ảo của chính OBS: thêm Browser Source bằng URL WiCam, rồi nhấn **Start Virtual Camera**.

## Android

### Quyền và chạy nền

- Camera là quyền bắt buộc để phát hình.
- Microphone và thông báo là quyền tùy chọn; từ chối microphone không ngăn camera chạy.
- Hãy bắt đầu phát khi Activity đang hiển thị. Android 14+ giới hạn việc khởi chạy camera foreground service từ nền.
- Muốn giữ phát ổn định khi đưa app về Home, cho phép WiCam chạy nền/không tối ưu pin nếu hệ điều hành của máy có chính sách giới hạn mạnh.
- Không dùng **Force stop** nếu muốn phiên phát tiếp tục. Force stop chủ động dừng ứng dụng và service.

### Chất lượng

Các preset hiện có: 480p24, 360p24, 540p24, 720p24, 720p30 và 1080p20. Adaptive Quality có thể tự giảm FPS/JPEG quality khi encode quá tải. Windows preview mặc định 854×480/15 FPS; việc này không giới hạn luồng gốc OBS.

## Chế độ chỉ truyền âm thanh

- Trên Android, đổi từ **Camera + microphone** sang **Chỉ truyền âm thanh** trước khi bắt đầu phát. Chế độ này yêu cầu quyền microphone, không khởi tạo CameraX và không cung cấp URL video/OBS. Microphone là bắt buộc trong chế độ này.
- Trên Windows, chọn thiết bị output và bật **Truyền mic điện thoại tới thiết bị này** trước khi ghép đôi. WiCam nhận PCM qua TLS và phát vào thiết bị âm thanh đã chọn.
- Chế độ Audio Only hiện dành cho Android gửi sang Windows. Trình duyệt/OBS không nhận luồng âm thanh-only; dùng WiCam Windows để nhận audio.

## Kết nối khác mạng

Kết nối trực tiếp giữa hai mạng khác nhau **chưa được bật trong 1.6.4**. Tính năng này cần signaling/rendezvous và STUN/TURN hoặc relay, cấu hình máy chủ công khai, xác thực danh tính và cơ chế chống lạm dụng/băng thông. Source hiện không có dịch vụ relay do WiCam quản lý, nên không tự mở cổng router, không dùng relay công cộng không rõ nguồn và không giả lập trạng thái đã kết nối. Khi có hạ tầng phù hợp mới có thể bổ sung mà vẫn giữ TLS pinning và challenge.

## Windows

### Cài đặt

Yêu cầu Python 3.10+ và Internet lần đầu để cài dependencies.

1. Giải nén source.
2. Chạy `windows/install.bat`.
3. Chạy `windows/run.bat`.

Dependencies chính: OpenCV, NumPy, Pillow, SoundDevice và `cryptography`. Nếu nhấn **Gửi** mà máy thiếu `cryptography`, launcher sẽ thử cài lại gói từ requirements. Nếu tự chạy `pc_client.py` trực tiếp, dùng lệnh:

```powershell
cd windows
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### Gửi webcam từ Windows

Mở tab **Gửi**, chọn camera và bật microphone nếu cần, sau đó nhấn **Bắt đầu gửi**. Trên thiết bị nhận, mở WiCam, nhập IP/PIN và xác nhận mã bảo mật. Chứng chỉ được giữ tại `~/.wicam-tls/`; xóa thư mục này sẽ tạo identity TLS mới và cần xác minh mã mới ở đầu bên kia.

### Nhận camera Android

1. Mở WiCam trên Android và bắt đầu phát.
2. Chọn **Tự động (USB ưu tiên)**, **USB · ADB** hoặc **Wi-Fi**.
3. Nhập PIN 6 số hiện trên điện thoại.
4. So sánh mã bảo mật hiển thị ở cả hai thiết bị trước khi xác nhận.
5. Chọn thiết bị âm thanh đầu ra nếu muốn nghe microphone điện thoại trên PC.

USB ADB yêu cầu bật USB debugging và chấp nhận RSA authorization trên điện thoại. Windows ưu tiên giữ cổng ổn định bằng `adb forward --no-rebind tcp:8765 tcp:8765`; nếu cổng đó đã được dùng, WiCam chuyển sang cổng cục bộ động với `adb forward tcp:0 tcp:8765`. Khi ngắt kết nối, chỉ forwarding do WiCam tạo mới bị gỡ, không chạy `adb forward --remove-all`.

## OBS

1. Ghép đôi điện thoại trong WiCam Windows.
2. Nhấn **Sao chép URL OBS**.
3. Trong OBS, chọn **Sources → + → Browser**, dán URL. URL Browser Source có token phiên và chỉ dùng sau khi ghép đôi.

Trang ghép đôi trong trình duyệt yêu cầu tạo challenge 4 mã và nhập PIN sau khi đối chiếu dấu `◆` trên thiết bị phát. Do certificate tự ký, trình duyệt có thể hiển thị cảnh báo TLS lần đầu; chỉ tiếp tục nếu bạn xác nhận đúng thiết bị và mạng tin cậy. Không chia sẻ URL có `token=`.
4. Chọn kích thước canvas phù hợp và nhấn **Start Virtual Camera**.
5. Trong Discord/Zoom/Meet, chọn **OBS Virtual Camera**.

Xem thêm [`OBS-SETUP.md`](OBS-SETUP.md).

## Bảo mật và lưu ý

- Chỉ dùng trên mạng/thiết bị bạn kiểm soát. Không gửi PIN hoặc token cho người khác.
- Trong mỗi lần ghép đôi, đối chiếu bốn mã mới trên cả hai thiết bị và chọn mã được đánh dấu `◆`. Nếu bốn lựa chọn khác nhau giữa hai bên, hãy hủy; không xác nhận chỉ vì PIN có vẻ hợp lệ.
- Session token xuất hiện trong URL nội bộ và được bảo vệ bằng TLS. Không đăng URL có token lên nơi công khai hoặc chia sẻ screenshot chứa URL đó. URL token cũ không còn là phương thức ghép đôi; hãy tạo một phiên mới bằng challenge + PIN.
- Discovery UDP là broadcast nội mạng, không truyền dữ liệu media hay thông tin ghép đôi bí mật.
- Nếu chứng chỉ trên một thiết bị thay đổi ngoài ý muốn, hủy kết nối và ghép đôi lại sau khi xác minh thiết bị.

## Build Android

Yêu cầu: JDK 17, Android SDK Platform 36, Build Tools 36.0.0 và Gradle 8.13. Android project dùng Android Gradle Plugin 8.13.2 và Kotlin 2.3.10.

```bash
gradle --project-dir android :app:assembleDebug
gradle --project-dir android :app:testDebugUnitTest
gradle --project-dir android :app:lintDebug
```

Workflow `.github/workflows/ci.yml` chạy build, unit tests, lint và matrix kiểm thử Python trên Windows/macOS/Linux. Trước khi build release, workflow kiểm tra đủ bốn secrets ký APK (`KEYSTORE_BASE64`, `KEYSTORE_PASSWORD`, `KEY_ALIAS`, `KEY_PASSWORD`) và xác minh keystore/alias bằng `keytool`. Nếu không cấu hình keystore, workflow chỉ tạo APK artifact debug và không phát hành Release; điều này tránh đẩy APK debug ký bằng khóa tạm thời không thể cập nhật ổn định.

## Kiểm thử

```bash
cd windows
python -m compileall -q .
python -m pytest -q tests
```

Bộ test Python bao gồm TLS pinning/ghép đôi/video/audio, MJPEG parser, USB ADB, kiểm tra source regression, trình cập nhật và release workflow. Source 1.6.4 được kiểm tra bằng bộ regression Windows/Python, gồm TLS pinning, challenge phiên, video/audio, parser MJPEG, USB ADB, updater, UI source regressions và release workflow; kết quả cụ thể được ghi trong ghi chú 1.6.4 đi kèm.

**Giới hạn xác nhận:** môi trường chỉnh sửa source không có Android SDK/Gradle, không có thiết bị Android, Windows desktop session hoặc OBS. Vì vậy có thể xác nhận cú pháp Python, test Python, YAML/XML và cấu trúc source; chưa thể tuyên bố APK đã build thành công hoặc xác nhận camera nền/USB/Wi-Fi/mic/OBS chạy hoàn hảo trên phần cứng. Cần GitHub Actions và thử nghiệm thiết bị thật trước khi gọi đây là bản phát hành ổn định.

## Repository

- GitHub: https://github.com/Hero-Entertainment114/WiCam
- Releases: https://github.com/Hero-Entertainment114/WiCam/releases

### Build hotfix (Updater.kt)

The release updater uses `AtomicBoolean` for its download-cancel flag. Do not annotate a local variable with `@Volatile`; Kotlin only permits that annotation on supported backing fields. The UI cancel callback sets the flag and the download worker polls it.
