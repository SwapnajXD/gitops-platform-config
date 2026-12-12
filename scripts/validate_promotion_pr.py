#!/usr/bin/env python3
"""Validate an untrusted PR diff using code from the checked-out base revision."""

import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.check_image_promotion import (
    APPLICATIONS,
    APPLICATIONS_BY_PATH,
    APPROVED_IMAGE_REPOSITORY,
    image_repository,
    validate,
)


FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
ENVIRONMENT_FILES = set(APPLICATIONS_BY_PATH)
POLICY_FILES = {
    ".github/workflows/promotion-freshness.yml",
    "scripts/check_image_promotion.py",
    "scripts/validate_promotion_pr.py",
    "scripts/report_commit_status.py",
    "tests/test_check_image_promotion.py",
}


def git(repository: Path, *arguments: str) -> bytes:
    return subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
    ).stdout


def latest_source_main_revision(application_name: str) -> str:
    """Resolve main only for a repository selected from the trusted application map."""
    application = APPLICATIONS.get(application_name)
    if application is None:
        raise ValueError("application is not in the trusted promotion mapping")
    source_url = f"https://github.com/{application['source_repository']}.git"
    output = subprocess.run(
        ["git", "ls-remote", "--exit-code", source_url, "refs/heads/main"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    matches = [line.split() for line in output if line.split()[-1:] == ["refs/heads/main"]]
    if len(matches) != 1 or len(matches[0]) != 2 or not FULL_SHA.fullmatch(matches[0][0]):
        raise ValueError(f"could not resolve a valid main revision for {application['source_repository']}")
    return matches[0][0]


def rollback_metadata(body: str) -> tuple[str | None, str | None]:
    reasons = []
    revisions = []
    for line in body.splitlines():
        if line.startswith("Rollback-Reason:"):
            reasons.append(line.partition(":")[2].strip())
        elif line.startswith("Rollback-Target-Revision:"):
            revisions.append(line.partition(":")[2].strip())
    if not reasons and not revisions:
        return None, None
    if len(reasons) != 1 or len(revisions) != 1:
        raise ValueError("rollback metadata must contain exactly one reason and target revision")
    return reasons[0], revisions[0]


def has_policy_change_marker(body: str) -> bool:
    count = sum(line.strip() == "Policy-Change: yes" for line in body.splitlines())
    if count > 1:
        raise ValueError("policy-change metadata must not be duplicated")
    return count == 1


def validate_pr(
    repository: Path,
    base_revision: str,
    head_revision: str,
    body: str,
) -> None:
    for label, revision in (("base", base_revision), ("head", head_revision)):
        if not FULL_SHA.fullmatch(revision):
            raise ValueError(f"{label} revision must be a full commit SHA")
    git(repository, "cat-file", "-e", f"{base_revision}^{{commit}}")
    git(repository, "cat-file", "-e", f"{head_revision}^{{commit}}")
    chart_values_path = "charts/gitops-platform-app/values.yaml"
    for label, revision in (("base", base_revision), ("proposed", head_revision)):
        chart_values = git(repository, "show", f"{revision}:{chart_values_path}").decode("utf-8")
        if image_repository(chart_values) != APPROVED_IMAGE_REPOSITORY:
            raise ValueError(f"{label} chart image repository must match the approved GHCR repository")
    changed_paths = [
        path.decode("utf-8", errors="strict")
        for path in git(
            repository,
            "diff",
            "--name-only",
            "--no-renames",
            "-z",
            f"{base_revision}...{head_revision}",
        ).split(b"\0")
        if path
    ]
    reason, target_revision = rollback_metadata(body)

    def source_revision_for(values_file: str) -> str:
        application_name, _environment = APPLICATIONS_BY_PATH[values_file]
        return latest_source_main_revision(application_name)

    if reason is not None or target_revision is not None:
        if len(changed_paths) != 1 or changed_paths[0] not in ENVIRONMENT_FILES:
            raise ValueError("rollback pull requests may change only one environment values file")
        values_file = changed_paths[0]
        validate(
            repository / values_file,
            base_revision,
            "0" * 40,
            rollback_reason=reason,
            rollback_target_revision=target_revision,
            changed_paths=changed_paths,
            head_revision=head_revision,
        )
        return

    sensitive_paths = {
        path
        for path in changed_paths
        if path.startswith(".github/workflows/")
        or path.startswith("scripts/")
        or path.startswith("tests/")
    }
    if sensitive_paths:
        if not sensitive_paths.issubset(POLICY_FILES):
            raise ValueError("unapproved workflow, script, or test changes are not allowed")
        if not has_policy_change_marker(body):
            raise ValueError("policy files require exactly one Policy-Change: yes marker")
        if set(changed_paths) != sensitive_paths:
            raise ValueError("policy changes must be isolated from environment and unrelated files")
        return
    if has_policy_change_marker(body):
        raise ValueError("policy-change marker requires changes to approved policy files only")

    for values_file in sorted(ENVIRONMENT_FILES.intersection(changed_paths)):
        validate(
            repository / values_file,
            base_revision,
            source_revision_for(values_file),
            changed_paths=changed_paths,
            head_revision=head_revision,
        )


if __name__ == "__main__":
    try:
        validate_pr(
            Path(os.environ["GITHUB_WORKSPACE"]),
            os.environ["BASE_SHA"],
            os.environ["HEAD_SHA"],
            os.environ.get("PR_BODY", ""),
        )
    except (KeyError, OSError, subprocess.CalledProcessError, UnicodeDecodeError, ValueError) as error:
        print(f"promotion validation failed: {error}", file=sys.stderr)
        raise SystemExit(1) from error
    print("promotion validation passed")
