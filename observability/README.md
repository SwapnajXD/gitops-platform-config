# Hermes GitOps observability integration

This stage reuses Athena's existing Prometheus, Grafana and Loki and Hermes' existing Alloy collector. It contains no KSM workload or KSM-dependent telemetry. The Argo child Application manages only the Alloy observer's read-only ServiceAccount, Roles and RoleBindings; its path is separate from the deferred KSM manifest. Its dedicated AppProject is applied and reviewed in the preceding workload-permissions stage.

## Included telemetry

- `alloy/hermes-workloads.alloy`: discovers app and Argo CD metric services, scrapes their `/metrics` endpoints, and reads GitOps namespace pod logs into the existing `loki.write.athena` component. It creates no collector. Prometheus remote-write requires Athena receiver support and Hermes-only network access.
- `alloy/hermes-workloads.env.example`: a documentation-only TEST-NET URL for `ATHENA_PROMETHEUS_REMOTE_WRITE_URL`; provide the real URL in the private environment used by the existing Alloy service.
- `prometheus/gitops-alerts.yml`: app scrape availability, HTTP 5xx ratio, p95 latency, and Argo CD unhealthy/out-of-sync alerts. It contains no replica or restart rules.
- `grafana/gitops-platform.json`: app scrape availability, request rate, 5xx ratio, p95 latency and Argo CD sync status. It contains no KSM-dependent replica/restart panels.
- `kubernetes/alloy-observer/`: narrowly scoped Kubernetes read access for existing Alloy service discovery and GitOps namespace pod logs. No Secrets or write verbs are granted.

Hermes runs Alloy outside Kubernetes, where the default service discovery `.svc` hostname does not resolve. The metrics relabeling rules build `__address__` from the discovered Service ClusterIP and Service port, with brackets around IPv6 addresses. The original service hostname and port remain the `instance` label so existing metric series retain their identity. Headless Services and targets with missing or invalid address metadata are dropped. Hermes needs direct reachability to the discovered ClusterIPs. [Alloy service discovery metadata](https://grafana.com/docs/alloy/latest/reference/components/discovery/discovery.kubernetes/#service-role)

GitOps pod logs carry `namespace`, `pod` and `container` stream labels copied from Kubernetes discovery metadata. The log source uses the original metadata, including the pod UID, to tail containers and keeps the existing `instance` and `job` labels. After reload, use a time range covering new log entries in Loki and check both `{namespace="gitops-dev", pod=~".+", container=~".+"}` and `{namespace="gitops-prod", pod=~".+", container=~".+"}`. Confirm the expected pods appear with their container names and existing `instance` and `job` values.

## Reviewed integration sequence (not performed)

1. Review current Athena Prometheus/Grafana/Loki and Hermes Alloy configuration. Preserve existing jobs, retention, Docker log collection, Loki writer and alert routes; capture an authorized recovery copy before editing.
2. Confirm Hermes Alloy can reach the operator-configured Kubernetes API (in its private kubeconfig), app and Argo metrics services, Athena Prometheus remote-write URL and existing Loki writer. Safe endpoint examples are `https://192.0.2.10:6443`, `http://192.0.2.20:9090/api/v1/write` and `http://192.0.2.30:3100`; these TEST-NET examples are not real addresses. Confirm Athena remote-write and firewall settings. Stop if paths or receivers are unverified.
3. After the dedicated `gitops-observability` AppProject is applied, merge this child Application through Git and verify only the observer ServiceAccount/RBAC resources sync. The Application source path excludes the KSM manifest. Provision the short-lived read-only kubeconfig out of band at `/etc/alloy/hermes-observer.kubeconfig`, mode `0600`; never commit credentials.
4. Supply `ATHENA_PROMETHEUS_REMOTE_WRITE_URL` through the operator-managed Alloy environment file, then merge the fragment into the existing Hermes collector without replacing its configuration. Run `alloy validate` against the merged config before reload. After reload, verify the three scrape URLs use the discovered ClusterIPs and Service ports, check `up{job="gitops_services"}` on Athena for all three targets, and confirm target labels and log delivery.
5. Add these non-KSM alert rules to the existing Prometheus rule files and import the dashboard into the existing Grafana datasource. Preserve alert routing and test delivery with an approved test notification.
6. Verify app/Argo samples, logs, panels, rules and alert delivery before considering other integrations. NetworkPolicy stays disabled until its separate enforcement and connectivity gate passes.

Replica availability and container restart telemetry require KSM and remain deferred. Do not infer those signals from the app or Argo metrics. No new Prometheus, Grafana, Loki or Alloy installation is part of this integration.

## Security notes

The app ServiceAccount remains dedicated, tokenless and without RBAC. The Alloy observer identity is separate from CI and Argo credentials. Its Roles grant only `get/list/watch` for required Services, Pods and `get` for Pod logs in the specified namespaces. KSM has a separate deferred identity and is not installed by this stage. GHCR pull behavior remains independent of observability.
