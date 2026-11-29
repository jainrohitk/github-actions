import pytest

from scripts.validate_release import validate_release

COMMIT = "a" * 40
DIGEST = "sha256:" + "b" * 64


def manifest(**changes: object) -> dict[str, object]:
    return {
        "repository": "ghcr.io/owner/repo",
        "digest": DIGEST,
        "commit": COMMIT,
        "run_id": "123",
    } | changes


def test_release_is_bound_to_repository_commit_and_run() -> None:
    assert validate_release(manifest(), "Owner/Repo", COMMIT, "123") == (
        "ghcr.io/owner/repo",
        DIGEST,
    )


@pytest.mark.parametrize(
    "payload",
    [
        None,
        {},
        manifest(extra="ignored"),
        manifest(repository="ghcr.io/other/repo"),
        manifest(digest="latest"),
        manifest(digest=None),
        manifest(commit="c" * 40),
        manifest(run_id="124"),
    ],
)
def test_rejects_untrusted_release_manifests(payload: object) -> None:
    with pytest.raises(ValueError):
        validate_release(payload, "owner/repo", COMMIT, "123")
