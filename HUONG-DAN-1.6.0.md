# WiCam 1.6.0

Cài lại cả điện thoại lẫn máy tính: bản 1.6 không kết nối được với bản cũ.

- Máy tính: `install.bat` / `./install.sh` lại (thêm thư viện cryptography), rồi `run.bat` / `./run.sh`. Một cửa sổ, hai tab Nhận và Gửi.
  Linux cần: `sudo apt install python3-tk libportaudio2`.
- Android: một màn hình, hai nút Gửi và Nhận.
- Khi ghép đôi, chỉ bấm đồng ý nếu mã bảo mật giống hệt trên hai máy.
- Trình duyệt / iPhone: `https://IP:8765`, chấp nhận cảnh báo chứng chỉ sau khi đối chiếu SHA-256; chỉ có hình.
- OBS (cùng máy đang nhận): Browser Source dùng URL "Sao chép URL cho OBS" (chuyển tiếp nội bộ, chỉ hình). Âm thanh đi qua VB-CABLE như trước.
