import json
import re
import unittest
from pathlib import Path


class AlloyServiceDiscoveryTests(unittest.TestCase):
    def test_keeps_only_verified_service_port_combinations(self):
        config = Path("observability/alloy/hermes-workloads.alloy").read_text()
        component = re.search(
            r'discovery\.relabel "gitops_metrics"\s*\{(.*?)\n\}', config, re.S
        )
        self.assertIsNotNone(component)
        rules = re.findall(r"\brule\s*\{([^{}]*)\}", component.group(1), re.S)
        labels = re.search(r"source_labels\s*=\s*(\[[^\]]+\])", rules[0])
        regex = re.search(r'regex\s*=\s*"([^"]+)"', rules[0])
        self.assertIsNotNone(labels)
        self.assertIsNotNone(regex)
        self.assertEqual(
            json.loads(labels.group(1)),
            [
                "__meta_kubernetes_namespace",
                "__meta_kubernetes_service_name",
                "__meta_kubernetes_service_port_name",
            ],
        )
        matcher = re.compile(regex.group(1))
        accepted = {
            "gitops-dev;gitops-platform-dev-gitops-platform-app;http",
            "gitops-prod;gitops-platform-prod-gitops-platform-app;http",
            "argocd;argocd-metrics;metrics",
        }
        rejected = {
            "gitops-dev;gitops-platform-app;http",
            "gitops-prod;gitops-platform-prod-gitops-platform-app;metrics",
            "argocd;argocd-metrics;http",
            "argocd;argocd-server-metrics;metrics",
            "gitops-dev;gitops-platform-prod-gitops-platform-app;http",
        }
        for target in accepted:
            with self.subTest(target=target):
                self.assertIsNotNone(matcher.fullmatch(target))
        for target in rejected:
            with self.subTest(target=target):
                self.assertIsNone(matcher.fullmatch(target))

        normalization = next(
            rule for rule in rules if 'replacement   = "gitops-platform-app"' in rule
        )
        namespace_labels = re.search(
            r"source_labels\s*=\s*(\[[^\]]+\])", normalization
        )
        namespace_regex = re.search(r'regex\s*=\s*"([^"]+)"', normalization)
        self.assertEqual(json.loads(namespace_labels.group(1)), ["__meta_kubernetes_namespace"])
        self.assertEqual(re.compile(namespace_regex.group(1)).fullmatch("gitops-dev").group(1), "dev")
        self.assertEqual(re.compile(namespace_regex.group(1)).fullmatch("gitops-prod").group(1), "prod")


if __name__ == "__main__":
    unittest.main()
