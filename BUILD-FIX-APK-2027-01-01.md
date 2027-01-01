# Android APK Build Fix — 2027-01-01

This patch fixes the Kotlin compilation errors reported by the `:app:compileReleaseKotlin` task.

## Changes

1. `MainActivity.kt`: qualify the Activity receiver as `this@MainActivity` inside the `ServiceConnection` callback when looking up localized text.
2. `MainActivity.kt`: add the missing `FIELD` color used by the pairing-code and challenge-code fields.
3. `MainActivity.kt`: qualify the Activity receiver as `this@MainActivity` inside the `ScanOptions.apply` block when setting the QR prompt.
4. `ReceiverView.kt`: replace the invalid `HttpsURLConnection.close()` call with a request/response read followed by `disconnect()`. Reading the response first ensures the one-shot cancellation request reaches the server before the connection is torn down.

## Validation

- Python regression suite: 128 passed.
- Python compileall: passed.
- Android Gradle build: not run in this environment because the Android SDK and Gradle installation are not present. Run `gradle --project-dir android --no-daemon :app:assembleRelease` (or the repository GitHub Actions workflow) to confirm the Android build.

The application version remains `1.6.4` / versionCode `12`; this is a build-fix source update, not a version release.
