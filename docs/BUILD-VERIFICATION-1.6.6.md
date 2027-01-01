# WiCam 1.6.6 source verification

This document distinguishes checks performed in the development container from builds that must run on GitHub-hosted platform runners.

## Completed locally

- Python regression suite before the latest Windows portability patch: **151 passed** after the desktop portability and Android context-receiver fixes.
- Python module compilation: `python -m compileall -q windows`.
- GitHub Actions workflow parsed as YAML; all 11 shell script blocks passed `bash -n` after expression placeholders were substituted for syntax-only validation.
- Desktop UI smoke test under Xvfb: application initialized, rendered, and closed cleanly.
- Version metadata: `VERSION=1.6.6`, `VERSION_CODE=197`; Android Gradle reads these root files and desktop update logic reads the same metadata.
- Updater tests cover monotonic build-code comparison, including a release whose display SemVer is lower but whose build code is higher.
- Security tests cover TLS fingerprint changes, device installation-ID mismatch, slow/unresponsive health checks, and quarantine behavior.

## Not verified in this container

- Android APK Gradle assemble, lint, and unit tests. Android SDK/Gradle are not installed here.
- Windows EXE, Linux DEB/tarball, and macOS DMG/app archives. Native packaging runners are provided by GitHub Actions and have not been executed from this container.
- Real device pairing, camera capture, long-duration media stability, and end-to-end LAN WebRTC.
- macOS signing and notarization. The current macOS artifacts are unsigned unless a separate signing/notarization workflow is configured.

## Release requirements

1. Push the source to `main` or `master` to run CI and update the rolling `nightly` prerelease.
2. Configure `KEYSTORE_BASE64`, `KEYSTORE_PASSWORD`, `KEY_ALIAS`, and `KEY_PASSWORD` as repository Actions secrets before a stable tag build.
3. Push the matching stable tag `v1.6.6`.
4. For each subsequent stable release, increase `VERSION_CODE` above the previous stable release. Do not reuse a build code, even if the human-readable version name changes or is reset.

A source ZIP or a successful Python test run does not mean the platform installers have already been built or published. The GitHub Actions run is the authority for those artifacts.


## Windows device-trust persistence fix

The trusted-device store now applies POSIX mode bits only on POSIX systems. Windows uses the inherited ACL from the per-user application-data directory and does not call `os.fchmod` (which is unavailable on Windows). File descriptors are explicitly transferred to the text stream and closed on every exception path before temporary-file cleanup.

## Android notification localization fix

The `NotificationChannel.apply` lambdas in `StreamingService` use the explicit `this@StreamingService` receiver when calling `UiText.get`. Within `apply`, bare `this` refers to the `NotificationChannel`, not the Android service context.

See `BUILD-FIX-DESKTOP-APK-2027-01-01.md` for details of the latest Windows and Android build fixes.


## macOS disk-space fallback

The CI macOS packaging step cleans PyInstaller/pip temporary data, creates the DMG before the ZIP to lower peak disk usage, and publishes the architecture-specific ZIP even when `hdiutil` fails specifically with an out-of-space error. Stable release validation requires both arm64 and x86_64 ZIPs; DMGs are additional installers when available.
