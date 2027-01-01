# macOS ARM64 packaging disk-space fix

## Reported failure

`hdiutil create` failed with `No space left on device` while staging `WiCam.app` in `/Volumes/WiCam`. This happens after PyInstaller has already built the app bundle; it is a runner disk-capacity/package-staging failure, not a Python compile error.

## Changes

- Remove the PyInstaller `build/` work directory, pytest caches, Python bytecode caches, and pip download cache before macOS packaging.
- Print filesystem usage and app/work directory sizes before and after packaging for diagnosability.
- Create the DMG before creating the ZIP, so a second compressed copy of the app is not present during `hdiutil` staging.
- If `hdiutil` fails specifically because the runner is out of disk space, remove the partial DMG and continue with the portable `.zip` package. Other `hdiutil` errors still fail the job.
- When a DMG succeeds, remove the original `.app` directory, mount the DMG read-only, and produce the ZIP from the mounted app. This avoids keeping `.app` + `.dmg` + `.zip` on disk simultaneously.
- Release validation requires both `arm64` and `x86_64` macOS ZIPs. DMGs are additional installers when available.
- Updated the English, Vietnamese, Japanese, Korean, and Chinese user documentation to explain that the ZIP is guaranteed while the DMG depends on runner disk capacity.

## Validation

- `python -m pytest windows/tests -q`: 153 passed.
- `python -m compileall -q windows`: passed.
- GitHub Actions YAML parsed successfully.
- Extracted macOS packaging shell block passed `bash -n`.
- Actual `hdiutil` execution cannot be run in this Linux environment; the GitHub macOS ARM64 runner must confirm the real DMG path.
