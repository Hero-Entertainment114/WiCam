from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")


def test_workflow_builds_android_and_all_desktop_platforms() -> None:
    assert "name: Build Android APK" in WORKFLOW
    for runner in ("windows-2025", "ubuntu-24.04", "macos-26", "macos-26-intel"):
        assert runner in WORKFLOW
    for output in ("WiCam.exe", ".deb", ".tar.gz", ".dmg", "macOS"):
        assert output in WORKFLOW


def test_stable_tag_requires_signed_apk_and_exact_version() -> None:
    assert '"${GITHUB_REF_TYPE}" == "tag"' in WORKFLOW
    assert '"v${VERSION}"' in WORKFLOW
    assert "Stable release tags require a configured Android signing keystore" in WORKFLOW
    assert "Tag/version mismatch" in WORKFLOW
    assert "Stable release requires a signed WiCam.apk" in WORKFLOW


def test_branch_nightly_is_separate_from_stable_release() -> None:
    assert "RELEASE_TAG=nightly" in WORKFLOW
    assert "--prerelease" in WORKFLOW
    assert 'RELEASE_TAG="$TAG"' in WORKFLOW
    assert 'gh release upload "$RELEASE_TAG" "${FILES[@]}" --clobber' in WORKFLOW
    assert "--verify-tag" in WORKFLOW


def test_releases_include_monotonic_build_metadata_and_checksums() -> None:
    assert '"version_code": ${VERSION_CODE}' in WORKFLOW
    assert 'build-info.json' in WORKFLOW
    assert 'SHA256SUMS.txt' in WORKFLOW


def test_desktop_security_and_updater_modules_are_packaged() -> None:
    for module in ("version_info", "device_trust", "security_monitor", "update_checker"):
        assert f"--hidden-import {module}" in WORKFLOW


def test_linux_package_declares_tk_and_x11_runtime_libraries() -> None:
    assert "libx11-6" in WORKFLOW
    assert "libxext6" in WORKFLOW
    assert "libxrender1" in WORKFLOW
    assert "libxft2" in WORKFLOW
    assert "libfontconfig1" in WORKFLOW
    assert "libfreetype6" in WORKFLOW
    assert "libxcb1" in WORKFLOW


def test_release_metadata_promotes_stable_tag_and_keeps_nightly_prerelease() -> None:
    assert "-F prerelease=true -F make_latest=false" in WORKFLOW
    assert "-F prerelease=false -F make_latest=true" in WORKFLOW
    assert 'releases/tags/${RELEASE_TAG}' in WORKFLOW
