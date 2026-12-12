import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.check_image_promotion import validate
from scripts.validate_promotion_pr import rollback_metadata, validate_pr


SHA = "a" * 40
DIGEST = "sha256:" + "b" * 64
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
    path = repo / "envs/dev/values.yaml"
    path.write_text(values)
    (repo / "envs/prod/values.yaml").write_text(prod_values if prod_values is not None else values)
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
            "c" * 40,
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
            validate_pr(repo, base_revision, head_revision, SHA, "")
        validate_pr(repo, base_revision, head_revision, SHA, "Policy-Change: yes\n")

        path.write_text(f"image:\n  tag: sha-{SHA}\n  digest: {DIGEST}\n")
        subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-qm", "mix policy and image"], check=True)
        mixed_head = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        with self.assertRaisesRegex(ValueError, "isolated"):
            validate_pr(repo, base_revision, mixed_head, SHA, "Policy-Change: yes\n")

    def test_allows_unrelated_values_change_with_unchanged_legacy_reference(self):
        temporary, path, base = repository_with_base(f"replicaCount: 1\n{LEGACY}")
        self.addCleanup(temporary.cleanup)
        path.write_text(f"replicaCount: 2\n{LEGACY}")

        self.assertFalse(validate(path, base, SHA))

    def test_accepts_current_full_sha_and_digest_promotion(self):
        temporary, path, base = repository_with_base(LEGACY)
        self.addCleanup(temporary.cleanup)
        path.write_text(f'image:\n  tag: sha-{SHA}\n  digest: "{DIGEST}"\n')

        self.assertTrue(validate(path, base, SHA))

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
