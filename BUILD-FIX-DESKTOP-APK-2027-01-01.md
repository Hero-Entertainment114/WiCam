# WiCam 1.6.6 desktop test and APK build fixes

## Windows desktop test failures

`DeviceTrustStore._save()` previously called `os.fchmod()` unconditionally. CPython on Windows does not provide `os.fchmod`; the exception happened after `mkstemp()` opened a file descriptor and left that descriptor open, which then caused Windows to reject deletion of the temporary file with `PermissionError: [WinError 32]`.

The save path now:

- applies POSIX mode bits only on POSIX systems;
- relies on the ACL inherited from the per-user application-data directory on Windows;
- transfers descriptor ownership to the file object explicitly;
- closes any descriptor not transferred successfully;
- uses atomic `os.replace()` and cleans the temporary path on all normal exception paths.

Two regression tests cover an environment without `os.fchmod` and cleanup after JSON serialization failure.

## Android APK compilation failures

Inside `NotificationChannel(...).apply { ... }`, Kotlin's `this` refers to the `NotificationChannel`, not the enclosing Android service. `UiText.get()` requires a `Context`, so both notification-channel descriptions now explicitly use `this@StreamingService`.

Affected locations:

- `StreamingService.kt`, security quarantine notification channel description.
- `StreamingService.kt`, security alert notification channel description.

## Verification performed

- `python -m pytest windows/tests -q`: 151 passed.
- Python source compilation: passed.
- Static source regression checks ensure notification-channel descriptions use the service context.

## Not verified here

The current environment does not have the Android Gradle toolchain or a Windows runner. Re-run the Windows pytest job and Android `assembleRelease` on GitHub Actions to confirm the native platform behavior. Do not mark a release as complete until those jobs pass.
