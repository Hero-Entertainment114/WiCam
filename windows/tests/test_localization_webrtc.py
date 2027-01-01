from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WINDOWS = ROOT / "windows"
sys.path.insert(0, str(WINDOWS))

from i18n import LANGUAGES, TEXT  # noqa: E402


def test_all_desktop_languages_have_the_same_complete_ui_keys() -> None:
    assert set(TEXT) == set(LANGUAGES) == {"en", "vi", "ja", "ko", "zh"}
    reference = set(TEXT["en"])
    assert reference
    for language, values in TEXT.items():
        assert set(values) == reference, f"Missing or extra translations for {language}"


def test_all_desktop_translations_include_sequential_challenge_and_webrtc_labels() -> None:
    required = {
        "challenge_title", "challenge_body", "challenge_step", "challenge_match",
        "challenge_next", "challenge_cancel", "challenge_failed",
        "webrtc_local", "webrtc_missing", "language",
    }
    for language, values in TEXT.items():
        assert required <= set(values), language


def test_optional_webrtc_module_does_not_prevent_normal_app_import() -> None:
    import webrtc_receiver  # noqa: PLC0415

    assert hasattr(webrtc_receiver, "LocalWebRtcReceiver")
    assert isinstance(webrtc_receiver.AIORTC_AVAILABLE, bool)
    assert any(isinstance(value, str) and value.startswith("Install windows/requirements-webrtc.txt") for value in webrtc_receiver.LocalWebRtcReceiver.__init__.__code__.co_consts)


def test_android_ui_has_matching_translation_keys_for_five_languages() -> None:
    import re

    source = (ROOT / "android/app/src/main/java/com/plamezz/wicam/UiText.kt").read_text(encoding="utf-8")
    blocks = re.findall(r'"(en|vi|ja|ko|zh)" to mapOf\((.*?)\n        \)(?:,|\n)', source, flags=re.S)
    assert len(blocks) == 5
    key_sets = {language: set(re.findall(r'"([a-z0-9_]+)" to "', body)) for language, body in blocks}
    reference = key_sets["en"]
    assert reference
    for language, keys in key_sets.items():
        assert keys == reference, f"Android translation keys differ for {language}: missing={reference-keys}, extra={keys-reference}"


def test_webrtc_preview_converts_bgr_frames_to_rgb_for_pillow() -> None:
    import queue
    from types import SimpleNamespace

    import numpy as np
    from pc_client import WiCamClient

    client = SimpleNamespace(frames=queue.Queue(maxsize=1))
    # A pure red BGR pixel is (0, 0, 255); Pillow must receive RGB (255, 0, 0).
    WiCamClient._queue_video_frame(client, np.array([[[0, 0, 255]]], dtype=np.uint8))
    frame = client.frames.get_nowait()
    assert frame.tolist() == [[[255, 0, 0]]]


def test_android_translation_maps_have_no_duplicate_keys() -> None:
    import re

    source = (ROOT / "android/app/src/main/java/com/plamezz/wicam/UiText.kt").read_text(encoding="utf-8")
    blocks = re.findall(r'"(en|vi|ja|ko|zh)" to mapOf\((.*?)\n        \)(?:,|\n)', source, flags=re.S)
    for language, body in blocks:
        keys = re.findall(r'"([a-z0-9_]+)" to "', body)
        assert len(keys) == len(set(keys)), f"Duplicate Android translations in {language}"



def test_android_updater_strings_are_localized_for_all_five_languages() -> None:
    import re

    source = (ROOT / "android/app/src/main/java/com/plamezz/wicam/UiText.kt").read_text(encoding="utf-8")
    blocks = re.findall(r'"(en|vi|ja|ko|zh)" to mapOf\((.*?)\n        \)(?:,|\n)', source, flags=re.S)
    required = {
        "update_title", "update_available_title", "update_available_message", "update_install",
        "update_later", "update_latest", "update_check_failed", "update_downloading",
        "update_connecting", "update_cancel", "update_install_permission", "update_failed",
        "security_alert_title", "security_alert_content", "security_alert_message",
        "security_quarantine_title", "security_quarantine_message",
    }
    assert len(blocks) == 5
    for language, body in blocks:
        keys = set(re.findall(r'"([a-z0-9_]+)" to "', body))
        assert required <= keys, language
