# WiCam 1.2.1 - Audit & sửa lỗi

## Phạm vi

Đã rà soát project Android và bộ nhận Windows từ source 1.1.0/1.2.0, chỉnh sửa các lỗi có thể xử lý bằng kiểm tra mã nguồn và kiểm thử mô phỏng.

## Lỗi đã phát hiện và sửa

1. **Audio Android không tự đồng bộ trạng thái khi AudioRecord lỗi.** Worker có thể dừng nhưng `micEnabled` vẫn giữ `true`, làm UI/HTTP endpoint báo sai trạng thái. Đã thêm xử lý kết thúc worker trên main thread, dọn AudioRecord, xóa audio queue và hạ foreground service type về camera-only.
2. **PC không tự phục hồi audio.** HTTP 409 khi điện thoại đang tắt mic khiến worker thoát. Đã chuyển sang retry có backoff ngắn, đóng HTTPError response và tự kết nối lại khi mic bật hoặc mạng trở lại.
3. **Race khi ngắt rồi kết nối lại audio.** Event dùng chung có thể bị clear bởi phiên mới trong lúc worker cũ còn sống. Đã cấp cancellation event riêng cho từng phiên audio.
4. **Socket client có thể bị treo khi server dừng.** Đã theo dõi socket đang mở và đóng chúng khi dừng MJPEG server.
5. **Ghép đôi có thể tiêu thụ PIN dù không tạo được URL LAN.** Đã kiểm tra dữ liệu ghép đôi trước khi đánh dấu PIN là đã dùng.
6. **Dừng dịch vụ chưa dọn trọn tài nguyên.** Đã xóa frame cuối, unbind camera, xóa use case, đóng server, nhả WakeLock và gọi `stopSelf()` để service idle có thể được hủy sau khi unbind.
7. **UI Android không đồng bộ mic sau khi dừng/khởi động lại.** Đã reset nút microphone khi dừng, refresh trạng thái sau khi start và đọc trạng thái mic trực tiếp từ service khi bật/tắt.
8. **Khung hình webcam bị kéo méo khi đổi tỷ lệ.** Đã thay resize kéo giãn bằng fit + letterbox/pillarbox; preview cũng xóa frame cũ khi ngắt kết nối.
9. **Cấu hình Kotlin/AGP trước đó không nằm trong dải tương thích đã công bố.** Đã chuyển Kotlin Gradle Plugin sang 2.3.10, giữ AGP 8.13.2 và Gradle 8.13.

## Kiểm thử đã chạy

- Python parse/compile và import smoke test.
- Mô phỏng audio: HTTP 409 → retry → nhận PCM s16le → resample 16 kHz sang thiết bị 48 kHz stereo.
- Kiểm tra ảnh 16:9 sang output 4:3 có letterbox, không kéo méo.
- Parse Android Manifest và styles XML; kiểm tra khai báo camera/microphone foreground-service permissions.
- Kiểm tra metadata Gradle và phiên bản app.
- Kiểm tra cú pháp shell script cho macOS/Linux.

## Chưa thể xác nhận

- Chưa build APK và chưa có kết quả Kotlin/Android compile đầy đủ vì môi trường audit không có Android SDK, Gradle hoặc AndroidX compile classpath.
- Chưa thử camera/microphone thực tế trên điện thoại, khóa màn hình, Android 14+, Wi-Fi nhiều access point, OBS Virtual Camera hoặc VB-CABLE.
- Nhánh macOS/Linux chỉ là mã thử nghiệm, chưa kiểm thử.

Vì vậy đây là **source candidate 1.2.1 đã qua static/simulation checks**, chưa phải bản phát hành đã được xác nhận trên thiết bị thật.

## Giới hạn bảo mật

Luồng hiện dùng HTTP trong LAN, chưa mã hóa TLS. Pairing PIN dùng một lần, hết hạn sau 10 phút và khóa tạm sau 5 lần nhập sai, nhưng người có khả năng nghe lén cùng mạng vẫn có thể quan sát quá trình ghép đôi. Không mở port ra Internet hoặc dùng trên Wi-Fi công cộng.


## Follow-up build correction

- Replaced the obsolete `android.kotlinOptions { jvmTarget = "17" }` block in `android/app/build.gradle.kts` with `kotlin.compilerOptions { jvmTarget.set(JvmTarget.JVM_17) }`.
- Added the typed `JvmTarget` import required by Kotlin Gradle Plugin 2.3.x.
- Kept Java `sourceCompatibility` and `targetCompatibility` at 17.
- Kept app `versionName` at 1.2.1; this is a fix to the current candidate.
- Static inspection confirms there are no remaining `kotlinOptions` or raw `jvmTarget = "17"` references in project build scripts. A real Android Gradle build is still required in an Android SDK/Gradle-equipped environment.
