import json
import re
import sys
from pathlib import Path


def validate_release(payload: object, repository: str, commit: str, run_id: str) -> tuple[str, str]:
    if not isinstance(payload, dict) or set(payload) != {
        "repository",
        "digest",
        "commit",
        "run_id",
    }:
        raise ValueError("Invalid release manifest shape")
    expected_repository = f"ghcr.io/{repository.lower()}"
    if payload["repository"] != expected_repository:
        raise ValueError("Release image does not belong to this repository")
    digest = payload["digest"]
    if not isinstance(digest, str) or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
        raise ValueError("Release must reference an immutable SHA256 digest")
    if payload["commit"] != commit or not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise ValueError("Release does not match the triggering commit")
    if payload["run_id"] != run_id or not run_id.isdecimal():
        raise ValueError("Release does not match the triggering CI run")
    return expected_repository, digest


if __name__ == "__main__":
    image, digest = validate_release(
        json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), *sys.argv[2:5]
    )
    print(f"repository={image}")
    print(f"digest={digest}")
