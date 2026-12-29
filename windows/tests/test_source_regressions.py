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


def test_detaching_preview_does_not_unbind_or_rebind_camera() -> None:
    start = STREAMING_SERVICE.index("fun setPreviewSurfaceProvider(")
    end = STREAMING_SERVICE.index("fun switchCamera()", start)
    method = STREAMING_SERVICE[start:end]
    assert "setSurfaceProvider(provider)" in method
    assert "provider != null" in method
    assert "!previewBound" in method
    assert "unbindAll()" not in method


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
    assert "PIN sẽ được xác thực" in PC_CLIENT


def test_pair_response_contains_obs_browser_source_endpoint() -> None:
    assert '.put("browser_url"' in STREAMING_SERVICE
    assert 'parse_pair_response' in PC_CLIENT


def test_pair_exchange_is_atomic_and_one_time() -> None:
    assert 'pairingExchangeProvider = { code -> exchangePairingCode(code) }' in STREAMING_SERVICE
    assert 'private fun exchangePairingCode(candidate: String): String?' in STREAMING_SERVICE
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
    assert "Chọn điện thoại trên WiCam PC" in MAIN_ACTIVITY
    assert "PIN chỉ dùng một lần" in MAIN_ACTIVITY


def test_video_profiles_include_smooth_and_high_detail_modes() -> None:
    assert '"720p · 30 FPS · Mượt"' in MAIN_ACTIVITY
    assert '"1080p · 20 FPS · Chất lượng"' in MAIN_ACTIVITY
    assert "cameraInputFps" in STREAMING_SERVICE


def test_desktop_preview_defaults_to_lightweight_mode() -> None:
    assert 'self.resolution_var = tk.StringVar(value="854 x 480")' in PC_CLIENT
    assert 'self.fps_var = tk.StringVar(value="15")' in PC_CLIENT


def test_pairing_preflights_phone_health_before_pin_exchange() -> None:
    assert 'health_url = base_url.rstrip("/") + "/health"' in PC_CLIENT
    assert 'health.get("ready") is not True' in PC_CLIENT
    assert 'path == "/health"' in STREAMING_SERVICE

def test_pairing_failure_explains_pin_expiry_and_network_errors() -> None:
    assert "PIN không hợp lệ, đã dùng, hết hạn" in PC_CLIENT
    assert "Kiểm tra cùng Wi-Fi" in PC_CLIENT
