# WiCam CI and release configuration

## Single-source version metadata

The repository root contains:

- `VERSION`: user-facing semantic version, currently `1.6.6`.
- `VERSION_CODE`: monotonically increasing Android/update build number, currently `197`.

Android Gradle and the Windows desktop updater read these files. Do not edit the version in only one platform. Increase `VERSION_CODE` for every stable release, even when the semantic version name is reset or lowered. GitHub Actions checks the new value against the latest stable release's `build-info.json`.

## Stable Android signing

Configure these repository Actions secrets:

| Secret | Description |
|---|---|
| `KEYSTORE_BASE64` | Base64-encoded Android keystore file. |
| `KEYSTORE_PASSWORD` | Keystore password. |
| `KEY_ALIAS` | Signing key alias. |
| `KEY_PASSWORD` | Signing key password. |

Stable tag builds fail when the signing key is not configured. They never silently fall back to Nightly. Pushes to `main`/`master` can produce a debug APK for testing when no key is available; that artifact is published only to the rolling `nightly` prerelease. Do not distribute a debug-signed APK as a stable update because Android will reject an update signed with a different key.

## Release behavior

| Git event | Result |
|---|---|
| Pull request | Desktop tests and build validation; no Release. |
| Push to a feature branch | CI and packaging artifacts; no public Release. |
| Push to `main` or `master` | Update the rolling `nightly` prerelease, replacing same-named assets. |
| Push a tag such as `v1.6.6` | Publish/update the stable release with that exact tag, only after all builds and tests pass. |
| Manual run on `main`/`master` | Build and update Nightly. |

Stable tags must equal `v` plus the root `VERSION`. The pipeline also verifies that `VERSION_CODE` is greater than the previous stable release's build code, except when rebuilding the same existing tag.

## Desktop targets

GitHub Actions builds platform-native packages on native runners:

- Windows x64: `WiCam.exe`.
- Debian/Ubuntu x64: `.deb` installer and `.tar.gz` portable archive.
- macOS arm64: `.zip` is mandatory; `.dmg` is also produced when runner disk capacity permits.
- macOS Intel x86_64: `.zip` is mandatory; `.dmg` is also produced when runner disk capacity permits.

The macOS packaging step removes PyInstaller work files and pip caches before creating the DMG, creates the DMG before the ZIP to reduce peak disk usage, and falls back to the portable ZIP if `hdiutil` specifically reports insufficient disk space. A failed or missing DMG therefore does not block the release when both architecture-specific app ZIPs are present.

The macOS public build is not code-signed or notarized by default. To distribute macOS builds broadly, add a separate Developer ID signing and notarization workflow with protected credentials. The Linux `.deb` targets amd64; the portable archive is also x86_64.

The workflow uses the current GitHub-hosted macOS 26 runner labels: `macos-26` for arm64 and `macos-26-intel` for Intel. GitHub has announced that macOS 15 images begin deprecation on August 2, 2027 and are scheduled for retirement on November 29, 2027, so the workflow avoids those older labels.

## Release assets

A release includes the platform installer files, the matching Android APK, `build-info.json`, per-platform checksums, and combined `SHA256SUMS.txt`. `build-info.json` is consumed by both Android and desktop updaters:

```json
{
  "version": "1.6.6",
  "version_code": 197,
  "commit": "<commit-sha>",
  "built_at": "<UTC timestamp>",
  "channel": "tag"
}
```

Update checkers compare `version_code` first. Semantic version comparison is only a compatibility fallback for older releases without build metadata.

## Permissions

The workflow needs `contents: write` only in the release job. Build and test jobs use read-only repository permissions. The release job uses the workflow's `GITHUB_TOKEN` to upload/update assets. No personal access token is required.
