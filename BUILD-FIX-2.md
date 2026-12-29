# WiCam 1.2.1 - GitHub build fix 2

## Root cause
GitHub Actions reached `:app:compileDebugKotlin` but Kotlin rejected the overridden
`onRequestPermissionsResult` signature in `MainActivity.kt`. The log showed that the
method no longer matched the `ComponentActivity` signature.

## Change
- Removed the deprecated `onRequestPermissionsResult` override and `ActivityCompat.requestPermissions` calls.
- Migrated permission handling to `registerForActivityResult(RequestMultiplePermissions())`, the AndroidX-recommended API.
- Camera permission remains required; microphone and notification permissions are optional.
- Retained a pending microphone-enable request until the streaming service is ready.
- Kept application version at 1.2.1. This is a build/runtime fix, not a feature release.

## Verification
- Static source checks: passed (legacy callback removed; launcher registered; all permission requests use Activity Result API).
- ZIP integrity: passed.
- Android Kotlin compilation: not run in this environment; run GitHub Actions to verify.
