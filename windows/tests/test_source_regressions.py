from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
ANDROID_APP = ROOT / "android" / "app" / "src" / "main"
MAIN_ACTIVITY = (ANDROID_APP / "java/com/plamezz/wicam/MainActivity.kt").read_text(encoding="utf-8")
STREAMING_SERVICE = (ANDROID_APP / "java/com/plamezz/wicam/StreamingService.kt").read_text(encoding="utf-8")
MANIFEST = (ANDROID_APP / "AndroidManifest.xml").read_text(encoding="utf-8")
APP_GRADLE = (ROOT / "android/app/build.gradle.kts").read_text(encoding="utf-8")
PC_CLIENT = (ROOT / "windows/pc_client.py").read_text(encoding="utf-8")
REQUIREMENTS = (ROOT / "windows/requirements.txt").read_text(encoding="utf-8")


def test_kotlin_uses_new_jvm_target_dsl() -> None:
    assert "compilerOptions" in APP_GRADLE
    assert "JvmTarget.JVM_17" in APP_GRADLE
    assert "kotlinOptions" not in APP_GRADLE


def test_android_permissions_use_activity_result_api() -> None:
    assert "ActivityResultContracts.RequestMultiplePermissions()" in MAIN_ACTIVITY
    assert "onRequestPermissionsResult" not in MAIN_ACTIVITY


def test_microphone_permission_is_checked_at_audio_record_call_site() -> None:
    start = STREAMING_SERVICE.index("private fun startMicrophone()")
    end = STREAMING_SERVICE.index("private fun stopMicrophone()", start)
    method = STREAMING_SERVICE[start:end]
    permission_check = method.index("ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO)")
    recorder_creation = method.index("AudioRecord(")
    assert permission_check < recorder_creation
    assert "catch (error: Exception)" in method
    assert "recorder?.release()" in method


def test_activity_background_does_not_stop_streaming_service() -> None:
    start = MAIN_ACTIVITY.index("override fun onStop()")
    method = MAIN_ACTIVITY[start:]
    assert "setPreviewSurfaceProvider(null)" in method
    assert "stopStreamingNow" not in method
    assert "stopService(" not in method


def test_background_switches_to_analysis_only_and_restores_preview() -> None:
    start = STREAMING_SERVICE.index("fun setPreviewSurfaceProvider(")
    end = STREAMING_SERVICE.index("/** Release CameraX", start)
    method = STREAMING_SERVICE[start:end]
    assert "provider == null" in method
    assert "previewUseCase?.setSurfaceProvider(null)" in method
    assert "streaming && cameraProvider != null && previewBound" in method
    assert "streaming && cameraProvider != null && !previewBound" in method
    assert "bindCamera()" in method
    assert "unbindAll()" not in method


def test_camera_watchdog_recovers_stalled_video_without_stopping_audio() -> None:
    assert "private val cameraWatchdog = object : Runnable" in STREAMING_SERVICE
    assert "server?.hasVideoClients == true" in STREAMING_SERVICE
    assert "now - lastCameraActivity > CAMERA_STALL_TIMEOUT_MS" in STREAMING_SERVICE
    assert "bindCamera()" in STREAMING_SERVICE
    assert "mainHandler.removeCallbacks(cameraWatchdog)" in STREAMING_SERVICE


def test_camera_encode_is_gated_by_live_video_consumers() -> None:
    assert "mjpegServer?.hasVideoClients == true" in STREAMING_SERVICE
    assert "activeVideoClients" in STREAMING_SERVICE
    assert "setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)" in STREAMING_SERVICE
    assert "ResolutionSelector.Builder()" in STREAMING_SERVICE
    assert "FALLBACK_RULE_CLOSEST_LOWER_THEN_HIGHER" in STREAMING_SERVICE


def test_obs_browser_source_has_automatic_stream_retry() -> None:
    assert "WiCam OBS Source" in STREAMING_SERVICE
    assert "cam.onerror=function()" in STREAMING_SERVICE
    assert "Date.now()" in STREAMING_SERVICE
    assert "obsBrowserUrl" in STREAMING_SERVICE


def test_python_receiver_does_not_reintroduce_virtualcam_or_ffmpeg_capture() -> None:
    assert "pyvirtualcam" not in PC_CLIENT.lower()
    assert "cv2.VideoCapture" not in PC_CLIENT
    assert "pyvirtualcam" not in REQUIREMENTS.lower()
    assert "MjpegStreamReader" in PC_CLIENT


def test_service_is_declared_for_background_camera_and_microphone() -> None:
    assert 'android:stopWithTask="false"' in MANIFEST
    assert 'android:foregroundServiceType="camera|microphone"' in MANIFEST
    assert "android.permission.FOREGROUND_SERVICE_CAMERA" in MANIFEST
    assert "android.permission.FOREGROUND_SERVICE_MICROPHONE" in MANIFEST


def test_pairing_is_validated_off_the_ui_thread_and_has_explicit_status() -> None:
    assert "target=self._pair_worker" in PC_CLIENT
    assert 'self.messages.put(("paired"' in PC_CLIENT
    assert 'self.messages.put(("pair_error"' in PC_CLIENT
    assert 'self.t("selected_wifi"' in PC_CLIENT
    assert 'self.t("pairing_preparing")' in PC_CLIENT


def test_pair_response_contains_obs_browser_source_endpoint() -> None:
    assert '.put("browser_url"' in STREAMING_SERVICE
    assert 'parse_pair_response' in PC_CLIENT


def test_pair_exchange_is_atomic_and_one_time() -> None:
    assert 'pairingExchangeProvider = { code, requestHost, nonce -> exchangePairingCode(code, requestHost, nonce) }' in STREAMING_SERVICE
    assert 'private fun exchangePairingCode(candidate: String, requestHost: String?, nonce: String): String?' in STREAMING_SERVICE
    assert 'challenge.verified' in STREAMING_SERVICE
    assert 'challenge.nonce != nonce' in STREAMING_SERVICE
    assert 'pairingBaseUrlFromHost(requestHost)' in STREAMING_SERVICE
    assert 'pairingResultProvider' not in STREAMING_SERVICE
    assert 'pairingProvider' not in STREAMING_SERVICE


def test_audio_uses_high_rate_with_safe_device_fallback() -> None:
    assert "intArrayOf(48000, 44100, 32000, 16000)" in STREAMING_SERVICE
    assert "X-WiCam-Audio-Format: pcm_s16le; rate=${audioRateProvider()}" in STREAMING_SERVICE
    assert "rate=(\\\\d+)" in PC_CLIENT or 're.search(r"rate=(\\d+)"' in PC_CLIENT
    assert "AUDIO_HISTORY_LIMIT = 12" in STREAMING_SERVICE


def test_adaptive_jpeg_quality_and_source_metrics_are_available() -> None:
    assert "recordEncodeMetrics" in STREAMING_SERVICE
    assert "adaptiveQualityEnabled" in STREAMING_SERVICE
    assert "performanceSummary()" in STREAMING_SERVICE
    assert "cameraInputFps" in STREAMING_SERVICE
    assert "encodedFps < effectiveFps * 0.78" in STREAMING_SERVICE
    assert '("metrics", (measured_fps, bitrate_kbps))' in PC_CLIENT


def test_pairing_pin_rotates_after_success() -> None:
    assert "pairingSucceededAt = now" in STREAMING_SERVICE
    assert "pairingCode = newPairingCode()" in STREAMING_SERVICE


def test_desktop_preview_refresh_is_not_limited_to_12_fps() -> None:
    assert "self.root.after(33, self._poll_queues)" in PC_CLIENT
    assert "min(preview_fps, 30)" in PC_CLIENT


def test_pairing_pin_is_normalized_and_endpoint_host_validated() -> None:
    assert "normalize_pairing_code" in PC_CLIENT
    assert "parse_pair_response" in PC_CLIENT
    assert "expected_port" in (ROOT / "windows" / "connection_utils.py").read_text(encoding="utf-8")


def test_android_ui_is_scrollable_and_shows_pairing_instructions() -> None:
    assert "ScrollView(this)" in MAIN_ACTIVITY
    assert 'UiText.get(this, "pair_instructions")' in MAIN_ACTIVITY
    assert 'UiText.get(this, "pin_label")' in MAIN_ACTIVITY
    assert "securityChallengeDisplay" in MAIN_ACTIVITY
    assert "Quét QR từ máy tính" in (ROOT / "android/app/src/main/java/com/plamezz/wicam/UiText.kt").read_text(encoding="utf-8")


def test_video_profiles_include_smooth_and_high_detail_modes() -> None:
    assert '"quality_720_30"' in MAIN_ACTIVITY
    assert '"quality_1080_20"' in MAIN_ACTIVITY
    assert "cameraInputFps" in STREAMING_SERVICE


def test_desktop_preview_defaults_to_lightweight_mode() -> None:
    assert 'self.resolution_var = tk.StringVar(value="854 x 480")' in PC_CLIENT
    assert 'self.fps_var = tk.StringVar(value="15")' in PC_CLIENT


def test_pairing_preflights_phone_health_before_pin_exchange() -> None:
    assert 'health_url = base_url.rstrip("/") + "/health"' in PC_CLIENT
    assert 'candidate.get("ready") is True' in PC_CLIENT
    assert 'path == "/health"' in STREAMING_SERVICE

def test_pairing_failure_explains_pin_expiry_and_network_errors() -> None:
    assert 'self.t("pair_error_pin")' in PC_CLIENT
    assert 'self.t("pair_advice_wifi")' in PC_CLIENT


def test_usb_pairing_accepts_only_loopback_or_phone_lan_host():
    assert 'host == "127.0.0.1"' in STREAMING_SERVICE
    assert 'host.equals("localhost", ignoreCase = true)' in STREAMING_SERVICE
    assert "port != SERVER_PORT" in STREAMING_SERVICE
    assert "requestHost = line.substringAfter(':').trim()" in STREAMING_SERVICE


def test_windows_usb_transport_uses_adb_forward_and_dynamic_local_port():
    adb_transport = (ROOT / "windows" / "adb_transport.py").read_text(encoding="utf-8")
    assert '"--no-rebind"' in adb_transport
    assert 'f"tcp:{remote_port}", f"tcp:{remote_port}"' in adb_transport
    assert '"forward", "tcp:0", f"tcp:{remote_port}"' in adb_transport
    assert '"forward", "--remove", f"tcp:{handle.local_port}"' in adb_transport
    assert "release_all()" in PC_CLIENT
    assert 'self.transport_var = tk.StringVar(value=self.t("transport_auto"))' in PC_CLIENT
    assert 'def _transport_id(self) -> str:' in PC_CLIENT
    assert 'if mode in ("auto", "usb")' in PC_CLIENT


def test_usb_transport_does_not_enable_tcpip_debugging_or_remove_all_forwards():
    adb_transport = (ROOT / "windows" / "adb_transport.py").read_text(encoding="utf-8").lower()
    assert '"tcpip"' not in adb_transport
    assert '"--remove-all"' not in adb_transport


def test_usb_pair_worker_tracks_forward_until_disconnect_and_cleans_on_close():
    assert 'self.active_adb_forward = data.get("adb_forward")' in PC_CLIENT
    assert "self.adb_manager.release_forward(self.active_adb_forward)" in PC_CLIENT
    assert "self.adb_manager.release_all()" in PC_CLIENT
    assert "self.closing.is_set()" in PC_CLIENT


def test_android_ui_explains_usb_mode_without_wifi_ip():
    ui_text = (ROOT / "android/app/src/main/java/com/plamezz/wicam/UiText.kt").read_text(encoding="utf-8")
    assert '"network_usb_only" to' in ui_text
    assert '"obs_url_missing" to' in ui_text
    assert '"status_usb" to' in ui_text


def test_connect_core_qr_flow_keeps_legacy_pin_and_tls_challenge():
    assert '"scan_qr" to' in (ROOT / "android/app/src/main/java/com/plamezz/wicam/UiText.kt").read_text(encoding="utf-8")
    assert "ConnectCore.parseInvite" in STREAMING_SERVICE
    assert 'path == "/qr/status"' in STREAMING_SERVICE
    assert 'path == "/pair/qr"' in STREAMING_SERVICE
    assert "connectSessions.consume(ticket)" in STREAMING_SERVICE
    assert "expected_fingerprint" in PC_CLIENT
    assert "make_qr_image" in PC_CLIENT
    assert "build_session_challenge" in PC_CLIENT


def test_pairing_waits_for_android_server_to_become_ready():
    assert "health_deadline = time.monotonic() + 8.0" in PC_CLIENT
    assert "self.closing.wait(0.4)" in PC_CLIENT
    assert "APK có hỗ trợ USB ADB" in PC_CLIENT


def test_usb_mode_mic_status_mentions_both_transports() -> None:
    ui_text = (ROOT / "android/app/src/main/java/com/plamezz/wicam/UiText.kt").read_text(encoding="utf-8")
    assert '"mic_streaming" to' in ui_text
    assert "USB ADB" in ui_text


def test_usb_readme_documents_stable_port_before_dynamic_fallback() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "forward --no-rebind tcp:8765 tcp:8765" in readme or "--no-rebind" in (ROOT / "windows/adb_transport.py").read_text(encoding="utf-8")
    assert "falls back to ADB `tcp:0` allocation" in readme or "tcp:0" in readme
    assert "creates one temporary `adb forward tcp:0 tcp:8765` mapping" not in readme


def test_android_disables_cleartext_and_enforces_modern_tls() -> None:
    tls = (ROOT / "android/app/src/main/java/com/plamezz/wicam/Tls.kt").read_text(encoding="utf-8")
    assert 'android:usesCleartextTraffic="false"' in MANIFEST
    assert '"TLSv1.3"' in tls and '"TLSv1.2"' in tls


def test_windows_startup_repairs_missing_cryptography_dependency() -> None:
    for launcher in ("run.bat", "send.bat", "run.sh", "send.sh"):
        source = (ROOT / "windows" / launcher).read_text(encoding="utf-8")
        assert "import cryptography" in source
        assert "pip install" in source and "requirements.txt" in source
    assert "cryptography" in REQUIREMENTS


def test_windows_sender_ui_reports_missing_tls_dependency() -> None:
    sender_ui = (ROOT / "windows/send_panel.py").read_text(encoding="utf-8")
    assert 'self.t("tls_missing_title")' in sender_ui
    assert 'self.t("restart_run_bat")' in sender_ui
    assert "messagebox.showerror" in sender_ui


def test_desktop_ui_contains_studio_header_and_connection_state() -> None:
    assert "WiCam Studio" in PC_CLIENT
    assert "Connect with QR code" in (ROOT / "windows/i18n.py").read_text(encoding="utf-8")
    assert 'heading(preview_header, "preview")' in PC_CLIENT
    assert "connection_state_var" in PC_CLIENT


def test_python_tls_client_requires_tls12_or_newer() -> None:
    net_source = (ROOT / "windows/net.py").read_text(encoding="utf-8")
    assert "context.minimum_version = ssl.TLSVersion.TLSv1_2" in net_source


def test_camera_frame_timestamp_is_visible_to_watchdog_thread() -> None:
    assert "@Volatile private var lastCameraFrameAtMs = 0L" in STREAMING_SERVICE


def test_android_updater_uses_atomic_cancel_flag_not_local_volatile() -> None:
    updater = (ANDROID_APP / "java/com/plamezz/wicam/Updater.kt").read_text(encoding="utf-8")
    assert "import java.util.concurrent.atomic.AtomicBoolean" in updater
    assert "val cancelled = AtomicBoolean(false)" in updater
    assert 'UiText.get(activity, "update_cancel")' in updater
    assert ".setNegativeButton(UiText.get(activity, \"update_cancel\")) { _, _ -> cancelled.set(true) }" in updater
    assert "while (!cancelled.get())" in updater
    assert "if (cancelled.get()) return@thread" in updater
    assert "@Volatile var cancelled" not in updater


def test_release_workflow_validates_all_signing_secrets_before_release_build() -> None:
    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    block = workflow.split("- name: Restore signing key", 1)[1].split("- name:", 1)[0]
    for secret in ("KEYSTORE_BASE64", "KEYSTORE_PASSWORD", "KEY_ALIAS", "KEY_PASSWORD"):
        assert secret in block
    assert "keytool -list" in block



def test_per_session_challenge_is_nonce_bound_and_shown_on_both_platforms() -> None:
    assert "WiCam-Session-Check-v1" in (ROOT / "android/app/src/main/java/com/plamezz/wicam/Tls.kt").read_text(encoding="utf-8")
    assert "build_session_challenge" in (ROOT / "windows/security_challenge.py").read_text(encoding="utf-8")
    assert 'path == "/challenge"' in STREAMING_SERVICE
    assert 'path == "/challenge/verify"' in STREAMING_SERVICE
    assert 'self.t("challenge_step", current=index + 1)' in PC_CLIENT
    assert "challenge_display()" in (ROOT / "windows/send_panel.py").read_text(encoding="utf-8")
    assert "options[index]" in (ROOT / "windows/sender.py").read_text(encoding="utf-8")


def test_audio_only_mode_requires_microphone_and_suppresses_video_endpoints() -> None:
    assert "EXTRA_AUDIO_ONLY" in MAIN_ACTIVITY
    assert 'if (audioOnlyMode) "" else' in STREAMING_SERVICE
    assert 'put("media_mode", if (audioOnlyMode) "audio_only"' in STREAMING_SERVICE
    assert "Chế độ chỉ âm thanh cần quyền microphone" in STREAMING_SERVICE


def test_browser_pairing_pages_require_the_per_session_challenge() -> None:
    windows_page = (ROOT / "windows/sender.py").read_text(encoding="utf-8")
    assert "fetch('/challenge?nonce='+nonce" in windows_page
    assert "fetch('/challenge/verify?nonce='+nonce+'&choice='+index" in windows_page
    assert "fetch('/pair?code='+pin+'&nonce='+nonce" in windows_page
    assert "fetch('/pair?code='+encodeURIComponent(p.value))" not in windows_page
    assert "fetch('/challenge?nonce='+nonce" in STREAMING_SERVICE
    assert "status.media_mode==='audio_only'" in STREAMING_SERVICE



def test_audio_only_mode_switch_stops_old_service_before_rendering_new_mode() -> None:
    method = MAIN_ACTIVITY.split("private fun toggleMediaMode()", 1)[1].split("private fun applyVideoPreset()", 1)[0]
    assert method.index("service?.stopStreamingNow()") < method.index("\n        render()")
    assert "settings().edit().putBoolean(\"audio_only\", audioOnlyMode).apply()" in method


def test_android_health_and_discovery_expose_stable_installation_identity() -> None:
    assert '.put("installation_id", installationId)' in STREAMING_SERVICE
    assert '.put("tls_fingerprint", Tls.ownFingerprint)' in STREAMING_SERVICE
    assert 'path == "/security/quarantine"' in STREAMING_SERVICE
    assert "registerFailedAuth" in STREAMING_SERVICE

def test_desktop_dpi_and_accessibility_scaling_are_enabled() -> None:
    assert "SetProcessDpiAwarenessContext" in PC_CLIENT
    assert "self.ui_font" in PC_CLIENT
    assert "sidebar_width" in PC_CLIENT


def test_android_controls_keep_accessible_text_and_fill_viewport() -> None:
    assert "isFillViewport = true" in MAIN_ACTIVITY
    assert "size.coerceAtLeast(11f)" in MAIN_ACTIVITY


def test_android_updater_uses_build_code_and_always_disconnects_http() -> None:
    updater = (ANDROID_APP / "java/com/plamezz/wicam/Updater.kt").read_text(encoding="utf-8")
    assert 'latestBuildCode > BuildConfig.VERSION_CODE' in updater
    assert 'isNewer(tag, BuildConfig.VERSION_NAME)' in updater
    assert 'private fun readText(url: String)' in updater
    assert 'connection.disconnect()' in updater
    assert '@Volatile private var busy = false' in updater


def test_desktop_automatically_refreshes_device_discovery_without_interrupting_stream() -> None:
    assert 'self.root.after(15000, self._auto_discover_devices)' in PC_CLIENT
    assert 'if not self.running and not self.connecting:' in PC_CLIENT
    assert 'self.discover_devices(quiet=True)' in PC_CLIENT
    assert 'self.root.after(15000, self._auto_discover_devices)' in PC_CLIENT



def test_security_monitor_pauses_after_repeated_high_latency_and_identity_mismatch() -> None:
    monitor = (ROOT / "windows/security_monitor.py").read_text(encoding="utf-8")
    assert "rtt_ms >= 2500.0" in monitor
    assert "self._slow_samples >= 4" in monitor
    assert '"device_identity_changed"' in monitor
    assert '"tls_identity_changed"' in monitor
    assert '"connection_unstable"' in monitor



def test_android_only_quarantines_after_repeated_failures_from_authenticated_peer() -> None:
    assert "lastAuthorizedPeerIp" in STREAMING_SERVICE
    assert "if (peerIp == lastAuthorizedPeerIp)" in STREAMING_SERVICE
    assert "securityQuarantineProvider(\"Repeated invalid session-token requests" in STREAMING_SERVICE
    assert "Untrusted scanners are rate-limited and notified" in STREAMING_SERVICE


def test_notification_channel_localization_uses_service_context_receiver() -> None:
    assert 'description = UiText.get(this@StreamingService, "security_quarantine_title")' in STREAMING_SERVICE
    assert 'description = UiText.get(this@StreamingService, "security_alert_message")' in STREAMING_SERVICE
    assert 'description = UiText.get(this, "security_quarantine_title")' not in STREAMING_SERVICE
    assert 'description = UiText.get(this, "security_alert_message")' not in STREAMING_SERVICE
