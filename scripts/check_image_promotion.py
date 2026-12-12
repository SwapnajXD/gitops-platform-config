#!/usr/bin/env python3
"""Fail closed when an image-reference change is not the current app main digest."""

import hashlib
import json
import re
import subprocess
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen


TAG = re.compile(r"^sha-([0-9a-f]{40})$")
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
SOURCE_SHA = re.compile(r"^[0-9a-f]{40}$")
APPROVED_IMAGE_REPOSITORY = "ghcr.io/swapnajxd/gitops-platform-app"
APPLICATIONS = {
    "gitops-platform-app": {
        "source_repository": "SwapnajXD/gitops-platform-app",
        "image_repository": APPROVED_IMAGE_REPOSITORY,
        "registry_path": "swapnajxd/gitops-platform-app",
        "environment_paths": {
            "dev": "envs/dev/values.yaml",
            "prod": "envs/prod/values.yaml",
        },
        "require_environment_repository": False,
    },
    "deploylab": {
        "source_repository": "SwapnajXD/DeployLab",
        "image_repository": "ghcr.io/swapnajxd/deploylab",
        "registry_path": "swapnajxd/deploylab",
        "environment_paths": {
            "dev": "envs/deploylab/dev/values.yaml",
            "prod": "envs/deploylab/prod/values.yaml",
        },
        "require_environment_repository": True,
    },
}
APPLICATIONS_BY_PATH = {
    path: (name, environment)
    for name, application in APPLICATIONS.items()
    for environment, path in application["environment_paths"].items()
}
REGISTRY_REPOSITORIES = {
    application["image_repository"]: application["registry_path"]
    for application in APPLICATIONS.values()
}
MANIFEST_MEDIA_TYPES = {
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.docker.distribution.manifest.v2+json",
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.oci.image.manifest.v1+json",
}
GHCR_HOST = "ghcr.io"
GHCR_TOKEN_URLS = {
    f"https://{GHCR_HOST}/token?{urlencode({'service': GHCR_HOST, 'scope': f'repository:{registry_path}:pull'})}"
    for registry_path in REGISTRY_REPOSITORIES.values()
}
TOKEN_RESPONSE_LIMIT = 64 * 1024
TOKEN_LIMIT = 8192


def _registry_path(repository: str) -> str:
    try:
        return REGISTRY_REPOSITORIES[repository]
    except KeyError as error:
        raise ValueError("image repository must match an approved application mapping") from error


def _token_url(registry_path: str) -> str:
    query = urlencode({"service": GHCR_HOST, "scope": f"repository:{registry_path}:pull"})
    return f"https://{GHCR_HOST}/token?{query}"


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


class _DenyRedirects(HTTPRedirectHandler):
    """Do not forward registry requests or bearer tokens through redirects."""

    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def _trusted_open(request: Request, timeout: int, opener=None):
    parsed = urlsplit(request.full_url)
    if (
        parsed.scheme != "https"
        or parsed.hostname != GHCR_HOST
        or parsed.port not in (None, 443)
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
    ):
        raise ValueError("registry authentication is restricted to trusted GHCR HTTPS endpoints")
    token_endpoint = request.full_url in GHCR_TOKEN_URLS
    manifest_endpoint = any(
        re.fullmatch(rf"/v2/{re.escape(registry_path)}/manifests/sha-[0-9a-f]{{40}}", parsed.path)
        for registry_path in REGISTRY_REPOSITORIES.values()
    ) and not parsed.query
    if not (token_endpoint or manifest_endpoint):
        raise ValueError("registry request is outside the approved GHCR endpoints")
    if opener is not None:
        return opener(request, timeout=timeout)
    return build_opener(_DenyRedirects()).open(request, timeout=timeout)


def _read_token(registry_path: str, opener=None) -> str:
    token_url = _token_url(registry_path)
    request = Request(
        token_url,
        headers={"Accept": "application/json", "User-Agent": "gitops-image-promotion-validator"},
    )
    try:
        with _trusted_open(request, 10, opener) as response:
            if getattr(response, "geturl", lambda: request.full_url)() != request.full_url:
                raise ValueError("GHCR token endpoint redirected unexpectedly")
            body = response.read(TOKEN_RESPONSE_LIMIT + 1)
    except HTTPError as error:
        status = error.code
        error.close()
        raise ValueError(f"anonymous GHCR token request failed with HTTP {status}") from error
    except (URLError, TimeoutError, OSError) as error:
        raise ValueError("anonymous GHCR token request failed") from error

    if len(body) > TOKEN_RESPONSE_LIMIT:
        raise ValueError("GHCR token response exceeds the allowed size")
    try:
        payload = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("GHCR returned a malformed token response") from error
    if not isinstance(payload, dict):
        raise ValueError("GHCR returned a malformed token response")
    token = payload.get("token")
    if (
        not isinstance(token, str)
        or not token
        or len(token) > TOKEN_LIMIT
        or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token)
    ):
        raise ValueError("GHCR returned a malformed token response")
    return token


def _manifest_response(request: Request, opener=None) -> tuple[bytes, str, str]:
    with _trusted_open(request, 20, opener) as response:
        if getattr(response, "geturl", lambda: request.full_url)() != request.full_url:
            raise ValueError("GHCR manifest endpoint redirected unexpectedly")
        body = response.read(4 * 1024 * 1024 + 1)
        content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip()
        registry_digest = response.headers.get("Docker-Content-Digest", "")
    return body, content_type, registry_digest


def resolve_registry_digest(
    repository: str,
    tag: str,
    *,
    opener=None,
) -> str:
    """Resolve the manifest digest through the public GHCR Bearer flow only."""
    registry_path = _registry_path(repository)
    if not TAG.fullmatch(tag):
        raise ValueError("registry lookup requires a full commit SHA image tag")
    manifest_url = f"https://{GHCR_HOST}/v2/{registry_path}/manifests/{tag}"
    try:
        request = Request(
            manifest_url,
            headers={
                "Accept": ", ".join(sorted(MANIFEST_MEDIA_TYPES)),
                "User-Agent": "gitops-image-promotion-validator",
            },
        )
        response = _manifest_response(request, opener)
    except HTTPError as error:
        status = error.code
        error.close()
        if status == 404:
            raise ValueError("image tag is missing from the approved GHCR repository") from error
        if status != 401:
            raise ValueError(f"GHCR registry lookup failed with HTTP {status}") from error
        token = _read_token(registry_path, opener)
        authenticated_request = Request(
            manifest_url,
            headers={
                "Accept": ", ".join(sorted(MANIFEST_MEDIA_TYPES)),
                "Authorization": f"Bearer {token}",
                "User-Agent": "gitops-image-promotion-validator",
            },
        )
        try:
            response = _manifest_response(authenticated_request, opener)
        except HTTPError as retry_error:
            status = retry_error.code
            retry_error.close()
            if status == 404:
                raise ValueError("image tag is missing from the approved GHCR repository") from retry_error
            if status == 401:
                raise ValueError("GHCR manifest request remained unauthorized after one token retry") from retry_error
            raise ValueError(f"GHCR registry lookup failed with HTTP {status}") from retry_error
        except (URLError, TimeoutError, OSError) as error:
            raise ValueError("GHCR registry lookup failed") from error
    except (URLError, TimeoutError, OSError) as error:
        raise ValueError("GHCR registry lookup failed") from error

    body, content_type, registry_digest = response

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


def _git_file_at_revision_if_present(repository: str, revision: str, relative_path: str) -> str | None:
    paths = _git_output(repository, "ls-tree", "-r", "--name-only", revision, "--", relative_path)
    if relative_path not in paths.splitlines():
        return None
    return _git_file_at_revision(repository, revision, relative_path)


def _validate_environment_repository(text: str, application: dict, label: str) -> None:
    repository_override = image_repository(text)
    expected = application["image_repository"]
    if application["require_environment_repository"]:
        if repository_override != expected:
            raise ValueError(
                f"{label} image repository must match the approved application repository (approved GHCR repository)"
            )
    elif repository_override not in (None, expected):
        raise ValueError(
            f"{label} image repository must match the approved application repository (approved GHCR repository)"
        )


def _validate_promotion_reference(
    application: dict,
    new: tuple[str, str | None],
    source_main_revision: str,
) -> bool:
    match = TAG.fullmatch(new[0])
    if not match:
        raise ValueError("promoted image tag must be sha- plus a full commit SHA")
    if not new[1] or not DIGEST.fullmatch(new[1]):
        raise ValueError("promoted image must include a valid immutable sha256 digest")
    if not SOURCE_SHA.fullmatch(source_main_revision) or match.group(1) != source_main_revision:
        raise ValueError("image commit is stale or differs from the current application main")
    resolved_digest = resolve_registry_digest(application["image_repository"], new[0])
    if new[1] != resolved_digest:
        raise ValueError("image digest does not match the registry-resolved digest for its commit tag")
    return True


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
    application: dict,
) -> bool:
    if not reason or not reason.strip():
        raise ValueError("rollback reason is required")
    if not target_revision or not SOURCE_SHA.fullmatch(target_revision):
        raise ValueError("rollback target must be a full config commit SHA")

    environment_path = relative_path.as_posix()
    if environment_path not in application["environment_paths"].values():
        raise ValueError("rollback may change only one environment values file")
    if changed_paths != [environment_path]:
        raise ValueError("rollback pull requests may change only the selected environment values file")

    first_parent_history = set(
        _git_output(repository, "rev-list", "--first-parent", base_revision).splitlines()
    )
    if target_revision not in first_parent_history:
        raise ValueError("rollback target must belong to the base branch first-parent history")

    historical_text = _git_file_at_revision(repository, target_revision, environment_path)
    _validate_environment_repository(historical_text, application, "historical")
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
    directory = values_path.resolve().parent
    while not directory.is_dir():
        directory = directory.parent
    repository = _git_output(str(directory), "rev-parse", "--show-toplevel")
    relative_path = values_path.resolve().relative_to(repository)
    relative_name = relative_path.as_posix()
    application_name, environment = APPLICATIONS_BY_PATH.get(relative_name, (None, None))
    if application_name is None:
        raise ValueError("environment values file is not approved for image promotion")
    application = APPLICATIONS[application_name]
    base_text = _git_file_at_revision_if_present(repository, base_revision, relative_name)
    head_text = (
        _git_file_at_revision(repository, head_revision, relative_name)
        if head_revision is not None
        else values_path.read_text()
    )
    new = image_reference(head_text)
    _validate_environment_repository(head_text, application, "proposed")

    if base_text is None:
        if rollback_reason is not None or rollback_target_revision is not None:
            raise ValueError("rollback requires an existing environment image reference")
        if application_name != "deploylab" or changed_paths != [relative_name]:
            raise ValueError("initial image registration must add only one approved DeployLab environment file")
        if environment == "prod":
            dev_path = application["environment_paths"]["dev"]
            dev_text = _git_file_at_revision(repository, base_revision, dev_path)
            _validate_environment_repository(dev_text, application, "dev")
            dev_reference = image_reference(dev_text)
            if dev_reference != new:
                raise ValueError("initial production registration must match the image already promoted to dev")
        return _validate_promotion_reference(application, new, app_main_revision)

    _validate_environment_repository(base_text, application, "base")
    old = image_reference(base_text)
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
            application,
        )
    if old == new:
        return False
    return _validate_promotion_reference(application, new, app_main_revision)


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
