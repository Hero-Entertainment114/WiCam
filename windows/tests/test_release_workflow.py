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
    assert "success()" in release_job
    assert "github.event_name == 'push'" in release_job
    assert "github.event_name == 'workflow_dispatch'" in release_job


def test_release_tag_is_derived_from_gradle_version_and_tracks_built_commit() -> None:
    assert "versionName" in WORKFLOW
    assert 'RELEASE_TAG="v${VERSION_NAME}"' in WORKFLOW
    assert 'git tag -f "$RELEASE_TAG" "$GITHUB_SHA"' in WORKFLOW
    assert 'git push --force origin "refs/tags/$RELEASE_TAG"' in WORKFLOW


def test_release_upload_replaces_existing_apk_and_checksum_assets() -> None:
    assert "gh release upload \"$RELEASE_TAG\"" in WORKFLOW
    assert "--clobber" in WORKFLOW
    assert "gh release create \"$RELEASE_TAG\"" in WORKFLOW
    assert "contents: write" in WORKFLOW
