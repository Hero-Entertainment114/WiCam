# WiCam 1.5.0: gửi và nhận

| Gửi \\ Nhận | Android | Windows/macOS/Linux | iPhone/iPad |
|---|---|---|---|
| Android | App: Nhận hình | WiCam Receiver | Safari |
| Máy tính | App: Nhận hình | WiCam Receiver | Safari |
| iPhone/iPad | chưa hỗ trợ | chưa hỗ trợ | chưa hỗ trợ |

Các máy phải cùng Wi-Fi/LAN.

- Gửi từ máy tính: Windows `send.bat`; macOS/Linux `./send.sh` (thêm số 1, 2 để chọn camera khác). Chỉ có hình, không có tiếng.
- Nhận trên máy tính: `run.bat` / `./run.sh`.
- Nhận bằng trình duyệt: mở `http://IP-máy-phát:8765`, nhập PIN. Mỗi PIN dùng một lần.
- Nếu tường lửa hỏi, cho phép mạng riêng (TCP 8765, UDP 8766).
- Kết nối là HTTP không mã hóa: chỉ dùng trên mạng tin cậy.
