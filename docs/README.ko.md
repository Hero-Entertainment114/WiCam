# WiCam 1.6.6

**Android 휴대전화를 컴퓨터용 웹캠과 마이크로 사용할 수 있습니다.** QR 페어링, 로컬 네트워크 장치 검색, USB ADB 연결, 미리보기 및 오디오/비디오 설정을 지원합니다.

- 버전: `1.6.6` · Android `versionCode`: `197`
- 다운로드: [GitHub Releases](https://github.com/Hero-Entertainment114/WiCam/releases)

## 다운로드 패키지

| 플랫폼 | 파일 | 설명 |
|---|---|---|
| Android | `WiCam.apk` | Android 8.0 이상. Stable 빌드는 서명됩니다. |
| Windows 10/11 | `WiCam.exe` | x64 데스크톱 앱. |
| Debian / Ubuntu | `WiCam-1.6.6-Linux-amd64.deb` | 데스크톱 실행 항목을 설치합니다. |
| Linux x86_64 | `WiCam-1.6.6-Linux-x86_64.tar.gz` | 포터블 패키지. |
| macOS Apple Silicon | `.zip` 항상 제공, `.dmg`는 러너 디스크 공간이 충분할 때 제공 | ARM 네이티브 빌드. |
| macOS Intel | `.zip` 항상 제공, `.dmg`는 러너 디스크 공간이 충분할 때 제공 | Intel 네이티브 빌드. |

공개 워크플로에서 만든 macOS 패키지는 별도의 인증서를 설정하지 않으면 코드 서명 및 공증되지 않습니다. Gatekeeper가 개인정보 보호 및 보안 설정에서 실행 허용을 요구할 수 있습니다. Nightly는 테스트용입니다.

## 빠른 시작

1. Android 휴대전화와 컴퓨터에 WiCam을 설치합니다.
2. 두 장치를 신뢰할 수 있는 동일한 Wi-Fi/LAN에 연결합니다. USB ADB를 사용하려면 USB 디버깅을 켭니다.
3. 양쪽에서 WiCam을 실행합니다.
4. PC에서 **Connect phone**을 눌러 QR을 표시하고, Android에서 **Scan QR**로 스캔합니다.
5. 컴퓨터 이름을 확인하고 일회용 검증을 완료합니다. 모르는 장치나 인증서는 승인하지 마세요.
6. 카메라, 해상도, FPS 및 필요한 경우 마이크를 선택한 뒤 스트리밍을 시작합니다.

## 연결 방식

- **Wi-Fi/LAN:** 권장 방식이며 인터넷이나 릴레이 서버가 필요하지 않습니다.
- **USB ADB:** 지원되는 Android 장치에서 사용할 수 있는 대체 방식입니다.
- **Local WebRTC:** LAN 전용 실험 기능입니다. 기본 호환 스트림은 MJPEG입니다.
- **Global Connect:** 서로 다른 네트워크 사이의 rendezvous/STUN/TURN 연결은 아직 제공되지 않습니다.

## 개인정보 및 보안

- 단기 초대, 일회용 PIN, nonce 기반 검증, TLS 인증서 고정을 사용합니다.
- 신뢰한 장치의 ID는 사용자 로컬 설정 폴더에 저장됩니다. 기존 장치의 인증서가 바뀌면 수동 승인이 필요합니다.
- 데스크톱은 대기 중 주변 기기를 자동 검색하고 15초마다 목록을 갱신합니다. 검색만으로 새 기기를 자동 승인하거나 페어링하지 않습니다.
- 세션 중 인증서, 설치 ID, 응답 상태를 감시합니다. ID 불일치, 연속 4회 상태 확인 실패 또는 2.5초 이상 응답이 4회 연속 발생하면 미디어를 중지하고 사용자의 재연결을 요구합니다.
- Android는 잘못된 토큰 요청을 제한하고 보안 알림을 표시할 수 있습니다.
- WiCam은 영상과 음성을 클라우드 미디어 저장소에 업로드하지 않습니다. LAN 모드에서는 로컬 네트워크, USB ADB에서는 USB를 통해 전송합니다.

## 업데이트 및 빌드

Stable Release에는 증가하는 `version_code`가 포함된 `build-info.json`이 제공됩니다. 업데이트 확인은 이 값을 먼저 비교하고, 이전 릴리스에서는 SemVer를 대체 기준으로 사용합니다. 빌드에는 JDK 17, Android SDK 36, Gradle 8.13, 데스크톱 Python 3.12가 필요합니다. `main`에 push하거나 `v1.6.6` 같은 태그를 만들면 GitHub Actions가 Android, Windows, Linux, macOS 패키지를 빌드합니다. Stable 태그는 Android 서명 키가 필요합니다. 자세한 내용은 [CI 안내](CI-RELEASE.md)를 참고하세요.

## 문제 해결

- 장치를 찾지 못하면 같은 LAN인지, 방화벽이 허용하는지 확인한 뒤 다시 검색합니다.
- QR이 만료되면 새 초대를 만듭니다. QR은 한 번만 사용할 수 있습니다.
- 인증서가 바뀌면 실제 휴대전화를 확인한 다음 승인하세요.
- USB가 보이지 않으면 ADB를 설치하고 USB 디버깅을 허용합니다.
- WebRTC 연결이 실패하면 기능을 끄고 기본 스트림을 사용합니다.

[English README](../README.md) · [OBS 설정](../OBS-SETUP.md) · [보안](SECURITY.md)
