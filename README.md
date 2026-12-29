# WiCam 1.2.1

Dùng camera và microphone điện thoại Android làm webcam/microphone cho máy tính qua Wi-Fi nội bộ.

## Thay đổi trong 1.2.1

- **Sửa lỗi 1.2.1:** microphone tự dọn trạng thái khi AudioRecord gặp lỗi; PC tự kết nối lại audio khi điện thoại bật/tắt mic hoặc mạng gián đoạn; máy chủ đóng các socket client đang hoạt động khi dừng để tránh luồng treo; mã ghép đôi không bị tiêu thụ nếu chưa tạo được địa chỉ LAN.
- **Ghép đôi bằng mã 6 chữ số:** UDP discovery chỉ trả tên thiết bị và địa chỉ LAN, không còn phát tán access token. PC phải nhập mã đang hiển thị trên điện thoại để nhận URL có token.
- **Mã ghép đôi dùng một lần:** có hiệu lực 10 phút; sau 5 lần nhập sai, ghép đôi tạm khóa 30 giây. Nút *Tạo mã ghép đôi mới* trên điện thoại tạo mã khác.
- **Audio buffer có giới hạn:** giữ tối đa 75 gói PCM (khoảng 1,5 giây). Khi PC/Wi-Fi chậm, gói cũ bị loại bỏ thay vì làm độ trễ tăng mãi.
- **Audio stream có trạng thái rõ ràng:** PC nhận HTTP 409 nếu microphone điện thoại đang tắt; định dạng được khai báo rõ là PCM signed 16-bit little-endian, mono, 16 kHz.
- **Giới hạn client:** HTTP server nhận tối đa 4 client đồng thời để tránh tạo thread không giới hạn.
- **Điều khiển camera:** có nút Bắt đầu/Dừng phát lại; đổi chất lượng hoặc camera khi đã dừng không tự bật camera ngoài ý muốn.
- **Rotation:** camera cập nhật hướng theo màn hình điện thoại thay vì cố định một hướng.
- **PC client:** timeout mở/đọc video; audio tự thử kết nối lại khi mic điện thoại được bật hoặc mạng chập chờn; hủy luồng theo từng phiên để tránh hai worker audio chồng nhau; đóng socket/capture khi ngắt.
- **Hình ảnh PC:** giữ đúng tỷ lệ khung hình khi đổi sang 640×480, thêm viền đen thay vì kéo méo; xóa frame cũ khỏi preview khi ngắt.
- **Android service:** dừng sạch tài nguyên, nhả WakeLock, đóng các socket đang kết nối và có thể khởi động lại khi Activity còn bind.
- **Build Android:** Kotlin Gradle Plugin 2.3.10, Android Gradle Plugin 8.13.2, Gradle 8.13 và CameraX 1.6.2.

## 1. Build ứng dụng Android

Yêu cầu:

- Android Studio phiên bản hỗ trợ Android Gradle Plugin 8.13.x.
- JDK 17.
- Android SDK Platform 36 và Build Tools 35.0.0 trở lên.
- Gradle 8.13.

Project dùng Android Gradle Plugin 8.13.2, Kotlin 2.3.10, CameraX 1.6.2, `minSdk 26` và `targetSdk 35`. Dự án chưa kèm Gradle Wrapper JAR/script; có thể mở thư mục `android` bằng Android Studio đã cài Gradle tương thích, hoặc tạo wrapper bằng Gradle 8.13 tại thư mục này.

Build APK trong Android Studio:

1. Mở thư mục `android`.
2. Chọn Gradle JDK là JDK 17 và chờ Gradle Sync.
3. Chọn **Build > Build Bundle(s) / APK(s) > Build APK(s)**.
4. Cài APK debug lên điện thoại Android.
5. Mở WiCam và cấp quyền Camera. Cấp Microphone nếu muốn gửi tiếng; cho phép Notification để thấy trạng thái phiên phát.
6. Bấm **Bắt đầu phát** nếu dịch vụ đang dừng.

### Chạy nền

WiCam dùng Foreground Service cho camera/microphone và giữ partial CPU WakeLock trong phiên phát. Hãy khởi động phiên khi Activity đang hiển thị. Android 14+ áp dụng giới hạn while-in-use cho camera/microphone; app không tự khởi chạy camera/mic từ nền hoặc sau reboot. Một số hãng có thể vẫn giới hạn ứng dụng nền bằng chế độ tiết kiệm pin. WakeLock làm pin tiêu hao nhanh hơn.

## 2. Cài bộ nhận Windows

Yêu cầu: Windows 10/11 và Python 3.10+ 64-bit.

1. Vào `windows` và chạy `install.bat`.
2. Cài OBS Studio nếu muốn dùng OBS Virtual Camera.
3. Chạy `run.bat`.
4. Nhấn **Tìm điện thoại trong Wi-Fi**.
5. Chọn điện thoại được tìm thấy, nhập mã 6 chữ số đang hiển thị trên WiCam Android.
6. Nhấn **Kết nối**. Chọn **OBS Virtual Camera** trong Discord, Zoom, Google Meet hoặc ứng dụng khác.

Nếu tự tìm không thấy thiết bị, hãy kiểm tra cả hai thiết bị cùng Wi-Fi, tắt VPN để thử, cho phép Python qua Windows Firewall trên mạng Private và kiểm tra router không bật AP/client isolation. Có thể nhập URL có token đã sao chép từ điện thoại để kết nối thủ công.

## 3. Gửi microphone điện thoại vào PC

Để Discord/Zoom nhìn thấy âm thanh điện thoại như microphone, Windows cần thiết bị audio loopback ảo:

1. Cài [VB-CABLE](https://vb-audio.com/Cable/).
2. Trong WiCam Android, bật microphone.
3. Trong WiCam Windows, đánh dấu **Truyền microphone điện thoại tới PC** và chọn **CABLE Input**.
4. Trong Discord/Zoom, chọn **CABLE Output** làm microphone.

Muốn nghe âm thanh qua tai nghe/loa PC thì chọn thiết bị output thông thường thay vì CABLE Input.

## 4. Giao thức mạng

- TCP `8765`: ghép đôi, luồng MJPEG, audio PCM.
- UDP `8766`: discovery trong LAN.
- Video: MJPEG/JPEG.
- Audio: PCM s16le, mono, 16 kHz, chunked HTTP.
- Chỉ cho phép tối đa 4 kết nối HTTP đồng thời.

Không mở port ra Internet, không cấu hình port forwarding và không dùng trên Wi-Fi công cộng. Pairing code chỉ dùng một lần và hết hạn sau 10 phút; dù vậy, dữ liệu HTTP trong LAN chưa được mã hóa TLS, nên người có khả năng nghe lén mạng vẫn có thể quan sát quá trình ghép đôi hoặc luồng truyền. Chỉ dùng trên mạng đáng tin cậy.

## 5. Cấu trúc

- `android/`: ứng dụng Android CameraX, foreground service, HTTP MJPEG/audio và UDP discovery.
- `windows/pc_client.py`: bộ nhận video, xem trước, xuất webcam ảo và phát audio.
- `windows/install.bat`, `windows/run.bat`: cài và chạy trên Windows.
- `windows/install.sh`, `windows/run.sh`: script thử nghiệm cho macOS/Linux.

## 6. Kiểm tra và giới hạn

Đã kiểm tra trong môi trường phát triển:

- Python syntax compile và import module.
- Android Manifest và styles XML parse.
- Cấu trúc Gradle, phiên bản plugin và dependency.
- Mô phỏng nhánh PC audio: HTTP 409 khi mic tắt → tự thử lại → nhận PCM khi mic được bật.
- Kiểm tra resize 16:9 sang 4:3: giữ tỷ lệ, không kéo méo.
- Cấu trúc ZIP và các tài nguyên được đóng gói.

Chưa thể xác nhận build APK hoặc Kotlin compile đầy đủ vì môi trường không có Android SDK/Gradle và classpath AndroidX. Camera/microphone chạy nền, ghép đôi end-to-end, OBS Virtual Camera và VB-CABLE vẫn cần thiết bị thật để kiểm thử. Windows là nền tảng desktop chính; nhánh macOS/Linux chưa được kiểm thử thực tế. WiCam hiện chỉ có app phát Android, chưa có iOS.


## Build fix (1.2.1)

The Android app configures Kotlin's JVM target using the typed `kotlin.compilerOptions` DSL (`JvmTarget.JVM_17`). This replaces the removed `android.kotlinOptions { jvmTarget = "17" }` form required by Kotlin Gradle Plugin 2.3.x. Java compile compatibility remains set to Java 17.

From Android Studio, sync the `android` project and run **Build > Make Project** or **Build > Build APK(s)**. The project version remains 1.2.1 because this is a build correction, not a feature release.

## 7. Build APK and run checks on GitHub

The repository includes a GitHub Actions workflow at `.github/workflows/ci.yml`.
It automatically runs on every push and pull request, and can also be started
manually from the **Actions** tab.

The workflow:

1. Installs JDK 17, Android SDK Platform 36, Build Tools 36.0.0 and Gradle 8.13.
2. Builds the Android debug APK with `:app:assembleDebug`.
3. Runs `:app:testDebugUnitTest` and `:app:lintDebug`.
4. Installs the Windows receiver dependencies, compiles Python sources and runs
   automated image-resize tests.
5. Uploads `WiCam-debug-apk` when all Android build checks pass. The artifact is
   available on the workflow run for 14 days. Android build reports are uploaded
   separately when the Android job fails.

### Add this project to GitHub

1. Create an empty repository on GitHub.
2. Extract this ZIP and open the `WiCam` folder.
3. Upload the *contents* of `WiCam` to the repository root, keeping hidden files
   and folders such as `.github` (the repository root must contain `.github/`,
   `android/` and `windows/`). GitHub Desktop or `git push` is recommended for
   preserving hidden files.
4. Open the repository's **Actions** tab. Enable Actions if GitHub asks.
5. Push a commit, open a pull request, or run **WiCam CI → Run workflow**.
6. Open the completed run and download the `WiCam-debug-apk` artifact.

### Important build details

- This Android project intentionally uses the fixed Gradle version installed by
  the workflow (`8.13`) because the source archive does not include the binary
  Gradle Wrapper JAR. This avoids adding an unverifiable or incomplete wrapper.
- Android Gradle Plugin 8.13.2 requires Gradle 8.13 and JDK 17. Kotlin Gradle
  Plugin 2.3.10 is within its published compatibility range. The Kotlin target
  is configured through the typed `compilerOptions` DSL for JVM 17.
- The generated APK is an **unsigned debug APK** intended for testing. It is not
  a production/release-signed APK. Do not put signing passwords or keystores in
  the repository. A signed release workflow should be added separately using
  GitHub Actions Secrets after the debug build passes.
- Dependabot checks GitHub Actions, Gradle and Python dependency updates weekly.
  Its update pull requests are reviewed and validated by the same CI workflow;
  they are not automatically merged.

### Reading CI failures

- **Gradle/Kotlin error:** open the `Android APK, tests and lint` job and find the
  first `e:` compiler message or `Execution failed for task` section. Download
  `WiCam-Android-build-reports` when the job uploads it.
- **Android SDK error:** verify the SDK package installation step and compile SDK
  36 configuration.
- **Python dependency/test error:** open `Windows receiver checks` and inspect
  the pip install, `compileall`, or pytest step.
- When reporting a failure, include the failing step and relevant log lines.
  Remove access-token URLs, pairing codes and private network details first.
