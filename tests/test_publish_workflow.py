from pathlib import Path


def test_publish_workflow_builds_before_oidc_publish() -> None:
    workflow = Path(".github/workflows/publish.yml").read_text(encoding="utf-8")
    build = workflow.split("  build:\n", 1)[1].split("\n  publish:\n", 1)[0]
    publish = workflow.split("\n  publish:\n", 1)[1]

    assert workflow.count("id-token: write") == 1
    assert "id-token: write" not in build
    assert "environment:" not in build
    assert "contents: read" in build
    assert "needs: build" in publish
    assert "environment: pypi" in publish
    assert "id-token: write" in publish
    assert "run:" not in publish
    assert "actions/checkout@" not in publish


def test_release_build_uses_locked_hashed_build_tools() -> None:
    workflow = Path(".github/workflows/publish.yml").read_text(encoding="utf-8")
    build = workflow.split("  build:\n", 1)[1].split("\n  publish:\n", 1)[0]

    assert "uv export --locked --group dev --no-emit-project" in build
    assert "grep -q '^hatchling=='" in build
    assert "--build-constraints" in build and "--require-hashes" in build
    assert build.index("--build-constraints") < build.index("upload-artifact")
    assert "uv build --out-dir" not in build
    assert "uv pip install" in build and 'shadow-mcp" --help' in build
    lock = Path("uv.lock").read_text(encoding="utf-8")
    assert 'name = "hatchling"' in lock
