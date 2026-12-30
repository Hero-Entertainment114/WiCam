# WiCam → OBS → nhiều ứng dụng Windows

## Vì sao chỉ cài OBS vẫn chưa đủ?

Cần có **OBS Browser Source** để lấy luồng camera từ điện thoại và cần bấm **Start Virtual Camera** trong OBS để tạo webcam ảo. WiCam không còn đẩy frame trực tiếp vào driver OBS bằng `pyvirtualcam`, vì OBS nên tự quản lý đầu ra Virtual Camera.

## 1. Ghép đôi và sao chép URL

1. Điện thoại và PC phải ở cùng Wi-Fi/LAN. Tránh mạng Guest hoặc AP/client isolation.
2. Mở WiCam Android khi app đang hiển thị, cấp quyền Camera, bấm **Bắt đầu phát**.
3. Mở WiCam Windows, bấm **Tìm điện thoại trong Wi-Fi**.
4. Chọn điện thoại, nhập mã ghép đôi 6 chữ số trên điện thoại, bấm **Kết nối**.
5. Bấm **Sao chép URL cho OBS Browser Source** trong WiCam Windows. Trên Android, nút **Sao chép URL** cũng sao chép URL Browser Source.

URL chứa token riêng tư. Không đăng công khai hoặc gửi cho người lạ.

## 2. Thêm camera vào OBS

1. Mở OBS Studio.
2. Trong **Sources**, bấm **+ → Browser**.
3. Đặt tên `WiCam Phone`.
4. Dán URL vừa sao chép.
5. Chọn Width/Height tương ứng preset trên điện thoại, ví dụ `640 × 360`, `854 × 480`, `960 × 540` hoặc `1280 × 720`.
6. Nếu muốn OBS tự reconnect sau khi tạm ẩn scene, bỏ chọn **Shutdown source when not visible**.
7. Bấm OK và kiểm tra thấy hình điện thoại trong canvas OBS.
8. Trong Controls, bấm **Start Virtual Camera**.

OBS Virtual Camera phát scene OBS cho các ứng dụng webcam. Đây là đường xuất chuẩn được OBS mô tả trong tài liệu Virtual Camera Guide.

## 3. Chọn trong ứng dụng

Sau khi bật Virtual Camera, nếu danh sách chưa xuất hiện, đóng/mở lại ứng dụng đích rồi tìm camera tên **OBS Virtual Camera**.

| Ứng dụng | Cách dùng |
|---|---|
| Discord | User Settings → Voice & Video → Camera → OBS Virtual Camera |
| TikTok LIVE Manager / LIVE Studio | Chọn nguồn video/camera → OBS Virtual Camera. TikTok LIVE Manager có tài liệu chính thức mô tả OBS Virtual Camera là nguồn video có thể chọn. |
| Zalo PC | Chọn OBS Virtual Camera trong tùy chọn camera của cuộc gọi nếu phiên bản hiện tại hiển thị bộ chọn. Nếu không có, ứng dụng đó có thể không hỗ trợ webcam ảo theo cách này. |
| Messenger trên PC/web | Chọn OBS Virtual Camera trong quyền camera của trình duyệt hoặc cài đặt cuộc gọi nếu có bộ chọn thiết bị. Messenger trên điện thoại không thể chọn webcam ảo của Windows. |
| Zoom / Google Meet / Teams | Chọn OBS Virtual Camera trong Video/Camera settings. |

Một OBS Virtual Camera có thể là nguồn cho nhiều app, nhưng việc mở đồng thời ở nhiều ứng dụng phụ thuộc app nào có giữ thiết bị camera độc quyền. Nếu app thứ hai báo camera đang được sử dụng, hãy tắt camera trong app thứ nhất hoặc dùng lần lượt.

## 4. Nếu OBS không có nút Start Virtual Camera

Theo hướng dẫn khắc phục chính thức của OBS trên Windows:

1. Mở `C:\Program Files\obs-studio\core\win-dshow\data`.
2. Nhấp phải `virtualcam-install.bat` → **Run as administrator**.
3. Mở lại OBS. Nếu OBS cài ở chỗ khác hoặc dùng Portable Mode, từ shortcut OBS chọn **Open File Location** để tìm thư mục cài đặt thực tế.

## 5. Nếu OBS có virtual camera nhưng ứng dụng không nhận

- Bật Start Virtual Camera trước khi mở ứng dụng đích.
- Đóng/mở lại ứng dụng đích để nó quét webcam mới.
- Trong OBS, đặt Video Base/Output Resolution về một định dạng phổ biến như 1280×720.
- Trong Windows Settings → Privacy & security → Camera, cho phép desktop apps truy cập camera.
- Đảm bảo OBS không bị một app khác chiếm Virtual Camera theo chế độ độc quyền.
- Nếu chỉ Zalo/Messenger không thấy, hãy thử OBS Virtual Camera trong ứng dụng Camera/Discord/Zoom để phân biệt lỗi OBS với giới hạn của ứng dụng đó.

## 6. Microphone điện thoại

Video và microphone là hai đường riêng. Để dùng mic điện thoại như mic PC:

1. Cài VB-CABLE.
2. Trong WiCam Windows chọn `CABLE Input` làm thiết bị phát âm thanh.
3. Bật truyền microphone điện thoại.
4. Trong Discord/Zalo/Zoom/Messenger chọn `CABLE Output` làm microphone.

## 7. Giữ phát khi đưa Android về màn hình chính

- Bắt đầu WiCam khi Activity đang mở và đã cấp quyền Camera; sau đó mới bấm Home.
- Không force-stop WiCam trong Settings. Vuốt khỏi màn hình gần đây/force-stop khác nhau tùy hãng; một số ROM có thể tự dừng foreground service dù app không bị vuốt.
- Nếu camera vẫn dừng, mở App info → Battery → chọn **Unrestricted** hoặc **Don't optimize**; tắt chế độ tiết kiệm pin trong lúc dùng.
- WiCam giữ CPU/Wi-Fi lock trong lúc truyền, vì vậy pin có thể hao nhanh hơn. Khi xong, bấm **Dừng phát** để nhả tài nguyên.


## Dùng OBS qua USB ADB

Khi WiCam Windows báo kết nối `USB · ADB`, hãy sao chép URL Browser Source từ chính WiCam Windows. URL thường là `http://127.0.0.1:8765/?token=...`; OBS phải chạy trên cùng máy Windows. Không dùng URL loopback này trên máy khác. Nếu cổng 8765 đang bận, WiCam sẽ dùng cổng ADB khác và URL cần được sao chép lại sau khi ghép đôi. Xem `USB-ADB-SETUP.md` để cài Platform-Tools và cấp quyền RSA.
