import json
import unittest
from unittest.mock import patch

from scripts.report_commit_status import STATUS_CONTEXT, report_status


class CommitStatusReportingTests(unittest.TestCase):
    @patch("scripts.report_commit_status.urlopen")
    def test_posts_dedicated_context_to_exact_full_sha(self, open_url):
        class Response:
            status = 201

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        open_url.return_value = Response()
        revision = "a" * 40

        report_status("owner/config", revision, "pending", "token", "https://api.example")

        request = open_url.call_args.args[0]
        self.assertEqual(request.full_url, f"https://api.example/repos/owner/config/statuses/{revision}")
        self.assertEqual(request.get_header("Authorization"), "Bearer token")
        payload = json.loads(request.data)
        self.assertEqual(payload["context"], STATUS_CONTEXT)
        self.assertEqual(payload["state"], "pending")

    @patch("scripts.report_commit_status.urlopen")
    def test_rejects_invalid_sha_and_state_without_api_call(self, open_url):
        for revision, state in (("short", "success"), ("a" * 40, "skipped")):
            with self.subTest(revision=revision, state=state):
                with self.assertRaises(ValueError):
                    report_status("owner/config", revision, state, "token", "https://api.example")
        open_url.assert_not_called()


if __name__ == "__main__":
    unittest.main()
