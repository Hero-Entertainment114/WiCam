# WiCam 1.2.1 · USB Direct + Wi-Fi · OBS / Multi-app output

WiCam biến camera Android thành nguồn webcam qua USB ADB hoặc Wi-Fi nội bộ. Đường xuất webcam khuyến nghị là:

**WiCam Android → OBS Browser Source → OBS Virtual Camera → Discord / Zalo PC / TikTok LIVE Studio / Messenger web / Zoom / Meet / Teams**

Project giữ nguyên `versionName = 1.2.1` trong đợt sửa hiệu năng này. Chưa tăng phiên bản vì vẫn cần GitHub Actions và thiết bị thật để xác nhận end-to-end.

## Những điểm đã sửa trong source

### Video mượt và ít trễ hơn

- Android dùng `ResolutionSelector` để yêu cầu đúng hoặc gần nhất với preset 16:9, ưu tiên độ phân giải thấp hơn thay vì vô tình nhận một độ phân giải cao gây quá tải.
- Preset mặc định: **480p / 24 FPS**. Có 360p24, 540p24, 720p24 và 1080p15 để chọn theo thiết bị.
- Chế độ Adaptive Quality theo dõi thời gian JPEG encode; khi máy quá tải, WiCam giảm dần FPS hiệu dụng và JPEG quality, rồi tăng lại từng bước khi tải ổn định.
- Điện thoại hiển thị FPS nguồn, thời gian encode và JPEG quality để người dùng nhận biết khi máy đang quá tải.
- Chỉ JPEG-encode khi có ít nhất một HTTP video client thực sự nhận stream. Mở app nhưng chưa có PC/OBS nhận hình sẽ không tiêu hao CPU để mã hóa frame vô ích.
- Dùng lại scratch buffers NV21 và `ByteArrayOutputStream` trên camera executor để giảm cấp phát bộ nhớ lặp lại từng frame.
- Giữ `STRATEGY_KEEP_ONLY_LATEST`; không tích lũy hàng dài các frame cũ.
- Windows đọc từng multipart JPEG trực tiếp thay vì `cv2.VideoCapture`, tránh hàng đợi FFmpeg ẩn. Chỉ giải mã những frame cần cho preview Tk, OBS nhận trực tiếp nguồn MJPEG ở tốc độ nguồn.
- Windows preview mặc định 854×480 / 15 FPS để giảm tải cho CPU tích hợp; có thể tăng tới 30 FPS. OBS Browser Source vẫn nhận luồng gốc trực tiếp, không bị giới hạn theo preview.
- OBS Browser Source tự yêu cầu lại stream sau khi kết nối MJPEG bị đóng, hỗ trợ phục hồi khi Wi-Fi chập chờn.


### Ghép đôi, giao diện và đo hiệu năng (đợt nâng cấp tiếp theo)

- Chuyển việc tạo phiên ghép đôi sang một callback nguyên tử: xác định địa chỉ LAN, xác thực PIN một lần, xoay PIN và trả về ba URL trong cùng một thao tác. Loại bỏ hai callback riêng rẽ để tránh lệch trạng thái.
- Windows kiểm tra `/health` trước để phân biệt lỗi mạng/firewall với lỗi PIN; Android trả health JSON không chứa token.
- Windows xác thực cờ `paired=true`, kiểm tra host/cổng/endpoint và yêu cầu cả ba URL dùng cùng một access token.
- Android hiển thị hướng dẫn rõ ngay dưới PIN; màn hình được đặt trong ScrollView và khung preview có chiều cao cố định để dùng được trên điện thoại màn hình thấp.
- Bổ sung camera-input FPS bên cạnh FPS đã encode. Adaptive Quality giảm FPS/ JPEG khi thời gian encode vượt ngân sách hoặc FPS đầu ra thấp bất thường dù camera đầu vào vẫn đủ khung hình.
- Bổ sung preset 720p30 và nâng chất lượng JPEG của các preset 540p/720p/1080p; giữ mặc định cân bằng 480p24.

### Giữ kết nối khi đưa Android về màn hình chính

- Camera chạy trong `LifecycleService` dạng foreground service; Activity không dừng service khi `onStop`.
- `onStop` chỉ tháo Surface preview. Không gọi `unbindAll()` hoặc bind lại toàn bộ camera mỗi lần về Home.
- Khi Activity quay lại, Preview surface được gắn lại vào use-case đang có; chỉ bind lại nếu Preview trước đó chưa được đưa vào camera graph.
- Giữ CPU WakeLock và Wi-Fi high-performance lock trong lúc phát; nhả cả hai khi dừng.
- OBS Browser Source có cơ chế retry nếu TCP/MJPEG bị ngắt.
- Android/OEM vẫn có thể kill tiến trình vì quản lý pin riêng. Nếu xảy ra, đặt WiCam thành Battery usage: Unrestricted/Don't optimize. Không force-stop ứng dụng. Trên Android 14+, camera foreground service phải được khởi chạy khi Activity đang hiển thị và đã cấp quyền Camera.

### Đầu ra nhiều ứng dụng

- Không dùng `pyvirtualcam` để ghi thẳng vào OBS Virtual Camera. OBS Virtual Camera là đầu ra do OBS quản lý; không nên mở nó đồng thời theo hai hướng.
- Windows receiver sao chép URL trang Browser Source. Thêm URL đó vào OBS bằng **Sources → + → Browser**, sau đó nhấn **Start Virtual Camera**.
- Các ứng dụng Windows có bộ chọn webcam có thể chọn `OBS Virtual Camera`. Độ tương thích của Zalo/Messenger tùy phiên bản app; TikTok LIVE Manager hỗ trợ OBS Virtual Camera. Xem `OBS-SETUP.md`.
- Microphone điện thoại dùng PCM16 mono với sample rate tự chọn theo thiết bị: ưu tiên 48 kHz, dự phòng 44.1/32/16 kHz. Windows đọc sample rate từ HTTP header thay vì giả định 16 kHz.
- Audio history được giới hạn khoảng 240 ms để không tích lũy âm thanh cũ khi PC chậm.
- Microphone điện thoại vẫn dùng đường riêng qua VB-CABLE: WiCam Windows phát ra `CABLE Input`, ứng dụng họp/chat chọn `CABLE Output` làm microphone.

### Giữ nguyên các lỗi cũ đã sửa

- Kotlin JVM target dùng `compilerOptions` (JVM 17), không quay lại `kotlinOptions`.
- SDK workflow dùng `android-actions/setup-android@v4`; chỉ cài platform/build-tools cụ thể, không yêu cầu package `tools` đã lỗi.
- Xin quyền Android qua `ActivityResultContracts.RequestMultiplePermissions`, không dùng callback override cũ.
- `StreamingService.startMicrophone()` kiểm tra trực tiếp `RECORD_AUDIO` trước khi tạo `AudioRecord`, đồng thời xử lý `SecurityException` và giải phóng recorder.
- Windows audio tự reconnect nếu microphone bị tắt/bật hoặc mạng mất.
- MJPEG parser giới hạn dung lượng frame, kiểm tra `Content-Length`, xử lý stream bị cắt; worker video dùng cancellation token riêng cho từng phiên.
- Pairing PIN một lần, hết hạn và có giới hạn thử lại; sau khi ghép đôi thành công, điện thoại tự xoay PIN mới cho phiên tiếp theo. Windows xác thực PIN trong worker thread, kiểm tra các endpoint trả về phải cùng host/cổng với điện thoại đã tìm thấy, và báo rõ thành công/thất bại.
- URL OBS Browser Source được trả về trực tiếp trong kết quả pair; Windows không còn tự suy đoán endpoint từ URL video.
- Windows hiển thị FPS/bitrate nhận thực tế và dùng preview queue một frame để bỏ frame cũ thay vì làm chậm luồng mới.

## Build

Yêu cầu Android: JDK 17, Android SDK Platform 36, Build Tools 36.0.0, Gradle 8.13. Mở thư mục `android` trong Android Studio hoặc push lên GitHub để chạy `.github/workflows/ci.yml`.

Windows: vào `windows`, chạy `install.bat`, sau đó `run.bat`.

## Kiểm thử đã thực hiện tại môi trường hiện tại

```bash
python -m compileall -q windows
python -m pytest -q windows/tests
```

Kết quả: **51 tests passed**. Đã kiểm tra cú pháp YAML workflow, parse Android XML và các regression sentinel cho lỗi đã sửa trước đây. Không có Android SDK/Gradle hoặc thiết bị Android/OBS trong môi trường này, nên chưa thể xác nhận Kotlin compile, Android Lint, phát camera khi khóa màn hình, hay OBS Virtual Camera end-to-end. Chỉ coi bản này là source candidate cho tới khi GitHub CI và thử nghiệm thiết bị thật đều đạt.

## USB Direct Mode (ADB port forwarding)

WiCam supports an optional USB transport alongside the existing Wi-Fi transport. The Android server still listens on its existing local TCP port `8765`; Windows first requests a stable host port `8765` using `--no-rebind`, then falls back to ADB's `tcp:0` allocator if that port is already occupied. It forwards the selected host port to the phone's `tcp:8765`.

### Requirements

1. Install the official Android SDK Platform-Tools on Windows: https://developer.android.com/tools/releases/platform-tools
2. Enable Developer options and USB debugging on the Android phone.
3. Connect a USB data cable, unlock the phone, and accept the computer's RSA authorization prompt.
4. Start WiCam Android and press Start Streaming before pairing from Windows.

WiCam Windows discovers physical USB ADB devices and first requests the stable mapping `adb forward --no-rebind tcp:8765 tcp:8765`. If the PC port `8765` is already occupied, it falls back to ADB `tcp:0` allocation and pairs through `http://127.0.0.1:<allocated-port>`; otherwise the URL is `http://127.0.0.1:8765`. The Android pairing response uses the validated request Host header, so the returned video/audio/OBS URLs stay on the USB tunnel instead of incorrectly pointing at a Wi-Fi IP. The stable-port preference also keeps the OBS Browser Source URL consistent across normal reconnects. On disconnect or application exit, WiCam removes only the exact forwarding it created. It does not enable TCP/IP debugging or run `adb forward --remove-all`.

### Connection modes

- **Auto (USB first):** finds USB ADB devices first, then Wi-Fi devices.
- **USB · ADB:** only scans physical USB ADB devices. It does not require the phone and PC to share Wi-Fi.
- **Wi-Fi:** retains the original UDP discovery flow.

If an ADB device is shown as `unauthorized`, unlock the phone and accept the RSA prompt, then search again. If ADB is not found, add the SDK `platform-tools` folder to PATH or set `WICAM_ADB_PATH` to the full `adb.exe` path.

ADB port-forwarding reference: https://developer.android.com/tools/adb#forwardports

## Update check and refreshed interface
See `AUTO-UPDATE-AND-UI.md`. Windows can check the latest GitHub Release and open its official page after confirmation. Android's update button opens the Releases page; installation remains user-confirmed by Android.

### Automatic APK publishing
Every successful push to `main` or `master` runs the Android build, Android unit tests/lint, and Windows receiver checks. When all checks pass, GitHub Actions creates or updates the Release matching `versionName` in `android/app/build.gradle.kts`, uploads `WiCam-debug.apk` plus `SHA256SUMS.txt`, and moves the matching `vX.Y.Z` tag to the validated commit. Pull requests do not publish. The same version Release is intentionally a rolling build while that version is under development; increase `versionName` only when the next app version is ready.
