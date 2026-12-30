# WiCam 1.2.1 Build Fix 4

## Reported failure

GitHub Actions failed at `:app:compileDebugKotlin`:

`MainActivity.kt:102:13 Unresolved reference: fillViewport`

## Root cause

The code assigns `fillViewport` in a Kotlin `ScrollView.apply {}` block. Android's `ScrollView` exposes this Java API through `setFillViewport(boolean)` / `isFillViewport()`, which Kotlin maps to the `isFillViewport` property. `fillViewport` is not the Kotlin property name.

## Fix

Changed:

```kotlin
fillViewport = true
```

to:

```kotlin
isFillViewport = true
```

No app version bump. This is a build fix for WiCam 1.2.1.

## Checks performed

- Confirmed the invalid `fillViewport =` assignment no longer exists under `android/`.
- Confirmed the replacement is at `MainActivity.kt:102`.
- Python compileall: passed.
- Windows Python regression suite: 51 passed.
- Android Manifest XML and GitHub Actions YAML: checked separately during packaging.

## Not verified here

Android Kotlin compilation, Android Lint, APK assembly, OBS capture, Android camera/microphone runtime and background lifecycle still require the GitHub Actions runner and physical devices. The `Unable to strip ...jni.so` lines in the supplied log are packaging notices, not the reported Kotlin compilation error.
