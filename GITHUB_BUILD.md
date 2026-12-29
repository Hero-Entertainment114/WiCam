# WiCam GitHub build and maintenance

## What CI checks

- Android: JDK 17, Android SDK 36, Gradle 8.13, APK assembly, local unit-test
  task and Android lint.
- Windows receiver: supported Python 3.12 dependency installation, Python
  bytecode compilation and image-aspect-ratio unit tests.
- Artifact: unsigned debug APK, uploaded as `WiCam-debug-apk` for 14 days.
- Failure evidence: Android Gradle reports, when generated, are uploaded for
  seven days.

## Start a build

Push a commit, open/update a pull request, or open **Actions → WiCam CI → Run
workflow** in GitHub. No API key, personal access token, Android signing key or
other secret is needed for the debug build.

The repository root must contain `.github/workflows/ci.yml`, `android/` and
`windows/`. If you upload the ZIP contents through GitHub Desktop or Git, make
sure the hidden `.github` directory is included.

## Get the APK

Open the successful workflow run and download the `WiCam-debug-apk` artifact.
Inside it, the file is `app-debug.apk`. It is an unsigned debug build for
installation/testing, not a signed release build.

## Debugging

1. Open the failed workflow run.
2. Expand the first failing step in the relevant job.
3. For Android, capture the first Kotlin `e:` message and the final Gradle task
   failure. Download `WiCam-Android-build-reports` if present.
4. For Windows, include the pip, compileall or pytest failure details.
5. Remove pairing codes and `?token=...` URLs before sharing logs.

## Keeping dependencies current

Dependabot opens weekly pull requests for GitHub Actions, Gradle and Python
requirements. Review its changelog and compatibility notes, then rely on the CI
workflow before merging. Do not merge an upgrade merely because Dependabot
opened it.

## Release signing

CI deliberately does not sign an APK. A production signing workflow should only
be added after the debug build and device tests are reliable. Store signing
material in GitHub Actions Secrets, never in source control.
