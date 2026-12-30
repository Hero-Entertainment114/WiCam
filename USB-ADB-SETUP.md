# WiCam USB Direct (ADB) · Hướng dẫn thiết lập

USB Direct dùng Android Debug Bridge (ADB) để chuyển tiếp TCP từ Windows tới máy chủ WiCam trên điện thoại. Video, microphone và OBS Browser Source vẫn dùng HTTP/TCP hiện tại; không phải viết lại giao thức stream.

## 1. Cài ADB trên Windows

1. Tải **SDK Platform-Tools for Windows** từ trang chính thức: https://developer.android.com/tools/releases/platform-tools
2. Giải nén thư mục `platform-tools` vào một vị trí cố định, ví dụ `C:\Android\platform-tools`.
3. Thêm thư mục đó vào Windows `PATH`, hoặc đặt biến môi trường `WICAM_ADB_PATH` trỏ thẳng tới `adb.exe`.
4. Mở Terminal/PowerShell mới và chạy:

   ```powershell
   adb version
   adb devices -l
   ```

## 2. Bật USB debugging trên điện thoại

1. Mở Settings → About phone → Software information.
2. Chạm **Build number** 7 lần để bật Developer options (một số hãng đặt mục này ở vị trí khác).
3. Mở Developer options → bật **USB debugging**.
4. Dùng cáp USB có truyền dữ liệu, mở khóa màn hình điện thoại.
5. Khi hộp thoại RSA xuất hiện, kiểm tra đây là máy tính của bạn rồi chọn **Allow**. Không chấp nhận yêu cầu RSA từ máy tính không đáng tin cậy.
6. Chạy lại `adb devices -l`; thiết bị cần có trạng thái `device`, không phải `unauthorized` hoặc `offline`.

## 3. Ghép đôi trong WiCam

1. Mở WiCam Android, cấp quyền Camera và nhấn **Bắt đầu phát**.
2. Cắm USB vào Windows và giữ điện thoại mở khóa trong lần xác thực RSA đầu tiên.
3. Mở WiCam Windows.
4. Chọn **USB · ADB** hoặc **Tự động (USB ưu tiên)**.
5. Nhấn **Tìm điện thoại USB / Wi-Fi**.
6. Chọn dòng `USB · ...`, nhập PIN 6 chữ số hiển thị trên điện thoại và nhấn **Ghép đôi & kết nối**.
7. Khi thành công, sao chép URL OBS từ WiCam Windows và dán vào OBS → Sources → + → Browser. Sau đó nhấn **Start Virtual Camera**.

USB Direct không yêu cầu PC và điện thoại chung Wi-Fi. Android vẫn cần chạy WiCam foreground service và hiển thị thông báo đang phát.

## 4. Cổng và an toàn

- Android service tiếp tục nghe TCP `8765` trên điện thoại.
- WiCam ưu tiên `adb forward --no-rebind tcp:8765 tcp:8765` để OBS URL ổn định.
- Nếu cổng PC `8765` đã được dùng, WiCam yêu cầu ADB cấp cổng local bất kỳ bằng `tcp:0`; URL lúc đó có cổng khác.
- Chỉ cổng do chính WiCam tạo mới được ghi nhận và gỡ. WiCam không chạy `adb forward --remove-all`, không bật `adb tcpip`, không thay đổi cấu hình debugging.
- Khi nhấn Ngắt kết nối hoặc đóng WiCam Windows bình thường, chỉ forwarding thuộc WiCam được gỡ.
- Với USB, URL OBS là `127.0.0.1` trên chính máy Windows. OBS phải chạy trên cùng PC với WiCam Windows.
- USB Debugging cấp quyền ADB rộng cho PC đã được tin cậy. Chỉ chấp nhận RSA trên máy cá nhân của bạn; có thể thu hồi các máy đã cấp quyền trong Developer options.

## 5. Khắc phục nhanh

| Dấu hiệu | Cách xử lý |
|---|---|
| Không thấy thiết bị | Dùng cáp dữ liệu khác, mở khóa điện thoại, thử cổng USB khác và chạy `adb devices -l`. |
| `unauthorized` | Rút/cắm lại cáp, mở khóa điện thoại, chấp nhận RSA rồi tìm lại. |
| `offline` | Rút/cắm cáp, khởi động lại ADB bằng `adb kill-server` rồi `adb start-server`, sau đó tìm lại. |
| Không tìm thấy ADB | Thêm `platform-tools` vào PATH hoặc đặt `WICAM_ADB_PATH`. |
| Không mở được localhost | Kiểm tra WiCam Android đang phát; kiểm tra Windows firewall/phần mềm bảo mật; thử ngắt và ghép đôi lại. |
| URL OBS đổi cổng | Cổng 8765 trên Windows đang bận; đóng ứng dụng chiếm cổng rồi kết nối lại để trở về cổng ổn định. |
| USB rớt giữa lúc phát | Cắm lại cáp và đợi ADB nhận thiết bị; nếu không tự phục hồi, nhấn Ngắt kết nối rồi ghép đôi lại. |

## 6. Quay lại Wi-Fi

Chọn **Wi-Fi** trong WiCam Windows, nhấn tìm điện thoại và ghép đôi như cách cũ. Không cần tắt USB debugging và không cần gỡ Platform-Tools. Nếu muốn ngừng dùng USB, chỉ cần đổi phương thức sang Wi-Fi hoặc rút cáp.
