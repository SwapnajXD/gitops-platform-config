import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.check_image_promotion import validate


SHA = "a" * 40
DIGEST = "sha256:" + "b" * 64
LEGACY = "image:\n  tag: sha-a787e8f\n"


def repository_with_base(values: str) -> tuple[tempfile.TemporaryDirectory, Path, str]:
    temporary = tempfile.TemporaryDirectory()
    repo = Path(temporary.name)
    (repo / "envs/dev").mkdir(parents=True)
    path = repo / "envs/dev/values.yaml"
    path.write_text(values)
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


class ImagePromotionPolicyTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
