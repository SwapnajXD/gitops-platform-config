#!/usr/bin/env python3
"""Publish the trusted promotion result against the exact pull request head."""

import json
import os
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


STATUS_CONTEXT = "gitops/promotion-policy"
VALID_STATES = {"pending", "success", "failure"}
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")


def report_status(repository: str, revision: str, state: str, token: str, api_url: str) -> None:
    if not FULL_SHA.fullmatch(revision):
        raise ValueError("status target must be the exact full PR head SHA")
    if state not in VALID_STATES:
        raise ValueError("status state must be pending, success, or failure")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ValueError("invalid repository name")
    payload = json.dumps(
        {
            "state": state,
            "context": STATUS_CONTEXT,
            "description": f"Trusted promotion validation: {state}",
        }
    ).encode()
    request = Request(
        f"{api_url.rstrip('/')}/repos/{repository}/statuses/{revision}",
        data=payload,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=20) as response:
            if response.status != 201:
                raise RuntimeError(f"status API returned HTTP {response.status}")
    except (HTTPError, URLError) as error:
        raise RuntimeError("could not publish the required promotion status") from error


if __name__ == "__main__":
    try:
        report_status(
            os.environ["GITHUB_REPOSITORY"],
            os.environ["HEAD_SHA"],
            os.environ["STATUS_STATE"],
            os.environ["GITHUB_TOKEN"],
            os.environ.get("GITHUB_API_URL", "https://api.github.com"),
        )
    except (KeyError, ValueError, RuntimeError) as error:
        print(f"status reporting failed: {error}", file=sys.stderr)
        raise SystemExit(1) from error
