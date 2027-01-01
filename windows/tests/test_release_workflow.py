from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")


def test_release_workflow_runs_for_main_branches_and_manual_dispatch() -> None:
    assert "branches:" in WORKFLOW
    assert "- main" in WORKFLOW
    assert "- master" in WORKFLOW
    assert "workflow_dispatch:" in WORKFLOW
    assert "pull_request:" in WORKFLOW


def test_release_is_gated_by_android_and_windows_checks() -> None:
    release_job = WORKFLOW.split("\n  release:", 1)[1]
    assert "- android" in release_job
    assert "- windows-python" in release_job
    assert "- windows-exe" in release_job
    assert "success()" in release_job
    assert "github.event_name == 'push'" in release_job
    assert "github.event_name == 'workflow_dispatch'" in release_job


def test_stable_release_tag_must_match_gradle_version() -> None:
    assert "versionName" in WORKFLOW
    assert 'RELEASE_TAG="v${VERSION_NAME}"' in WORKFLOW
    assert '"${GITHUB_REF_TYPE}" == "tag"' in WORKFLOW
    assert '"${GITHUB_REF_NAME}" != "$VERSION_TAG"' in WORKFLOW
    assert 'git push --force origin' not in WORKFLOW


def test_release_uploads_both_apk_and_exe_and_supports_unsigned_nightly() -> None:
    assert "gh release upload \"$RELEASE_TAG\"" in WORKFLOW
    assert "--clobber" in WORKFLOW
    assert "gh release create \"$RELEASE_TAG\"" in WORKFLOW
    assert "WiCam.exe" in WORKFLOW
    assert "WiCam-debug.apk" in WORKFLOW
    assert "--prerelease" in WORKFLOW
    assert "windows-exe" in WORKFLOW
    assert "contents: write" in WORKFLOW


def test_branch_push_is_nightly_and_stable_release_requires_a_version_tag() -> None:
    assert "tags:" in WORKFLOW
    assert "startsWith(github.ref, 'refs/tags/v')" in WORKFLOW
    assert '"${GITHUB_REF_TYPE}" == "tag"' in WORKFLOW
    assert 'RELEASE_TAG=nightly' in WORKFLOW
    assert "git push --force origin" not in WORKFLOW
