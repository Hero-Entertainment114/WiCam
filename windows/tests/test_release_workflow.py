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
    assert 'gh release upload "$RELEASE_TAG" "${UPLOAD_FILES[@]}"' in WORKFLOW
    assert "--verify-tag" in WORKFLOW
    # Do not regress to relying on --clobber: GitHub can still reject an
    # already-existing asset name with HTTP 422.
    assert 'gh release upload "$RELEASE_TAG" "${FILES[@]}" --clobber' not in WORKFLOW


def test_release_metadata_assets_are_normalized_case_insensitively() -> None:
    release_prep = WORKFLOW.split("Prepare release metadata and checksums", 1)[1]
    release_prep = release_prep.split("Publish or update release", 1)[0]
    assert "version.txt" in release_prep
    assert "version-code.txt" in release_prep
    assert "path.name.casefold()" in release_prep
    assert "Release assets collide ignoring case" in release_prep
    assert "VERSION.txt" in release_prep
    assert "VERSION_CODE.txt" in release_prep


def test_release_asset_upsert_is_idempotent_and_digest_aware() -> None:
    assert "Duplicate local release asset name" in WORKFLOW
    assert 'gh api "repos/${GITHUB_REPOSITORY}/releases/tags/${RELEASE_TAG}" --jq \' .id\'' not in WORKFLOW
    assert "Release asset unchanged; keeping: $asset_name" in WORKFLOW
    assert "ascii_downcase" in WORKFLOW
    assert '"$existing_name" == "$asset_name"' in WORKFLOW
    assert "Release asset casing mismatch" in WORKFLOW
    assert 'gh api --method DELETE "repos/${GITHUB_REPOSITORY}/releases/assets/${asset_id}"' in WORKFLOW
    assert 'sha256:$local_sha' in WORKFLOW
    assert 'sha256:$expected_sha' in WORKFLOW
    assert "Expected exactly one release asset named $asset_name" in WORKFLOW
    delete_position = WORKFLOW.index('gh api --method DELETE "repos/${GITHUB_REPOSITORY}/releases/assets/${asset_id}"')
    upload_position = WORKFLOW.index('gh release upload "$RELEASE_TAG" "${UPLOAD_FILES[@]}"')
    verify_position = WORKFLOW.index("Expected exactly one release asset named $asset_name")
    assert delete_position < upload_position < verify_position


def test_releases_include_monotonic_build_metadata_and_checksums() -> None:
    assert '"version_code": ${VERSION_CODE}' in WORKFLOW
    assert "build-info.json" in WORKFLOW
    assert "SHA256SUMS.txt" in WORKFLOW


def test_desktop_security_and_updater_modules_are_packaged() -> None:
    for module in ("version_info", "device_trust", "security_monitor", "update_checker", "ui_theme"):
        assert f"--hidden-import {module}" in WORKFLOW


def test_linux_package_declares_tk_and_x11_runtime_libraries() -> None:
    assert "libx11-6" in WORKFLOW
    assert "libxext6" in WORKFLOW
    assert "libxrender1" in WORKFLOW
    assert "libxft2" in WORKFLOW
    assert "libfontconfig1" in WORKFLOW
    assert "libfreetype6" in WORKFLOW
    assert "libxcb1" in WORKFLOW


def test_release_metadata_updates_release_by_numeric_id() -> None:
    # GitHub's release-by-tag endpoint is for lookup (GET). Updates must use
    # PATCH /releases/{release_id}, where RELEASE_ID was resolved above.
    assert 'gh api "repos/${GITHUB_REPOSITORY}/releases/${RELEASE_ID}" --method PATCH' in WORKFLOW
    assert 'gh api "repos/${GITHUB_REPOSITORY}/releases/tags/${RELEASE_TAG}" --method PATCH' not in WORKFLOW


def test_release_metadata_promotes_stable_tag_and_keeps_nightly_prerelease() -> None:
    assert "-F prerelease=true -F make_latest=false" in WORKFLOW
    assert "-F prerelease=false -F make_latest=true" in WORKFLOW
    assert 'releases/tags/${RELEASE_TAG}' in WORKFLOW


def test_macos_packaging_is_disk_aware_and_zip_is_required_fallback() -> None:
    assert "python -m pip cache purge || true" in WORKFLOW
    assert "rm -rf build .pytest_cache" in WORKFLOW
    assert "No space left on device" in WORKFLOW
    assert "macOS app ZIPs plus DMGs when runner disk capacity permits" in WORKFLOW
    assert 'WiCam-*-macOS-arm64.zip' in WORKFLOW
    assert 'WiCam-*-macOS-x86_64.zip' in WORKFLOW
    # Avoid mounting/ejecting the DMG just to produce the portable ZIP.
    # macOS Intel runners can report Resource busy when ejecting the APFS image.
    assert 'hdiutil attach -readonly -nobrowse -mountpoint "$MOUNT" "$DMG"' not in WORKFLOW
    assert 'hdiutil detach "$MOUNT"' not in WORKFLOW
    assert "trap cleanup_dmg_mount EXIT" not in WORKFLOW
    assert 'ditto -c -k --sequesterRsrc --keepParent "$APP" "$ZIP"' in WORKFLOW


def test_macos_dmg_is_created_before_zip_and_fallback_is_available() -> None:
    dmg_position = WORKFLOW.index('if hdiutil create', WORKFLOW.index('Package macOS DMG and app archive'))
    zip_position = WORKFLOW.index('ditto -c -k --sequesterRsrc --keepParent "$APP" "$ZIP"', dmg_position)
    assert dmg_position < zip_position
    assert 'DMG_CREATED=false' in WORKFLOW
    assert 'DMG_CREATED=true' in WORKFLOW



def test_release_asset_paths_are_null_delimited() -> None:
    # Paths must survive spaces and arbitrary characters. A literal "\\n"
    # from find -printf is not a record separator and collapses all paths
    # into one array entry, causing shasum to treat the list as one filename.
    assert "mapfile -d '' -t FILES" in WORKFLOW
    assert "find release-assets -maxdepth 1 -type f -print0 | sort -z" in WORKFLOW
    assert "mapfile -t FILES < <(find release-assets -maxdepth 1 -type f -printf" not in WORKFLOW
