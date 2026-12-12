import json
import re
import unittest
from pathlib import Path


class AlloyDeployLabMetricsTests(unittest.TestCase):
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

    def rules(self):
        component = self.component("discovery.relabel", "deploylab_pod_metrics")
        self.assertRegex(component, r"targets\s*=\s*discovery\.kubernetes\.gitops_pods\.targets")
        blocks = re.findall(r"^  rule \{\n(.*?)^  \}", component, re.M | re.S)
        return [
            {
                key: json.loads(value)
                for key, value in re.findall(r"^\s*(\w+)\s*=\s*(.+)$", block, re.M)
            }
            for block in blocks
        ]

    def relabel(self, target):
        labels = target.copy()
        for rule in self.rules():
            action = rule.get("action", "replace")
            source = rule.get("separator", ";").join(
                labels.get(label, "") for label in rule.get("source_labels", [])
            )
            match = re.fullmatch(rule.get("regex", "(.*)"), source)
            if (action == "keep" and not match) or (action == "drop" and match):
                return None
            if action == "replace" and match:
                replacement = re.sub(
                    r"\$\{(\d+)\}|\$(\d+)",
                    lambda group: match.group(int(group[1] or group[2])),
                    rule.get("replacement", "$1"),
                )
                labels[rule["target_label"]] = replacement
        return labels

    def test_scrape_uses_only_deploylab_pod_ports_and_pod_ip(self):
        discovery = self.component("discovery.kubernetes", "gitops_pods")
        self.assertRegex(discovery, r'role\s*=\s*"pod"')

        labels = self.relabel({
            "__address__": "10.42.0.7:3000",
            "__meta_kubernetes_namespace": "gitops-dev",
            "__meta_kubernetes_pod_label_app_kubernetes_io_instance": "deploylab-dev",
            "__meta_kubernetes_pod_container_port_name": "http",
            "__meta_kubernetes_pod_container_port_number": "3000",
            "__meta_kubernetes_pod_ip": "10.42.0.7",
            "__meta_kubernetes_pod_name": "deploylab-dev-abc123",
        })
        self.assertEqual(labels["__address__"], "10.42.0.7:3000")
        self.assertEqual(labels["namespace"], "gitops-dev")
        self.assertEqual(labels["pod"], "deploylab-dev-abc123")
        self.assertEqual(labels["environment"], "dev")
        self.assertEqual(labels["service"], "deploylab")
        self.assertEqual(labels["cluster"], "hermes")

        wrong_port = self.relabel({
            "__address__": "10.42.0.7:8080",
            "__meta_kubernetes_namespace": "gitops-dev",
            "__meta_kubernetes_pod_label_app_kubernetes_io_instance": "deploylab-dev",
            "__meta_kubernetes_pod_container_port_name": "http",
            "__meta_kubernetes_pod_container_port_number": "8080",
            "__meta_kubernetes_pod_ip": "10.42.0.7",
            "__meta_kubernetes_pod_name": "deploylab-dev-abc123",
        })
        self.assertIsNone(wrong_port)

    def test_scrape_uses_the_existing_remote_write_receiver(self):
        scrape = self.component("prometheus.scrape", "deploylab_pods")
        self.assertRegex(scrape, r"targets\s*=\s*discovery\.relabel\.deploylab_pod_metrics\.output")
        self.assertRegex(scrape, r'job_name\s*=\s*"deploylab_pods"')
        self.assertRegex(scrape, r'metrics_path\s*=\s*"/metrics"')
        self.assertRegex(scrape, r"forward_to\s*=\s*\[prometheus\.remote_write\.athena\.receiver\]")

    def test_supports_future_prod_pods_over_ipv6_and_drops_invalid_pod_ips(self):
        labels = self.relabel({
            "__address__": "[2001:db8::25]:3000",
            "__meta_kubernetes_namespace": "gitops-prod",
            "__meta_kubernetes_pod_label_app_kubernetes_io_instance": "deploylab-prod",
            "__meta_kubernetes_pod_container_port_name": "http",
            "__meta_kubernetes_pod_container_port_number": "3000",
            "__meta_kubernetes_pod_ip": "2001:db8::25",
            "__meta_kubernetes_pod_name": "deploylab-prod-abc123",
        })
        self.assertEqual(labels["__address__"], "[2001:db8::25]:3000")
        self.assertEqual(labels["environment"], "prod")
        self.assertEqual(labels["service"], "deploylab")

        invalid = self.relabel({
            "__address__": "not-an-ip:3000",
            "__meta_kubernetes_namespace": "gitops-dev",
            "__meta_kubernetes_pod_label_app_kubernetes_io_instance": "deploylab-dev",
            "__meta_kubernetes_pod_container_port_name": "http",
            "__meta_kubernetes_pod_container_port_number": "3000",
            "__meta_kubernetes_pod_ip": "not-an-ip",
            "__meta_kubernetes_pod_name": "deploylab-dev-abc123",
        })
        self.assertIsNone(invalid)


if __name__ == "__main__":
    unittest.main()
