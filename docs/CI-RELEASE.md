# WiCam automated builds and releases

This repository uses GitHub Actions to validate and package WiCam.

## What happens on push

- Every branch push runs Android build checks, desktop Python tests, and the Windows one-file EXE build.
- A push to `main` or `master` publishes or updates the `nightly` prerelease with the Windows EXE and Android APK. If Android signing secrets are not configured, the Android artifact is a debug APK and is named `WiCam-debug.apk`.
- Pull requests run validation and packaging checks but do not publish a Release.
- A `vX.Y.Z` tag publishes a stable Release only when a signed Android release APK is produced and the tag matches `versionName` in `android/app/build.gradle.kts`.

## Android release signing

Create a signing keystore locally and store it securely. Do not commit the keystore or its passwords. Configure these repository Actions secrets:

- `KEYSTORE_BASE64`: Base64-encoded keystore file.
- `KEYSTORE_PASSWORD`: keystore password.
- `KEY_ALIAS`: key alias.
- `KEY_PASSWORD`: key password.

The keystore must be the same one used for any existing public Android release. Changing the signing key prevents Android from installing the new APK as an update over an app signed with the previous key.

## Publishing a stable version

1. Update `versionName` and increment `versionCode` in `android/app/build.gradle.kts`.
2. Commit and push the change to `main`.
3. Wait for the complete GitHub Actions workflow to pass.
4. Create and push the matching tag, for example `v1.6.5` when `versionName` is `1.6.5`.
5. The tag workflow builds the Android APK and Windows EXE, then attaches both packages and SHA-256 checksums to the GitHub Release.

A stable release is not published if the Android APK is unsigned, if the tag does not match the Gradle version, or if any required build/test job fails.
