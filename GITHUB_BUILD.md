# WiCam GitHub build and release workflow

## CI checks and outputs

- Android: JDK 17, Android SDK 36, Gradle 8.13, debug APK assembly, unit-test task and Android lint.
- Windows receiver: Python 3.12, CI-only dependencies, bytecode compilation and image helper tests.
- Actions artifact: `WiCam-debug-apk`, containing `WiCam-debug.apk` and `SHA256SUMS.txt` (30-day retention).
- Failure evidence: Android Gradle reports, when generated, are uploaded for seven days.
- GitHub Release: pushing a new `v*` tag creates a Release and attaches the APK plus checksum, but only if Android and Windows checks pass.

## Start a normal build

Push to `main`/`master`, open/update a pull request, or use **Actions → WiCam CI → Run workflow**. Open the completed run and download `WiCam-debug-apk` under **Artifacts**.

No personal access token or signing key is needed for a debug build. The output is an unsigned debug APK for testing, not a production-signed APK.

## Publish a GitHub Release

After CI passes, create a new tag and push it:

```bash
git tag v1.2.1-ci.1
git push origin v1.2.1-ci.1
```

The release job uses the built-in `GITHUB_TOKEN` with `contents: write` scoped to that job. It verifies the tag and APK checksum before creating the Release. Do not reuse an existing tag.

## Why the artifact is explicit

Gradle builds under `android/`, then the workflow verifies `android/app/build/outputs/apk/debug/app-debug.apk`, copies it to `${GITHUB_WORKSPACE}/dist/WiCam-debug.apk`, and uploads absolute workspace paths. This ensures the artifact step does not depend on the shell's working directory.

The APK artifact is still uploaded when assembly succeeds but a later test/lint check fails, so the APK can be inspected. A Release is only created when all required CI jobs pass.

## Debugging

1. Open the failed workflow run and expand the first failed step.
2. If APK assembly fails, inspect the Gradle error before the final `BUILD FAILED` line.
3. If assembly passes but upload fails, inspect the `Build and verify debug APK exists` step and the printed Android output file list.
4. If a Release does not appear, confirm that the workflow was triggered by a new `v*` tag and that both Android and Windows jobs passed.
5. Remove pairing codes and `?token=...` URLs before sharing logs.
