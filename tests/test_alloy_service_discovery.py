import json
import re
import unittest
from pathlib import Path


class AlloyServiceDiscoveryTests(unittest.TestCase):
    def setUp(self):
        config = Path("observability/alloy/hermes-workloads.alloy").read_text()
        component = re.search(
            r'discovery\.relabel "gitops_metrics"\s*\{(.*?)\n\}', config, re.S
        )
        self.assertIsNotNone(component)
        blocks = re.findall(r"^  rule \{\n(.*?)^  \}", component.group(1), re.M | re.S)
        self.rules = [
            {
                key: json.loads(value)
                for key, value in re.findall(r"^\s*(\w+)\s*=\s*(.+)$", block, re.M)
            }
            for block in blocks
        ]

    def relabel(self, target):
        labels = target.copy()
        for rule in self.rules:
            action = rule.get("action", "replace")
            regex = re.compile(rule.get("regex", "(.*)"))
            if action == "labeldrop":
                labels = {key: value for key, value in labels.items() if not regex.fullmatch(key)}
                continue

            source = rule.get("separator", ";").join(
                labels.get(label, "") for label in rule.get("source_labels", [])
            )
            match = regex.fullmatch(source)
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

    def test_keeps_only_verified_service_port_combinations(self):
        service_filter = self.rules[0]
        self.assertEqual(service_filter["action"], "keep")
        self.assertEqual(service_filter["separator"], ";")
        self.assertEqual(
            service_filter["source_labels"],
            [
                "__meta_kubernetes_namespace",
                "__meta_kubernetes_service_name",
                "__meta_kubernetes_service_port_name",
            ],
        )
        matcher = re.compile(service_filter["regex"])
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

    def test_rewrites_selected_services_and_preserves_metric_labels(self):
        services = [
            ("gitops-dev", "gitops-platform-dev-gitops-platform-app", "http",
             "192.0.2.17", "8080", "192.0.2.17:8080", "gitops-platform-app"),
            ("gitops-prod", "gitops-platform-prod-gitops-platform-app", "http",
             "2001:db8::25", "65535", "[2001:db8::25]:65535", "gitops-platform-app"),
            ("argocd", "argocd-metrics", "metrics",
             "192.0.2.19", "8082", "192.0.2.19:8082", "argocd-metrics"),
            ("argocd", "argocd-metrics", "metrics",
             "2001:db8:0:1:2:3:4:5", "1", "[2001:db8:0:1:2:3:4:5]:1", "argocd-metrics"),
        ]
        for namespace, service, port_name, ip, port, address, metric_service in services:
            with self.subTest(namespace=namespace, ip=ip):
                discovered_address = f"{service}.{namespace}.svc:{port}"
                labels = self.relabel({
                    "__address__": discovered_address,
                    "__meta_kubernetes_namespace": namespace,
                    "__meta_kubernetes_service_name": service,
                    "__meta_kubernetes_service_port_name": port_name,
                    "__meta_kubernetes_service_cluster_ip": ip,
                    "__meta_kubernetes_service_port_number": port,
                })
                self.assertIsNotNone(labels)
                self.assertEqual(labels["__address__"], address)
                self.assertEqual(labels["instance"], discovered_address)
                self.assertEqual(labels["namespace"], namespace)
                self.assertEqual(labels["service"], metric_service)
                self.assertEqual(labels["cluster"], "hermes")

    def test_drops_targets_without_a_usable_cluster_ip_and_port(self):
        target = {
            "__address__": "argocd-metrics.argocd.svc:8082",
            "__meta_kubernetes_namespace": "argocd",
            "__meta_kubernetes_service_name": "argocd-metrics",
            "__meta_kubernetes_service_port_name": "metrics",
        }
        invalid_endpoints = [
            (None, "8082"),
            ("", "8082"),
            ("None", "8082"),
            ("metrics.example.test", "8082"),
            ("192.0.2.256", "8082"),
            ("0.0.0.0", "8082"),
            ("::", "8082"),
            ("2001:::25", "8082"),
            ("2001:db8::1:2:3:4:5:6", "8082"),
            ("192.0.2.19", None),
            ("192.0.2.19", ""),
            ("192.0.2.19", "http"),
            ("192.0.2.19", "-1"),
            ("192.0.2.19", "0"),
            ("192.0.2.19", "65536"),
        ]
        for ip, port in invalid_endpoints:
            with self.subTest(ip=ip, port=port):
                labels = target.copy()
                if ip is not None:
                    labels["__meta_kubernetes_service_cluster_ip"] = ip
                if port is not None:
                    labels["__meta_kubernetes_service_port_number"] = port
                self.assertIsNone(self.relabel(labels))


if __name__ == "__main__":
    unittest.main()
