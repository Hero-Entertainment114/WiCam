# Build Fix 3 - Android Lint MissingPermission

Use this project archive as a complete replacement for the previous Fix 2 source. The earlier Fix 2 ZIP was stale and did not include the direct runtime permission guard in `StreamingService.kt`.

The corrected `startMicrophone()` checks `RECORD_AUDIO` directly in the same method before the `AudioRecord` constructor, rechecks immediately before construction, and handles startup exceptions by disabling microphone capture and releasing resources. Camera streaming remains independent if microphone permission is denied.

After pushing this source, run the `WiCam CI` workflow again. The Android job should pass `:app:lintDebug` if no additional lint findings remain. The 37 warnings from the previous run were warnings, not the reported blocking error; review them separately after lint succeeds.

Application version remains 1.2.1.
