import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from scripts.check_image_promotion import resolve_registry_digest, validate
from scripts.validate_promotion_pr import latest_source_main_revision, rollback_metadata, validate_pr


SHA = "a" * 40
DIGEST = "sha256:" + "b" * 64
DEPLOYLAB_SHA = "2bd8bca76f92c465fcba8a9d512fd01b5ca8a1a5"
DEPLOYLAB_DIGEST = "sha256:8f936a5ae77ce956a89aace108f015d1a7a9c6b79eb6e79ecf2409fc006c8060"
TARGET_SHA = "d" * 40
TARGET_DIGEST = "sha256:" + "e" * 64
SIDE_SHA = "f" * 40
SIDE_DIGEST = "sha256:" + "1" * 64
LEGACY = "image:\n  tag: sha-a787e8f\n"


def repository_with_base(
    values: str,
    prod_values: str | None = None,
) -> tuple[tempfile.TemporaryDirectory, Path, str]:
    temporary = tempfile.TemporaryDirectory()
    repo = Path(temporary.name)
    (repo / "envs/dev").mkdir(parents=True)
    (repo / "envs/prod").mkdir(parents=True)
    (repo / "charts/gitops-platform-app").mkdir(parents=True)
    path = repo / "envs/dev/values.yaml"
    path.write_text(values)
    (repo / "envs/prod/values.yaml").write_text(prod_values if prod_values is not None else values)
    (repo / "charts/gitops-platform-app/values.yaml").write_text(
        "image:\n  repository: ghcr.io/swapnajxd/gitops-platform-app\n"
    )
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.invalid"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "test"], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "base"], check=True)
    base = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    return temporary, path, base


def commit_file(repo: Path, path: Path, text: str, message: str) -> str:
    path.write_text(text)
    subprocess.run(["git", "-C", str(repo), "add", str(path.relative_to(repo))], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", message], check=True)
    return subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()


def deploylab_repository_with_base(dev_values: str | None = None) -> tuple[tempfile.TemporaryDirectory, Path, str]:
    temporary = tempfile.TemporaryDirectory()
    repo = Path(temporary.name)
    (repo / "envs/dev").mkdir(parents=True)
    (repo / "envs/prod").mkdir(parents=True)
    (repo / "charts/gitops-platform-app").mkdir(parents=True)
    (repo / "envs/dev/values.yaml").write_text(LEGACY)
    (repo / "envs/prod/values.yaml").write_text(LEGACY)
    (repo / "charts/gitops-platform-app/values.yaml").write_text(
        "image:\n  repository: ghcr.io/swapnajxd/gitops-platform-app\n"
    )
    path = repo / "envs/deploylab/dev/values.yaml"
    if dev_values is not None:
        path.parent.mkdir(parents=True)
        path.write_text(dev_values)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.invalid"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "test"], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "base"], check=True)
    base = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    return temporary, path, base


def deploylab_values(tag: str, digest: str) -> str:
    return (
        "image:\n"
        "  repository: ghcr.io/swapnajxd/deploylab\n"
        f"  tag: {tag}\n"
        f"  digest: {digest}\n"
    )


class ImagePromotionPolicyTests(unittest.TestCase):
    def test_pr_validation_reads_head_commit_and_accepts_historical_rollback(self):
        old_values = f"image:\n  tag: sha-{TARGET_SHA}\n  digest: {TARGET_DIGEST}\n"
        temporary, path, target_revision = repository_with_base(old_values)
        self.addCleanup(temporary.cleanup)
        repo = path.parents[2]
        base_revision = commit_file(
            repo,
            path,
            f"image:\n  tag: sha-{SHA}\n  digest: {DIGEST}\n",
            "current deployment",
        )
        head_revision = commit_file(repo, path, old_values, "rollback dev")

        validate_pr(
            repo,
            base_revision,
            head_revision,
            f"Rollback-Reason: Restore dev\nRollback-Target-Revision: {target_revision}",
        )

    def test_pr_metadata_is_untrusted_and_duplicate_markers_fail_closed(self):
        reason = "Rollback-Reason: $(touch /tmp/untrusted-metadata-executed)"
        parsed_reason, revision = rollback_metadata(
            f"{reason}\nRollback-Target-Revision: {'a' * 40}"
        )
        self.assertEqual(parsed_reason, "$(touch /tmp/untrusted-metadata-executed)")
        self.assertEqual(revision, "a" * 40)
        with self.assertRaisesRegex(ValueError, "exactly one"):
            rollback_metadata(
                f"{reason}\n{reason}\nRollback-Target-Revision: {'a' * 40}"
            )

    def test_pr_validation_rejects_policy_file_changes(self):
        temporary, path, base_revision = repository_with_base(LEGACY)
        self.addCleanup(temporary.cleanup)
        repo = path.parents[2]
        workflow = repo / ".github/workflows/promotion-freshness.yml"
        workflow.parent.mkdir(parents=True)
        workflow.write_text("name: untrusted\n")
        subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-qm", "add workflow"], check=True)
        head_revision = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            check=True, capture_output=True, text=True,
        ).stdout.strip()

        with self.assertRaisesRegex(ValueError, "Policy-Change: yes"):
            validate_pr(repo, base_revision, head_revision, "")
        validate_pr(repo, base_revision, head_revision, "Policy-Change: yes\n")

        path.write_text(f"image:\n  tag: sha-{SHA}\n  digest: {DIGEST}\n")
        subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-qm", "mix policy and image"], check=True)
        mixed_head = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        with self.assertRaisesRegex(ValueError, "isolated"):
            validate_pr(repo, base_revision, mixed_head, "Policy-Change: yes\n")

    def test_allows_unrelated_values_change_with_unchanged_legacy_reference(self):
        temporary, path, base = repository_with_base(f"replicaCount: 1\n{LEGACY}")
        self.addCleanup(temporary.cleanup)
        path.write_text(f"replicaCount: 2\n{LEGACY}")

        self.assertFalse(validate(path, base, SHA))

    def test_accepts_current_full_sha_and_digest_promotion(self):
        temporary, path, base = repository_with_base(LEGACY)
        self.addCleanup(temporary.cleanup)
        path.write_text(f'image:\n  tag: sha-{SHA}\n  digest: "{DIGEST}"\n')

        with patch("scripts.check_image_promotion.resolve_registry_digest", return_value=DIGEST):
            self.assertTrue(validate(path, base, SHA))

    def test_rejects_digest_that_differs_from_registry_resolved_commit_tag(self):
        temporary, path, base = repository_with_base(LEGACY)
        self.addCleanup(temporary.cleanup)
        incorrect = "sha256:" + "9" * 64
        path.write_text(f"image:\n  tag: sha-{SHA}\n  digest: {incorrect}\n")

        with patch("scripts.check_image_promotion.resolve_registry_digest", return_value=DIGEST):
            with self.assertRaisesRegex(ValueError, "does not match the registry-resolved digest"):
                validate(path, base, SHA)

    def test_resolves_matching_digest_from_valid_ghcr_manifest(self):
        manifest = b'{"schemaVersion":2,"mediaType":"application/vnd.oci.image.manifest.v1+json"}'
        digest = "sha256:" + hashlib.sha256(manifest).hexdigest()

        class Response:
            headers = {
                "Content-Type": "application/vnd.oci.image.manifest.v1+json",
                "Docker-Content-Digest": digest,
            }

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, _limit):
                return manifest

        def opener(request, timeout):
            self.assertEqual(request.full_url, f"https://ghcr.io/v2/swapnajxd/gitops-platform-app/manifests/sha-{SHA}")
            self.assertEqual(timeout, 20)
            return Response()

        self.assertEqual(
            resolve_registry_digest("ghcr.io/swapnajxd/gitops-platform-app", f"sha-{SHA}", opener=opener),
            digest,
        )

    def test_authenticates_anonymously_after_401_and_retries_once(self):
        manifest = b'{"schemaVersion":2,"mediaType":"application/vnd.oci.image.manifest.v1+json"}'
        digest = "sha256:" + hashlib.sha256(manifest).hexdigest()
        calls = []

        class Response:
            def __init__(self, body, headers=None):
                self.body = body
                self.headers = headers or {}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, _limit):
                return self.body

        def opener(request, timeout):
            calls.append(request)
            self.assertIn(
                request.full_url,
                (
                    "https://ghcr.io/token?service=ghcr.io&scope=repository%3Aswapnajxd%2Fgitops-platform-app%3Apull",
                    f"https://ghcr.io/v2/swapnajxd/gitops-platform-app/manifests/sha-{SHA}",
                ),
            )
            if request.full_url.startswith("https://ghcr.io/token?"):
                self.assertEqual(timeout, 10)
                self.assertIsNone(request.get_header("Authorization"))
                return Response(json.dumps({"token": "anonymous-token"}).encode())
            self.assertEqual(timeout, 20)
            if request.get_header("Authorization") is None:
                raise HTTPError(request.full_url, 401, "unauthorized", {}, None)
            self.assertEqual(request.get_header("Authorization"), "Bearer anonymous-token")
            return Response(
                manifest,
                {
                    "Content-Type": "application/vnd.oci.image.manifest.v1+json",
                    "Docker-Content-Digest": digest,
                },
            )

        self.assertEqual(
            resolve_registry_digest("ghcr.io/swapnajxd/gitops-platform-app", f"sha-{SHA}", opener=opener),
            digest,
        )
        self.assertEqual(len(calls), 3)
        self.assertNotIn("anonymous-token", calls[1].full_url)

    def test_deploylab_uses_only_its_mapped_ghcr_token_scope_and_manifest_path(self):
        manifest = b'{"schemaVersion":2,"mediaType":"application/vnd.oci.image.manifest.v1+json"}'
        digest = "sha256:" + hashlib.sha256(manifest).hexdigest()
        calls = []

        class Response:
            def __init__(self, body, headers=None):
                self.body = body
                self.headers = headers or {}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, _limit):
                return self.body

        def opener(request, timeout):
            calls.append(request)
            if request.full_url.startswith("https://ghcr.io/token?"):
                self.assertEqual(
                    request.full_url,
                    "https://ghcr.io/token?service=ghcr.io&scope=repository%3Aswapnajxd%2Fdeploylab%3Apull",
                )
                self.assertEqual(timeout, 10)
                self.assertIsNone(request.get_header("Authorization"))
                return Response(b'{"token":"deploylab-anonymous-token"}')
            self.assertEqual(
                request.full_url,
                f"https://ghcr.io/v2/swapnajxd/deploylab/manifests/sha-{DEPLOYLAB_SHA}",
            )
            self.assertEqual(timeout, 20)
            if request.get_header("Authorization") is None:
                raise HTTPError(request.full_url, 401, "unauthorized", {}, None)
            self.assertEqual(request.get_header("Authorization"), "Bearer deploylab-anonymous-token")
            return Response(
                manifest,
                {
                    "Content-Type": "application/vnd.oci.image.manifest.v1+json",
                    "Docker-Content-Digest": digest,
                },
            )

        self.assertEqual(
            resolve_registry_digest("ghcr.io/swapnajxd/deploylab", f"sha-{DEPLOYLAB_SHA}", opener=opener),
            digest,
        )
        self.assertEqual(len(calls), 3)

    def test_token_request_failure_fails_without_authenticated_retry(self):
        calls = []

        def opener(request, timeout):
            calls.append(request)
            if request.full_url.startswith("https://ghcr.io/token?"):
                raise HTTPError(request.full_url, 500, "token service failure", {}, None)
            raise HTTPError(request.full_url, 401, "unauthorized", {}, None)

        with self.assertRaisesRegex(ValueError, "anonymous GHCR token request failed"):
            resolve_registry_digest("ghcr.io/swapnajxd/gitops-platform-app", f"sha-{SHA}", opener=opener)
        self.assertEqual(len(calls), 2)

    def test_malformed_token_response_fails_closed(self):
        calls = []

        class Response:
            headers = {}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, _limit):
                return b'{"token": []}'

        def opener(request, **_kwargs):
            calls.append(request)
            if request.full_url.startswith("https://ghcr.io/token?"):
                return Response()
            raise HTTPError(request.full_url, 401, "unauthorized", {}, None)

        with self.assertRaisesRegex(ValueError, "malformed token response"):
            resolve_registry_digest("ghcr.io/swapnajxd/gitops-platform-app", f"sha-{SHA}", opener=opener)
        self.assertEqual(len(calls), 2)

    def test_repeated_401_fails_after_exactly_one_authenticated_retry(self):
        calls = []

        class Response:
            headers = {}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, _limit):
                return b'{"token":"anonymous-token"}'

        def opener(request, **_kwargs):
            calls.append(request)
            if request.full_url.startswith("https://ghcr.io/token?"):
                return Response()
            raise HTTPError(request.full_url, 401, "unauthorized", {}, None)

        with self.assertRaisesRegex(ValueError, "remained unauthorized after one token retry"):
            resolve_registry_digest("ghcr.io/swapnajxd/gitops-platform-app", f"sha-{SHA}", opener=opener)
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[-1].get_header("Authorization"), "Bearer anonymous-token")

    def test_rejects_unapproved_environment_repository(self):
        temporary, path, base = repository_with_base(LEGACY)
        self.addCleanup(temporary.cleanup)
        path.write_text(
            f"image:\n  repository: ghcr.io/attacker/other-image\n  tag: sha-{SHA}\n  digest: {DIGEST}\n"
        )

        with self.assertRaisesRegex(ValueError, "approved GHCR repository"):
            validate(path, base, SHA)

    def test_pr_validation_rejects_chart_repository_change(self):
        temporary, path, base = repository_with_base(LEGACY)
        self.addCleanup(temporary.cleanup)
        repo = path.parents[2]
        chart_values = repo / "charts/gitops-platform-app/values.yaml"
        chart_values.write_text("image:\n  repository: ghcr.io/attacker/other-image\n")
        subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-qm", "change image repository"], check=True)
        head = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
        ).stdout.strip()

        with self.assertRaisesRegex(ValueError, "proposed chart image repository"):
            validate_pr(repo, base, head, "")

    def test_missing_image_fails_closed(self):
        def opener(_request, **_kwargs):
            raise HTTPError("https://ghcr.io/manifest", 404, "missing", {}, None)

        with self.assertRaisesRegex(ValueError, "image tag is missing"):
            resolve_registry_digest("ghcr.io/swapnajxd/gitops-platform-app", f"sha-{SHA}", opener=opener)

    def test_malformed_manifest_fails_closed(self):
        body = b"not-json"
        digest = "sha256:" + hashlib.sha256(body).hexdigest()

        class Response:
            headers = {
                "Content-Type": "application/vnd.oci.image.manifest.v1+json",
                "Docker-Content-Digest": digest,
            }

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, _limit):
                return body

        with self.assertRaisesRegex(ValueError, "malformed manifest"):
            resolve_registry_digest(
                "ghcr.io/swapnajxd/gitops-platform-app",
                f"sha-{SHA}",
                opener=lambda *_args, **_kwargs: Response(),
            )

    def test_registry_failure_fails_closed(self):
        def opener(_request, **_kwargs):
            raise URLError("offline")

        with self.assertRaisesRegex(ValueError, "registry lookup failed"):
            resolve_registry_digest("ghcr.io/swapnajxd/gitops-platform-app", f"sha-{SHA}", opener=opener)

    def test_rejects_changed_reference_without_digest(self):
        temporary, path, base = repository_with_base(LEGACY)
        self.addCleanup(temporary.cleanup)
        path.write_text(f"image:\n  tag: sha-{SHA}\n")

        with self.assertRaisesRegex(ValueError, "valid immutable"):
            validate(path, base, SHA)

    def test_rejects_malformed_new_tag_or_digest(self):
        temporary, path, base = repository_with_base(LEGACY)
        self.addCleanup(temporary.cleanup)
        path.write_text(f"image:\n  tag: sha-a787e8f\n  digest: {DIGEST}\n")
        with self.assertRaisesRegex(ValueError, "full commit SHA"):
            validate(path, base, SHA)

        path.write_text(f"image:\n  tag: sha-{SHA}\n  digest: invalid\n")
        with self.assertRaisesRegex(ValueError, "valid immutable"):
            validate(path, base, SHA)

    def test_rejects_stale_promotion(self):
        temporary, path, base = repository_with_base(LEGACY)
        self.addCleanup(temporary.cleanup)
        path.write_text(f"image:\n  tag: sha-{SHA}\n  digest: {DIGEST}\n")

        with self.assertRaisesRegex(ValueError, "stale"):
            validate(path, base, "c" * 40)

    def test_accepts_initial_deploylab_dev_registration_with_current_registry_digest(self):
        temporary, path, base = deploylab_repository_with_base()
        self.addCleanup(temporary.cleanup)
        path.parent.mkdir(parents=True)
        path.write_text(deploylab_values(f"sha-{DEPLOYLAB_SHA}", DEPLOYLAB_DIGEST))
        head = commit_file(path.parents[3], path, path.read_text(), "register DeployLab dev image")

        with patch("scripts.check_image_promotion.resolve_registry_digest", return_value=DEPLOYLAB_DIGEST) as resolve:
            self.assertTrue(
                validate(
                    path,
                    base,
                    DEPLOYLAB_SHA,
                    changed_paths=["envs/deploylab/dev/values.yaml"],
                    head_revision=head,
                )
            )
        resolve.assert_called_once_with("ghcr.io/swapnajxd/deploylab", f"sha-{DEPLOYLAB_SHA}")

    def test_initial_deploylab_production_registration_requires_dev_to_match(self):
        dev = deploylab_values(f"sha-{DEPLOYLAB_SHA}", DEPLOYLAB_DIGEST)
        temporary, path, base = deploylab_repository_with_base(dev)
        self.addCleanup(temporary.cleanup)
        prod_path = path.parents[1] / "prod/values.yaml"
        prod_path.parent.mkdir(parents=True)
        prod_path.write_text(dev)
        head = commit_file(path.parents[3], prod_path, dev, "register DeployLab prod image")

        with patch("scripts.check_image_promotion.resolve_registry_digest", return_value=DEPLOYLAB_DIGEST):
            self.assertTrue(
                validate(
                    prod_path,
                    base,
                    DEPLOYLAB_SHA,
                    changed_paths=["envs/deploylab/prod/values.yaml"],
                    head_revision=head,
                )
            )

        prod_path.write_text(deploylab_values(f"sha-{DEPLOYLAB_SHA}", "sha256:" + "9" * 64))
        mismatch_head = commit_file(
            path.parents[3], prod_path, prod_path.read_text(), "try different DeployLab prod image"
        )
        with self.assertRaisesRegex(ValueError, "match the image already promoted to dev"):
            validate(
                prod_path,
                base,
                DEPLOYLAB_SHA,
                changed_paths=["envs/deploylab/prod/values.yaml"],
                head_revision=mismatch_head,
            )

    def test_accepts_normal_deploylab_promotion_at_current_source_sha(self):
        old = deploylab_values(f"sha-{'c' * 40}", "sha256:" + "3" * 64)
        temporary, path, base = deploylab_repository_with_base(old)
        self.addCleanup(temporary.cleanup)
        new = deploylab_values(f"sha-{DEPLOYLAB_SHA}", DEPLOYLAB_DIGEST)
        head = commit_file(path.parents[3], path, new, "promote DeployLab dev image")

        with patch("scripts.check_image_promotion.resolve_registry_digest", return_value=DEPLOYLAB_DIGEST) as resolve:
            self.assertTrue(
                validate(
                    path,
                    base,
                    DEPLOYLAB_SHA,
                    head_revision=head,
                )
            )
        resolve.assert_called_once_with("ghcr.io/swapnajxd/deploylab", f"sha-{DEPLOYLAB_SHA}")

    def test_accepts_deploylab_rollback_to_exact_historical_reference(self):
        release_a = deploylab_values(f"sha-{TARGET_SHA}", TARGET_DIGEST)
        temporary, path, target_revision = deploylab_repository_with_base(release_a)
        self.addCleanup(temporary.cleanup)
        repo = path.parents[3]
        base_revision = commit_file(
            repo,
            path,
            deploylab_values(f"sha-{DEPLOYLAB_SHA}", DEPLOYLAB_DIGEST),
            "promote DeployLab release B",
        )
        path.write_text(release_a)

        self.assertTrue(
            validate(
                path,
                base_revision,
                DEPLOYLAB_SHA,
                rollback_reason="Restore the previously accepted DeployLab dev image",
                rollback_target_revision=target_revision,
                changed_paths=["envs/deploylab/dev/values.yaml"],
            )
        )

    def test_rejects_cross_application_deploylab_image_reference(self):
        old = deploylab_values(f"sha-{'c' * 40}", "sha256:" + "3" * 64)
        temporary, path, base = deploylab_repository_with_base(old)
        self.addCleanup(temporary.cleanup)
        path.write_text(
            "image:\n"
            "  repository: ghcr.io/swapnajxd/gitops-platform-app\n"
            f"  tag: sha-{DEPLOYLAB_SHA}\n"
            f"  digest: {DEPLOYLAB_DIGEST}\n"
        )

        with self.assertRaisesRegex(ValueError, "approved application repository"):
            validate(path, base, DEPLOYLAB_SHA)

        with self.assertRaisesRegex(ValueError, "approved application mapping"):
            resolve_registry_digest("ghcr.io/swapnajxd/gitops-platform-app/../../attacker", f"sha-{DEPLOYLAB_SHA}")

    def test_pr_validator_uses_mapped_deploylab_source_revision_and_keeps_initial_change_isolated(self):
        temporary, path, base = deploylab_repository_with_base()
        self.addCleanup(temporary.cleanup)
        path.parent.mkdir(parents=True)
        path.write_text(deploylab_values(f"sha-{DEPLOYLAB_SHA}", DEPLOYLAB_DIGEST))
        head = commit_file(path.parents[3], path, path.read_text(), "register DeployLab dev image")

        with patch("scripts.check_image_promotion.resolve_registry_digest", return_value=DEPLOYLAB_DIGEST), patch(
            "scripts.validate_promotion_pr.latest_source_main_revision", return_value=DEPLOYLAB_SHA
        ) as source_revision:
            validate_pr(
                path.parents[3],
                base,
                head,
                "",
            )
        source_revision.assert_called_once_with("deploylab")

        with patch("scripts.check_image_promotion.resolve_registry_digest", return_value=DEPLOYLAB_DIGEST), patch(
            "scripts.validate_promotion_pr.latest_source_main_revision", return_value="c" * 40
        ):
            with self.assertRaisesRegex(ValueError, "stale"):
                validate_pr(path.parents[3], base, head, "")

    def test_source_main_lookup_uses_only_the_trusted_repository_mapping(self):
        with patch(
            "scripts.validate_promotion_pr.subprocess.run",
            return_value=type("Result", (), {"stdout": f"{DEPLOYLAB_SHA}\trefs/heads/main\n"})(),
        ) as run:
            self.assertEqual(latest_source_main_revision("deploylab"), DEPLOYLAB_SHA)
        self.assertEqual(
            run.call_args.args[0],
            [
                "git",
                "ls-remote",
                "--exit-code",
                "https://github.com/SwapnajXD/DeployLab.git",
                "refs/heads/main",
            ],
        )

        with self.assertRaisesRegex(ValueError, "trusted promotion mapping"):
            latest_source_main_revision("attacker-controlled-repository")

    def test_rejects_cross_application_reference_in_deploylab_rollback_history(self):
        cross_application_target = deploylab_values(f"sha-{TARGET_SHA}", TARGET_DIGEST).replace(
            "ghcr.io/swapnajxd/deploylab", "ghcr.io/swapnajxd/gitops-platform-app"
        )
        temporary, path, target_revision = deploylab_repository_with_base(cross_application_target)
        self.addCleanup(temporary.cleanup)
        repo = path.parents[3]
        base_revision = commit_file(
            repo,
            path,
            deploylab_values(f"sha-{DEPLOYLAB_SHA}", DEPLOYLAB_DIGEST),
            "promote DeployLab image",
        )
        path.write_text(deploylab_values(f"sha-{TARGET_SHA}", TARGET_DIGEST))

        with self.assertRaisesRegex(ValueError, "historical image repository.*approved application repository"):
            validate(
                path,
                base_revision,
                DEPLOYLAB_SHA,
                rollback_reason="Attempt cross-application rollback",
                rollback_target_revision=target_revision,
                changed_paths=["envs/deploylab/dev/values.yaml"],
            )

    def test_accepts_rollback_to_exact_immutable_first_parent_reference(self):
        target_values = f"replicaCount: 1\nimage:\n  tag: sha-{TARGET_SHA}\n  digest: {TARGET_DIGEST}\n"
        temporary, path, target_revision = repository_with_base(target_values)
        self.addCleanup(temporary.cleanup)
        repo = path.parents[2]
        base_revision = commit_file(
            repo,
            path,
            f"replicaCount: 1\nimage:\n  tag: sha-{SHA}\n  digest: {DIGEST}\n",
            "promote current image",
        )
        path.write_text(target_values)

        self.assertTrue(
            validate(
                path,
                base_revision,
                "c" * 40,
                rollback_reason="Restore the previously accepted dev image",
                rollback_target_revision=target_revision,
                changed_paths=["envs/dev/values.yaml"],
            )
        )

    def test_requires_rollback_reason_revision_and_changed_file_scope(self):
        target_values = f"image:\n  tag: sha-{TARGET_SHA}\n  digest: {TARGET_DIGEST}\n"
        temporary, path, target_revision = repository_with_base(target_values)
        self.addCleanup(temporary.cleanup)
        repo = path.parents[2]
        base_revision = commit_file(
            repo,
            path,
            f"image:\n  tag: sha-{SHA}\n  digest: {DIGEST}\n",
            "promote current image",
        )
        path.write_text(target_values)
        options = {
            "rollback_reason": "Return dev to its last accepted image",
            "rollback_target_revision": target_revision,
            "changed_paths": ["envs/dev/values.yaml"],
        }

        with self.assertRaisesRegex(ValueError, "reason is required"):
            validate(path, base_revision, SHA, **{**options, "rollback_reason": ""})
        with self.assertRaisesRegex(ValueError, "full config commit SHA"):
            validate(path, base_revision, SHA, **{**options, "rollback_target_revision": "short"})
        with self.assertRaisesRegex(ValueError, "only the selected"):
            validate(
                path,
                base_revision,
                SHA,
                **{**options, "changed_paths": ["envs/dev/values.yaml", ".github/workflows/promotion-freshness.yml"]},
            )

    def test_rejects_rollback_target_outside_base_first_parent_history(self):
        target_values = f"image:\n  tag: sha-{TARGET_SHA}\n  digest: {TARGET_DIGEST}\n"
        temporary, path, _ = repository_with_base(target_values)
        self.addCleanup(temporary.cleanup)
        repo = path.parents[2]
        main_branch = subprocess.run(
            ["git", "-C", str(repo), "branch", "--show-current"],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        subprocess.run(["git", "-C", str(repo), "switch", "-c", "side"], check=True, capture_output=True)
        side_revision = commit_file(
            repo,
            path,
            f"image:\n  tag: sha-{SIDE_SHA}\n  digest: {SIDE_DIGEST}\n",
            "unmerged side image",
        )
        subprocess.run(["git", "-C", str(repo), "switch", main_branch], check=True, capture_output=True)
        base_revision = commit_file(
            repo,
            path,
            f"image:\n  tag: sha-{SHA}\n  digest: {DIGEST}\n",
            "promote current image",
        )
        path.write_text(target_values)

        with self.assertRaisesRegex(ValueError, "first-parent history"):
            validate(
                path,
                base_revision,
                SHA,
                rollback_reason="Return dev to an earlier image",
                rollback_target_revision=side_revision,
                changed_paths=["envs/dev/values.yaml"],
            )

        with self.assertRaisesRegex(ValueError, "first-parent history"):
            validate(
                path,
                base_revision,
                SHA,
                rollback_reason="Reference an unknown config revision",
                rollback_target_revision="c" * 40,
                changed_paths=["envs/dev/values.yaml"],
            )

    def test_rejects_legacy_historical_target_and_arbitrary_digest(self):
        temporary, path, legacy_revision = repository_with_base(LEGACY)
        self.addCleanup(temporary.cleanup)
        repo = path.parents[2]
        base_revision = commit_file(
            repo,
            path,
            f"image:\n  tag: sha-{SHA}\n  digest: {DIGEST}\n",
            "promote current image",
        )
        path.write_text(LEGACY)

        with self.assertRaisesRegex(ValueError, "historical immutable"):
            validate(
                path,
                base_revision,
                SHA,
                rollback_reason="Return dev to an old value",
                rollback_target_revision=legacy_revision,
                changed_paths=["envs/dev/values.yaml"],
            )

        immutable_target = f"image:\n  tag: sha-{TARGET_SHA}\n  digest: {TARGET_DIGEST}\n"
        immutable_temporary, immutable_path, immutable_revision = repository_with_base(immutable_target)
        self.addCleanup(immutable_temporary.cleanup)
        immutable_repo = immutable_path.parents[2]
        immutable_base = commit_file(
            immutable_repo,
            immutable_path,
            f"image:\n  tag: sha-{SHA}\n  digest: {DIGEST}\n",
            "promote current image",
        )
        arbitrary_digest_values = f"image:\n  tag: sha-{TARGET_SHA}\n  digest: sha256:{'9' * 64}\n"
        immutable_path.write_text(arbitrary_digest_values)
        with self.assertRaisesRegex(ValueError, "exactly match"):
            validate(
                immutable_path,
                immutable_base,
                SHA,
                rollback_reason="Try an unapproved digest",
                rollback_target_revision=immutable_revision,
                changed_paths=["envs/dev/values.yaml"],
            )

    def test_rejects_reference_approved_only_for_another_environment(self):
        dev_target = f"image:\n  tag: sha-{TARGET_SHA}\n  digest: {TARGET_DIGEST}\n"
        prod_target = f"image:\n  tag: sha-{SIDE_SHA}\n  digest: {SIDE_DIGEST}\n"
        temporary, dev_path, target_revision = repository_with_base(dev_target, prod_target)
        self.addCleanup(temporary.cleanup)
        repo = dev_path.parents[2]
        prod_path = repo / "envs/prod/values.yaml"
        base_revision = commit_file(
            repo,
            dev_path,
            f"image:\n  tag: sha-{SHA}\n  digest: {DIGEST}\n",
            "promote current dev image",
        )
        prod_path.write_text(f"image:\n  tag: sha-{SHA}\n  digest: {DIGEST}\n")
        subprocess.run(["git", "-C", str(repo), "add", "envs/prod/values.yaml"], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-qm", "promote current prod image"], check=True)
        base_revision = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        prod_path.write_text(dev_target)

        with self.assertRaisesRegex(ValueError, "exactly match"):
            validate(
                prod_path,
                base_revision,
                SHA,
                rollback_reason="Try dev image in prod",
                rollback_target_revision=target_revision,
                changed_paths=["envs/prod/values.yaml"],
            )

    def test_rejects_changes_to_non_image_values(self):
        target_values = f"replicaCount: 1\nimage:\n  tag: sha-{TARGET_SHA}\n  digest: {TARGET_DIGEST}\n"
        temporary, path, target_revision = repository_with_base(target_values)
        self.addCleanup(temporary.cleanup)
        repo = path.parents[2]
        base_revision = commit_file(
            repo,
            path,
            f"replicaCount: 1\nimage:\n  tag: sha-{SHA}\n  digest: {DIGEST}\n",
            "promote current image",
        )
        path.write_text(target_values.replace("replicaCount: 1", "replicaCount: 2"))

        with self.assertRaisesRegex(ValueError, "only image.tag"):
            validate(
                path,
                base_revision,
                SHA,
                rollback_reason="Rollback plus a replica change",
                rollback_target_revision=target_revision,
                changed_paths=["envs/dev/values.yaml"],
            )


if __name__ == "__main__":
    unittest.main()
