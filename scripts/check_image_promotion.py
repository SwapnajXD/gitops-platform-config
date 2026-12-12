#!/usr/bin/env python3
"""Fail closed when an image-reference change is not the current app main digest."""

import hashlib
import json
import re
import subprocess
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from pathlib import Path


TAG = re.compile(r"^sha-([0-9a-f]{40})$")
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
SOURCE_SHA = re.compile(r"^[0-9a-f]{40}$")
APPROVED_IMAGE_REPOSITORY = "ghcr.io/swapnajxd/gitops-platform-app"
MANIFEST_MEDIA_TYPES = {
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.docker.distribution.manifest.v2+json",
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.oci.image.manifest.v1+json",
}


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


def image_repository(text: str) -> str | None:
    """Read an optional image.repository override from an environment/chart file."""
    in_image = False
    values = []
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
            match = re.match(r"^\s+repository:\s*[\"']?([^\"'#\s]*)", line)
            if match:
                values.append(match.group(1))
    if image_blocks != 1:
        raise ValueError("expected a single image values block")
    if len(values) > 1:
        raise ValueError("expected at most one image.repository value")
    if values and not values[0]:
        raise ValueError("image.repository must not be empty")
    return values[0] if values else None


def resolve_registry_digest(
    repository: str,
    tag: str,
    *,
    opener=urlopen,
) -> str:
    """Resolve the immutable manifest digest from the public approved GHCR package."""
    if repository != APPROVED_IMAGE_REPOSITORY:
        raise ValueError("image repository must match the approved GHCR repository")
    if not TAG.fullmatch(tag):
        raise ValueError("registry lookup requires a full commit SHA image tag")
    request = Request(
        f"https://ghcr.io/v2/swapnajxd/gitops-platform-app/manifests/{tag}",
        headers={
            "Accept": ", ".join(sorted(MANIFEST_MEDIA_TYPES)),
            "User-Agent": "gitops-image-promotion-validator",
        },
    )
    try:
        with opener(request, timeout=20) as response:
            body = response.read(4 * 1024 * 1024 + 1)
            content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip()
            registry_digest = response.headers.get("Docker-Content-Digest", "")
    except HTTPError as error:
        status = error.code
        error.close()
        if status == 404:
            raise ValueError("image tag is missing from the approved GHCR repository") from error
        raise ValueError(f"GHCR registry lookup failed with HTTP {status}") from error
    except (URLError, TimeoutError, OSError) as error:
        raise ValueError("GHCR registry lookup failed") from error

    if len(body) > 4 * 1024 * 1024:
        raise ValueError("GHCR manifest response exceeds the allowed size")
    if not DIGEST.fullmatch(registry_digest):
        raise ValueError("GHCR response has a missing or malformed manifest digest")
    if content_type not in MANIFEST_MEDIA_TYPES:
        raise ValueError("GHCR response has a missing or unsupported manifest media type")
    try:
        manifest = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("GHCR returned a malformed manifest") from error
    if not isinstance(manifest, dict) or manifest.get("schemaVersion") != 2:
        raise ValueError("GHCR returned a malformed manifest")
    body_media_type = manifest.get("mediaType")
    if body_media_type not in MANIFEST_MEDIA_TYPES or body_media_type != content_type:
        raise ValueError("GHCR manifest media type does not match its response header")
    body_digest = "sha256:" + hashlib.sha256(body).hexdigest()
    if body_digest != registry_digest:
        raise ValueError("GHCR manifest body does not match its declared digest")
    return registry_digest


def without_image_reference_values(text: str) -> str:
    """Preserve the values document while replacing only image.tag/digest values."""
    lines = text.splitlines(keepends=True)
    in_image = False
    image_blocks = 0
    for index, line in enumerate(lines):
        if re.match(r"^image:\s*(?:#.*)?(?:\r?\n)?$", line):
            image_blocks += 1
            in_image = True
            continue
        if in_image and line.strip() and not line[0].isspace() and not line.lstrip().startswith("#"):
            in_image = False
        if not in_image:
            continue
        match = re.match(
            r"^([ \t]+(?:tag|digest)[ \t]*:[ \t]*)([^#\r\n]*?)([ \t]*(?:#.*)?)(\r?\n?)$",
            line,
        )
        if match:
            lines[index] = f"{match.group(1)}<image-reference>{match.group(3)}{match.group(4)}"
    if image_blocks != 1:
        raise ValueError("expected a single image values block")
    return "".join(lines)


def _git_output(repository: str, *arguments: str) -> str:
    return subprocess.run(
        ["git", "-C", repository, *arguments],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _git_file_at_revision(repository: str, revision: str, relative_path: str) -> str:
    return subprocess.run(
        ["git", "-C", repository, "show", f"{revision}:{relative_path}"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def _validate_rollback(
    repository: str,
    relative_path: Path,
    base_revision: str,
    head_text: str,
    old: tuple[str, str | None],
    new: tuple[str, str | None],
    reason: str | None,
    target_revision: str | None,
    changed_paths: list[str] | None,
) -> bool:
    if not reason or not reason.strip():
        raise ValueError("rollback reason is required")
    if not target_revision or not SOURCE_SHA.fullmatch(target_revision):
        raise ValueError("rollback target must be a full config commit SHA")

    environment_path = relative_path.as_posix()
    if environment_path not in {"envs/dev/values.yaml", "envs/prod/values.yaml"}:
        raise ValueError("rollback may change only one environment values file")
    if changed_paths != [environment_path]:
        raise ValueError("rollback pull requests may change only the selected environment values file")

    first_parent_history = set(
        _git_output(repository, "rev-list", "--first-parent", base_revision).splitlines()
    )
    if target_revision not in first_parent_history:
        raise ValueError("rollback target must belong to the base branch first-parent history")

    historical_text = _git_file_at_revision(repository, target_revision, environment_path)
    if image_repository(historical_text) not in (None, APPROVED_IMAGE_REPOSITORY):
        raise ValueError("historical image repository does not match the approved GHCR repository")
    historical = image_reference(historical_text)
    if historical[1] is None or not DIGEST.fullmatch(historical[1]):
        raise ValueError("rollback target must be a historical immutable tag and digest")
    if old[1] is None or not DIGEST.fullmatch(old[1]):
        raise ValueError("current image reference must be immutable before rollback")
    if not TAG.fullmatch(old[0]):
        raise ValueError("current image tag must contain a full commit SHA before rollback")
    if new[1] is None or not DIGEST.fullmatch(new[1]):
        raise ValueError("rollback target must include a valid immutable digest")
    if not TAG.fullmatch(new[0]):
        raise ValueError("rollback target tag must contain a full commit SHA")
    if new != historical:
        raise ValueError("rollback tag and digest must exactly match the selected historical revision")
    if old == new:
        raise ValueError("rollback target already matches the current image reference")
    if without_image_reference_values(
        _git_file_at_revision(repository, base_revision, environment_path)
    ) != without_image_reference_values(head_text):
        raise ValueError("rollback may change only image.tag and image.digest values")
    return True


def validate(
    values_path: Path,
    base_revision: str,
    app_main_revision: str,
    *,
    rollback_reason: str | None = None,
    rollback_target_revision: str | None = None,
    changed_paths: list[str] | None = None,
    head_revision: str | None = None,
) -> bool:
    repository = _git_output(str(values_path.resolve().parent), "rev-parse", "--show-toplevel")
    relative_path = values_path.resolve().relative_to(repository)
    base_text = _git_file_at_revision(repository, base_revision, relative_path.as_posix())
    head_text = (
        _git_file_at_revision(repository, head_revision, relative_path.as_posix())
        if head_revision is not None
        else values_path.read_text()
    )
    old = image_reference(base_text)
    new = image_reference(head_text)
    for label, text in (("base", base_text), ("proposed", head_text)):
        repository_override = image_repository(text)
        if repository_override not in (None, APPROVED_IMAGE_REPOSITORY):
            raise ValueError(f"{label} image repository must match the approved GHCR repository")
    if rollback_reason is not None or rollback_target_revision is not None:
        return _validate_rollback(
            repository,
            relative_path,
            base_revision,
            head_text,
            old,
            new,
            rollback_reason,
            rollback_target_revision,
            changed_paths,
        )
    if old == new:
        return False
    match = TAG.fullmatch(new[0])
    if not match:
        raise ValueError("promoted image tag must be sha- plus a full commit SHA")
    if not new[1] or not DIGEST.fullmatch(new[1]):
        raise ValueError("promoted image must include a valid immutable sha256 digest")
    if match.group(1) != app_main_revision:
        raise ValueError("image commit is stale or differs from the current application main")
    resolved_digest = resolve_registry_digest(APPROVED_IMAGE_REPOSITORY, new[0])
    if new[1] != resolved_digest:
        raise ValueError("image digest does not match the registry-resolved digest for its commit tag")
    return True


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("values_file")
    parser.add_argument("base_revision")
    parser.add_argument("current_app_main_sha")
    parser.add_argument("--rollback-reason")
    parser.add_argument("--rollback-target-revision")
    parser.add_argument("--changed-path", action="append")
    parser.add_argument("--head-revision")
    arguments = parser.parse_args()
    try:
        changed = validate(
            Path(arguments.values_file),
            arguments.base_revision,
            arguments.current_app_main_sha,
            rollback_reason=arguments.rollback_reason,
            rollback_target_revision=arguments.rollback_target_revision,
            changed_paths=arguments.changed_path,
            head_revision=arguments.head_revision,
        )
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        raise SystemExit(str(error)) from error
    print("image promotion validated" if changed else "image reference unchanged; no promotion check needed")
