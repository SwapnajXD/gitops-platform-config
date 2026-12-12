# Hermes GitOps observability integration

This stage reuses Athena's existing Prometheus, Grafana and Loki and Hermes' existing Alloy collector. It contains no KSM workload or KSM-dependent telemetry. The Argo child Application manages only the Alloy observer's read-only ServiceAccount, Roles and RoleBindings; its path is separate from the deferred KSM manifest. Its dedicated AppProject is applied and reviewed in the preceding workload-permissions stage.

## Included telemetry

- `alloy/hermes-workloads.alloy`: discovers the demo and Argo CD metric Services, scrapes their `/metrics` endpoints, and reads GitOps namespace pod logs into the existing `loki.write.athena` component. DeployLab uses a separate per-pod scrape job and the same existing Athena remote-write receiver. It creates no collector. Prometheus remote-write requires Athena receiver support and Hermes-only network access.
- `alloy/hermes-workloads.env.example`: a documentation-only TEST-NET URL for `ATHENA_PROMETHEUS_REMOTE_WRITE_URL`; provide the real URL in the private environment used by the existing Alloy service.
- `prometheus/gitops-alerts.yml`: demo and DeployLab dev and prod scrape availability, HTTP 5xx ratio, p95 latency, and Argo CD unhealthy/out-of-sync alerts. DeployLab error and latency alerts require active request traffic. It contains no replica or restart rules.
- `grafana/gitops-platform.json`: demo scrape availability, request rate, 5xx ratio, p95 latency, Argo CD sync status, and separate compact DeployLab dev and prod sections, each with availability, request rate, 5xx rate, p95 latency and process memory.
- `kubernetes/alloy-observer/`: narrowly scoped Kubernetes read access for existing Alloy service discovery and GitOps namespace pod logs. No Secrets or write verbs are granted.

### DeployLab scrape and log contract

DeployLab metrics reuse the existing `gitops_pods` Kubernetes pod discovery. Relabeling keeps only pod instances `deploylab-dev` in `gitops-dev` and `deploylab-prod` in `gitops-prod`, with a declared `http` container port of `3000`. The target address is built from the pod IP and port, so scrapes use individual pod IPs rather than Service DNS or load-balanced Service endpoints. The scrape job is `deploylab_pods`, path `/metrics`, and the target labels include `namespace`, `pod`, `environment`, `service="deploylab"`, and `cluster="hermes"`.

DeployLab exports `http_requests_total{method,route,status}`, `http_request_duration_seconds_bucket{method,route,status,le}` (plus `_sum` and `_count`), `http_request_errors_total{method,route,status}`, and Python process metrics including `process_resident_memory_bytes`. Health, readiness and metrics requests are excluded from the HTTP request series. The new dashboard and rules filter on the DeployLab job/service labels; existing demo rate, error and latency panels/rules filter on `service="gitops-platform-app"` so both applications remain separate in the shared namespace.

The existing Loki discovery covers all pods in `gitops-dev` and `gitops-prod`; its observer Roles already permit pod discovery and `pods/log` reads in both namespaces. It attaches `namespace`, `pod` and `container` stream labels. DeployLab's JSON log records remain in the log body and can be parsed with LogQL, for example `{namespace=~"gitops-(dev|prod)", pod=~"deploylab-(dev|prod)-.+", container=~".+"} | json`.

Hermes runs Alloy outside Kubernetes, where the default service discovery `.svc` hostname does not resolve. The metrics relabeling rules build `__address__` from the discovered Service ClusterIP and Service port, with brackets around IPv6 addresses. The original service hostname and port remain the `instance` label so existing metric series retain their identity. Headless Services and targets with missing or invalid address metadata are dropped. Hermes needs direct reachability to the discovered ClusterIPs. [Alloy service discovery metadata](https://grafana.com/docs/alloy/latest/reference/components/discovery/discovery.kubernetes/#service-role)

GitOps pod logs carry `namespace`, `pod` and `container` stream labels copied from Kubernetes discovery metadata. The log source uses the original metadata, including the pod UID, to tail containers and keeps the existing `instance` and `job` labels. After reload, use a time range covering new log entries in Loki and check both `{namespace="gitops-dev", pod=~".+", container=~".+"}` and `{namespace="gitops-prod", pod=~".+", container=~".+"}`. Confirm the expected pods appear with their container names and existing `instance` and `job` values.

## Reviewed integration sequence (not performed)

1. Review current Athena Prometheus/Grafana/Loki and Hermes Alloy configuration. Preserve existing jobs, retention, Docker log collection, Loki writer and alert routes; capture an authorized recovery copy before editing.
2. Confirm Hermes Alloy can reach the operator-configured Kubernetes API (in its private kubeconfig), app and Argo metrics services, Athena Prometheus remote-write URL and existing Loki writer. Safe endpoint examples are `https://192.0.2.10:6443`, `http://192.0.2.20:9090/api/v1/write` and `http://192.0.2.30:3100`; these TEST-NET examples are not real addresses. Confirm Athena remote-write and firewall settings. Stop if paths or receivers are unverified.
3. After the dedicated `gitops-observability` AppProject is applied, merge this child Application through Git and verify only the observer ServiceAccount/RBAC resources sync. The Application source path excludes the KSM manifest. Provision the short-lived read-only kubeconfig out of band at `/etc/alloy/hermes-observer.kubeconfig`, mode `0600`; never commit credentials.
4. Supply `ATHENA_PROMETHEUS_REMOTE_WRITE_URL` through the operator-managed Alloy environment file, then merge the fragment into the existing Hermes collector without replacing its configuration. Run `alloy validate` against the merged config before reload. After reload, verify the existing Service targets still use discovered ClusterIPs and Service ports, and that `deploylab_pods` targets use pod IPs on port 3000 with `service="deploylab"`, namespace, pod and environment labels.
5. Load the updated non-KSM rules and dashboard into the existing Prometheus/Grafana setup. Preserve existing alert routing. Confirm the DeployLab request/error/latency series and process memory in Athena, and confirm its JSON logs arrive in Loki with namespace, pod and container labels. Error-rate and latency alerts remain quiet without request traffic.
6. Verify demo and DeployLab samples, logs, panels and rules after reload. Alert notification delivery remains a separate operational check. NetworkPolicy stays disabled until its separate enforcement and connectivity gate passes.

Replica availability and container restart telemetry require KSM and remain deferred. Do not infer those signals from the app or Argo metrics. No new Prometheus, Grafana, Loki or Alloy installation is part of this integration.

## Security notes

The app ServiceAccount remains dedicated, tokenless and without RBAC. The Alloy observer identity is separate from CI and Argo credentials. Its Roles grant only `get/list/watch` for required Services, Pods and `get` for Pod logs in the specified namespaces. KSM has a separate deferred identity and is not installed by this stage. GHCR pull behavior remains independent of observability.
