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
