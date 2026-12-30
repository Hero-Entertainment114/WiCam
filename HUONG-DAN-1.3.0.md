# WiCam 1.3.0: build APK và tự cập nhật

## Làm một lần: tạo khoá ký
```bash
keytool -genkeypair -v -keystore wicam.jks -alias wicam -keyalg RSA -keysize 2048 -validity 10000
base64 -w0 wicam.jks > wicam.b64
```
Windows PowerShell: `[Convert]::ToBase64String([IO.File]::ReadAllBytes("wicam.jks")) > wicam.b64`

Trên GitHub: Settings → Secrets and variables → Actions, thêm `KEYSTORE_BASE64` (nội dung wicam.b64),
`KEYSTORE_PASSWORD`, `KEY_ALIAS` (wicam), `KEY_PASSWORD`.

Cất `wicam.jks` và mật khẩu ở nơi an toàn, không commit. Mất khoá thì không cập nhật đè được nữa.

## Build
Push lên `main`/`master`, hoặc Actions → WiCam CI → Run workflow. APK nằm trong Releases (`WiCam.apk`).

## Lần cài đầu
Gỡ bản debug cũ rồi cài `WiCam.apk` (khác chữ ký nên không cài đè được).

## Phát hành bản mới
Tăng `versionName`, `versionCode` (android/app/build.gradle.kts) và `CURRENT_VERSION`
(windows/update_checker.py), rồi push. App tự kiểm tra khi mở và hỏi trước khi cài.
Repo cần để public thì app mới đọc được Releases.
