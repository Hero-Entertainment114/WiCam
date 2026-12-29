# WiCam 1.2.1 - Lint Fix 3

## Issue
GitHub Actions failed at `:app:lintDebug` with `MissingPermission` on the `AudioRecord(...)` constructor in `StreamingService.kt`.

## Root cause
The earlier Fix 2 ZIP did not contain the in-progress source edit that placed the `RECORD_AUDIO` runtime permission check directly in `startMicrophone()`. It only relied on the `hasAudioPermission()` helper, which the lint permission data-flow check did not recognize at the sensitive call site.

## Change included in this archive
`android/app/src/main/java/com/plamezz/wicam/StreamingService.kt` now:

1. Checks `ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO)` directly inside `startMicrophone()` and returns without starting audio when permission is absent.
2. Checks the permission again immediately before constructing `AudioRecord` to reduce the race window if the permission is revoked while starting.
3. Keeps `AudioRecord(...)` inside the existing `try/catch`, so a `SecurityException` or other startup error disables microphone capture, releases a partially created recorder and leaves camera streaming independent.
4. Keeps `RECORD_AUDIO` declared in `AndroidManifest.xml`.

The Android permission callback migration in `MainActivity.kt` remains based on `ActivityResultContracts.RequestMultiplePermissions()`.

## Versioning
This is a source/build correction for WiCam 1.2.1. The application version is intentionally unchanged.

## Verification performed here
- Confirmed the permission check exists in the exact source file included in this archive.
- Confirmed the manifest declares `android.permission.RECORD_AUDIO`.
- Confirmed `MainActivity.kt` uses `RequestMultiplePermissions` and no longer overrides `onRequestPermissionsResult`.
- Ran Windows/Python source checks and archive integrity checks.

Android Gradle Lint and APK assembly still need to be run by GitHub Actions. This package is not claimed as an Android build pass until that workflow completes successfully.
