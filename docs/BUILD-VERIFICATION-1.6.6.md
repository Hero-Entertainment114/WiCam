# WiCam 1.6.6 source verification

This document distinguishes checks performed in the development container from builds that must run on GitHub-hosted platform runners.

## Completed locally

- Python regression suite: **148 passed**.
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
