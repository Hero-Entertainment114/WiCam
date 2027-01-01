# WiCam 1.6.6

**AndroidスマートフォンをPC用のWebカメラ／マイクとして使用できます。** QRペアリング、LAN内のデバイス検出、USB ADB接続、プレビュー、音声・映像設定をサポートします。

- バージョン: `1.6.6` · Android `versionCode`: `197`
- ダウンロード: [GitHub Releases](https://github.com/Hero-Entertainment114/WiCam/releases)

## 対応パッケージ

| OS | ファイル | 備考 |
|---|---|---|
| Android | `WiCam.apk` | Android 8.0以降。Stable版は署名済みです。 |
| Windows 10/11 | `WiCam.exe` | x64デスクトップ版。 |
| Debian / Ubuntu | `WiCam-1.6.6-Linux-amd64.deb` | デスクトップランチャーを登録します。 |
| Linux x86_64 | `WiCam-1.6.6-Linux-x86_64.tar.gz` | ポータブル版。 |
| macOS Apple Silicon | `.zip` は常に提供、`.dmg` はRunnerの空き容量がある場合 | ARMネイティブ版。 |
| macOS Intel | `.zip` は常に提供、`.dmg` はRunnerの空き容量がある場合 | Intelネイティブ版。 |

公開ワークフローで作成したmacOSパッケージは、署名証明書を設定しない限りコード署名・公証されません。Gatekeeperが「プライバシーとセキュリティ」での許可を求める場合があります。Nightlyはテスト用です。

## クイックスタート

1. Android端末とPCにWiCamをインストールします。
2. 両方を信頼できる同じWi-Fi/LANに接続します。USB ADBを使う場合はUSBデバッグを有効にします。
3. 両方でWiCamを起動します。
4. PCで「Connect phone」を選びQRを表示し、Androidで「Scan QR」から読み取ります。
5. PC名を確認して一回限りの検証を完了します。知らない端末や証明書を承認しないでください。
6. カメラ、解像度、FPS、必要に応じてマイクを選択し、配信を開始します。

## 接続モード

- **Wi-Fi/LAN:** 推奨方式。インターネットや中継サーバーは不要です。
- **USB ADB:** 対応するAndroid端末向けの代替方式です。
- **Local WebRTC:** LAN内の実験的な映像転送です。通常は互換性の高いMJPEGが使用されます。
- **Global Connect:** 異なるネットワーク間のrendezvous/STUN/TURN接続はまだ提供されていません。

## プライバシーとセキュリティ

- 短時間有効な招待、ワンタイムPIN、nonceに結び付いた検証、TLS証明書ピンニングを使用します。
- 信頼済み端末IDはユーザーのローカル設定領域に保存されます。既知端末の証明書が変わると、手動確認が必要です。
- デスクトップはアイドル時に近くのデバイスを自動検索し、15秒ごとに一覧を更新します。検出だけで自動承認やペアリングは行いません。
- セッション中は証明書、インストールID、応答状態を監視します。ID不一致、4回連続のヘルスチェック失敗、または2.5秒以上の応答が4回続くとメディアを停止し、ユーザーによる再接続を求めます。
- Androidは無効なトークンの連続試行を制限し、セキュリティ通知を表示できます。
- WiCamは映像・音声をクラウドメディアストレージへアップロードしません。LANモードではローカルネットワーク内、USB ADBではUSB経由で転送します。

## 更新とビルド

Stable Releaseには単調増加する`version_code`を含む`build-info.json`があります。更新確認はこの値を優先し、旧リリースではSemVerにフォールバックします。JDK 17、Android SDK 36、Gradle 8.13、デスクトップ用Python 3.12を使用してください。`main`へのpushまたは`v1.6.6`のようなタグでGitHub ActionsがAndroid、Windows、Linux、macOSの成果物を作成します。StableタグにはAndroid署名鍵が必要です。詳細は[CI設定](CI-RELEASE.md)を参照してください。

## トラブルシューティング

- 端末が見つからない場合は同じLAN、ファイアウォール、再スキャンを確認します。
- QRが期限切れの場合は新しい招待を作成します。QRは一度だけ使用できます。
- 証明書が変わった場合は、実際の端末を確認してから承認してください。
- USBが検出されない場合はADBをインストールし、USBデバッグを許可します。
- WebRTCが接続できない場合は無効にして標準ストリームを使用します。

[English README](../README.md) · [OBS設定](../OBS-SETUP.md) · [セキュリティ](SECURITY.md)
