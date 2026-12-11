import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.check_image_promotion import validate


SHA = "a" * 40
DIGEST = "sha256:" + "b" * 64


class ImagePromotionPolicyTests(unittest.TestCase):
    def test_accepts_current_full_sha_and_digest(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo = Path(temporary)
            (repo / "envs/dev").mkdir(parents=True)
            path = repo / "envs/dev/values.yaml"
            path.write_text("image:\n  tag: sha-old\n  digest: \"\"\n")
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.invalid"], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "test"], check=True)
            subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-qm", "base"], check=True)
            base = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
            path.write_text(f"image:\n  tag: sha-{SHA}\n  digest: {DIGEST}\n")

            self.assertTrue(validate(path, base, SHA))

    def test_rejects_stale_commit_and_malformed_digest(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo = Path(temporary)
            (repo / "envs/dev").mkdir(parents=True)
            path = repo / "envs/dev/values.yaml"
            path.write_text("image:\n  tag: sha-old\n  digest: \"\"\n")
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.invalid"], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "test"], check=True)
            subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-qm", "base"], check=True)
            base = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
            path.write_text(f"image:\n  tag: sha-{SHA}\n  digest: invalid\n")
            with self.assertRaisesRegex(ValueError, "valid immutable"):
                validate(path, base, SHA)
            path.write_text(f"image:\n  tag: sha-{SHA}\n  digest: {DIGEST}\n")
            with self.assertRaisesRegex(ValueError, "stale"):
                validate(path, base, "c" * 40)


if __name__ == "__main__":
    unittest.main()
