import json
import re
import unittest
from pathlib import Path


class AlloyPodLogDiscoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = Path("observability/alloy/hermes-workloads.alloy").read_text()

    def component(self, kind, name):
        match = re.search(
            rf'^{re.escape(kind)} "{name}"\s*\{{(.*?)^\}}',
            self.config,
            re.M | re.S,
        )
        self.assertIsNotNone(match)
        return match.group(1)

    def test_log_source_consumes_relabeled_pod_targets_and_keeps_athena_receiver(self):
        discovery = self.component("discovery.kubernetes", "gitops_pods")
        self.assertRegex(discovery, r'role\s*=\s*"pod"')
        self.assertRegex(discovery, r'names\s*=\s*\["gitops-dev", "gitops-prod"\]')

        relabel = self.component("discovery.relabel", "gitops_pod_logs")
        self.assertRegex(relabel, r"(?m)^\s*targets\s*=\s*discovery\.kubernetes\.gitops_pods\.targets$")

        source = self.component("loki.source.kubernetes", "gitops_pods")
        self.assertRegex(source, r"(?m)^\s*targets\s*=\s*discovery\.relabel\.gitops_pod_logs\.output$")
        self.assertRegex(source, r"(?m)^\s*forward_to\s*=\s*\[loki\.write\.athena\.receiver\]$")

    def test_relabel_rules_only_copy_namespace_pod_and_container(self):
        relabel = self.component("discovery.relabel", "gitops_pod_logs")
        blocks = re.findall(r"^  rule\s*\{(.*?)^  \}", relabel, re.M | re.S)
        rules = [
            {key: json.loads(value) for key, value in re.findall(r"(\w+)\s*=\s*(.+)", block)}
            for block in blocks
        ]
        # Copy-only rules keep job, instance, pod UID and other discovery labels.
        self.assertEqual(
            rules,
            [
                {"source_labels": ["__meta_kubernetes_namespace"], "target_label": "namespace"},
                {"source_labels": ["__meta_kubernetes_pod_name"], "target_label": "pod"},
                {"source_labels": ["__meta_kubernetes_pod_container_name"], "target_label": "container"},
            ],
        )


if __name__ == "__main__":
    unittest.main()
