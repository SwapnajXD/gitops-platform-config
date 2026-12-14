# GitOps observability integration

The independent platform uses native Alloy with external Prometheus, Grafana and Loki services. Historical acceptance temporarily reused Athena's services and Hermes' existing Alloy collector. The supplied fragment preserves that tested integration and needs reviewed host paths, labels and endpoint adaptation for another target. It does not imply permanent hosting or current collection. It contains no KSM workload or KSM-dependent telemetry. The Argo child Application manages only the Alloy observer's read-only ServiceAccount, Roles and RoleBindings; its path is separate from the deferred KSM manifest. Its dedicated AppProject is applied and reviewed in the preceding workload-permissions stage.

## Historical production acceptance

Operator verification recorded all 14 Prometheus targets healthy and all 12
alert rules healthy and inactive. Production DeployLab logs from both replicas
arrived in Loki and parsed as structured JSON. The production Grafana dashboard
was imported and saved. Alert firing and notification delivery remain untested;
see the [acceptance record](../docs/acceptance.md) for evidence and limitations.

The source file contains 11 project rules. Earlier counts describe different stages and scopes; see [monitoring counts by stage](../docs/acceptance.md#monitoring-counts-by-stage).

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

## Reproduction and operator verification sequence

1. Review current Athena Prometheus/Grafana/Loki and Hermes Alloy configuration. Preserve existing jobs, retention, Docker log collection, Loki writer and alert routes; capture an authorized recovery copy before editing.
2. Confirm Hermes Alloy can reach the operator-configured Kubernetes API (in its private kubeconfig), app and Argo metrics services, Athena Prometheus remote-write URL and existing Loki writer. Safe endpoint examples are `https://192.0.2.10:6443`, `http://192.0.2.20:9090/api/v1/write` and `http://192.0.2.30:3100`; these TEST-NET examples are not real addresses. Confirm Athena remote-write and firewall settings. Stop if paths or receivers are unverified.
3. After the dedicated `gitops-observability` AppProject is applied, merge this child Application through Git and verify only the observer ServiceAccount/RBAC resources sync. The Application source path excludes the KSM manifest. Provision the short-lived read-only kubeconfig out of band at `/etc/alloy/hermes-observer.kubeconfig`, mode `0600`; never commit credentials.
4. Supply `ATHENA_PROMETHEUS_REMOTE_WRITE_URL` through the operator-managed Alloy environment file, then merge the fragment into the existing Hermes collector without replacing its configuration. Run `alloy validate` against the merged config before reload. After reload, verify the existing Service targets still use discovered ClusterIPs and Service ports, and that `deploylab_pods` targets use pod IPs on port 3000 with `service="deploylab"`, namespace, pod and environment labels.
5. Load the updated non-KSM rules and dashboard into the existing Prometheus/Grafana setup. Preserve existing alert routing. Confirm the DeployLab request/error/latency series and process memory in Athena, and confirm its JSON logs arrive in Loki with namespace, pod and container labels. Error-rate and latency alerts remain quiet without request traffic.
6. Verify demo and DeployLab samples, logs, panels and rules after reload. Alert notification delivery remains a separate operational check. NetworkPolicy stays disabled until its separate enforcement and connectivity gate passes.

Replica availability and container restart telemetry require KSM and remain deferred. Do not infer those signals from the app or Argo metrics. No new Prometheus, Grafana, Loki or Alloy installation is part of this integration.

## Security notes

The app ServiceAccount remains dedicated, tokenless and without RBAC. The Alloy observer identity is separate from CI and Argo credentials. Its Roles grant only `get/list/watch` for required Services, Pods and `get` for Pod logs in the specified namespaces. KSM has a separate deferred identity and is not installed by this stage. GHCR pull behavior remains independent of observability.

## Dashboard source and import state

The versioned dashboard is [`grafana/gitops-platform.json`](grafana/gitops-platform.json), with environment-specific GitOps and DeployLab sections. Operator acceptance verified the GitOps dashboard and DeployLab updates were imported, and the production dashboard was imported and saved. Exact correspondence between saved Grafana content and the repository JSON was not independently compared during closeout. Argo CD manages observer RBAC, not Grafana imports or host configuration.

Availability means scrape health. Request-rate, 5xx-percentage, P95 latency and DeployLab process-memory panels are application telemetry; they do not establish node HA, replica availability or externally measured uptime. Alert rule evaluation was verified, but firing and notification delivery remain untested. Preserve the remaining log classification discrepancy and uninvestigated error-classified entries. See [operations and recovery](../docs/operations.md).

## Verified retirement and monitoring restoration

Operator verification on 2026-12-13 confirmed restoration and validation of the original native Alloy Docker logging configuration; removal of project observer RBAC, renewal timer/script/kubeconfig/drop-ins; removal of all eleven project Prometheus alerts; and disabling of remote-write reception. The original Prometheus data volume was preserved and all eight shared scrape targets were healthy. The Grafana project dashboard and Athena's guarded Prometheus LAN endpoint were intentionally retained. The endpoint's continued presence does not imply remote-write reception is enabled.

For interview redeployment, follow the [verified teardown and restoration runbook](../docs/teardown-redeployment.md). Recreate private observer access/renewal after RBAC is available, restore only project-specific host dependencies, re-enable restricted Prometheus remote-write reception without recreating its volume, and merge the project fragment into the native Docker logging baseline. Validate future configurations before reload, preserve shared jobs/logging, reload the eleven source rules and review/reuse the retained Grafana dashboard rather than duplicating it. Verify fresh per-pod samples and logs; retained history follows normal retention and may not fill a recent live time window. Historical acceptance reported 14 targets and 12 healthy live rules; those totals do not describe the retired state or guarantee the counts of a new demonstration.

This documentation pass records supplied teardown evidence only; it did not change host or monitoring configuration. Cold-boot behavior, alert firing/notification delivery and the existing log-classification limitations remain unverified. A subsequent complete redeployment remains untested.
