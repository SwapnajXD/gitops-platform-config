#!/usr/bin/env python3
"""Fail closed when an image-reference change is not the current app main digest."""

import re
import subprocess
import sys
from pathlib import Path


TAG = re.compile(r"^sha-([0-9a-f]{40})$")
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")


def image_reference(text: str) -> tuple[str, str | None]:
    """Read a tag and optional digest, including legacy tag-only values."""
    in_image = False
    values: dict[str, str] = {}
    counts: dict[str, int] = {}
    image_blocks = 0
    for line in text.splitlines():
        if re.match(r"^image:\s*(?:#.*)?$", line):
            image_blocks += 1
            if image_blocks > 1:
                raise ValueError("expected a single image values block")
            in_image = True
            continue
        if in_image and line and not line[0].isspace() and not line.lstrip().startswith("#"):
            break
        if in_image:
            match = re.match(r"^\s+(tag|digest):\s*[\"']?([^\"'#\s]*)", line)
            if match:
                values[match.group(1)] = match.group(2)
                counts[match.group(1)] = counts.get(match.group(1), 0) + 1
    if image_blocks != 1 or counts.get("tag") != 1 or not values.get("tag"):
        raise ValueError("expected one non-empty image.tag in environment values")
    if counts.get("digest", 0) > 1:
        raise ValueError("expected at most one image.digest in environment values")
    digest = values.get("digest") or None
    return values["tag"], digest


def validate(values_path: Path, base_revision: str, app_main_revision: str) -> bool:
    repository = subprocess.run(
        ["git", "-C", str(values_path.resolve().parent), "rev-parse", "--show-toplevel"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    relative_path = values_path.resolve().relative_to(repository)
    base_text = subprocess.run(
        ["git", "-C", repository, "show", f"{base_revision}:{relative_path.as_posix()}"],
        check=True, capture_output=True, text=True,
    ).stdout
    head_text = values_path.read_text()
    old = image_reference(base_text)
    new = image_reference(head_text)
    if old == new:
        return False
    match = TAG.fullmatch(new[0])
    if not match:
        raise ValueError("promoted image tag must be sha- plus a full commit SHA")
    if not new[1] or not DIGEST.fullmatch(new[1]):
        raise ValueError("promoted image must include a valid immutable sha256 digest")
    if match.group(1) != app_main_revision:
        raise ValueError("image commit is stale or differs from the current application main")
    return True


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("usage: check_image_promotion.py VALUES_FILE BASE_REVISION CURRENT_APP_MAIN_SHA")
    try:
        changed = validate(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        raise SystemExit(str(error)) from error
    print("image promotion validated" if changed else "image reference unchanged; no promotion check needed")
