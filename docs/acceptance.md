# Acceptance and evidence

The Kubernetes GitOps & Deployment Platform is functionally complete within the agreed scope. Evidence consists of recorded CI results, deployment checks through 2026-12-13 and repository inspection. These results do not establish current availability.

## Historical validation and current status

Hermes temporarily hosted this independent project for HomeLab learning, testing and acceptance. The results below describe that successful historical session, not a permanent deployment or current availability guarantee. **Last verified state: retired on 2026-12-13**, based on recorded teardown checks. Root and all five children, six project pods and four NodePorts were removed, with shared infrastructure retained. Project completion and historical acceptance remain valid. Retained manifests and digests support reproduction; clean-room installation and a subsequent end-to-end redeployment remain untested.

See the [verified teardown evidence and interview redeployment runbook](teardown-redeployment.md) for removed/retained resources, the 3154 → 2921 MiB memory observation, eight healthy shared Prometheus targets and monitoring restoration steps. No historical evidence or acceptance limitation is superseded by that plan.

## Historical accepted inventory

All six Argo CD Applications were Synced and Healthy: `root`, `gitops-observability`, `gitops-platform-dev`, `gitops-platform-prod`, `deploylab-dev`, `deploylab-prod`.

| Workload | Namespace | Replicas | NodePort |
|---|---|---|---|
| GitOps dev | gitops-dev | 1 | 30080 |
| GitOps prod | gitops-prod | 2 | 30081 |
| DeployLab dev | gitops-dev | 1 | 30082 |
| DeployLab prod | gitops-prod | 2 | 30083 |

[Config PR #27](https://github.com/SwapnajXD/gitops-platform-config/pull/27) merged at `5018b5e` with all four trusted policy checks passing. All four NodePort Services deployed and browser access was confirmed. Existing ingress remained in place. Private firewall/systemd/network implementation belongs in HomeLab documentation.

DeployLab dev/prod reference source `2bd8bca76f92c465fcba8a9d512fd01b5ca8a1a5` and the same image digest `sha256:8f936a5ae77ce956a89aace108f015d1a7a9c6b79eb6e79ecf2409fc006c8060`.

## Verified delivery and workload behavior

Automated application CI, container smoke testing/scanning, GHCR publication, digest promotion, protected configuration PRs and Argo CD automated reconciliation were accepted. Development and production are separate namespaces on the same cluster. Probes, resources, namespace quotas/LimitRanges, production PDBs, non-root execution, restricted ServiceAccounts and controlled GitOps rollback were verified. DeployLab dev/prod endpoints, runtime metadata and production structured logs were accepted. Direct NodePort access through Tailscale was confirmed.

## Rollback evidence

| Release | App source commit | Image digest |
|---|---|---|
| A | `d713b7e31d9d24ec4a094eb045a2dabd91977e53` | `sha256:8eeee5590a336b3ff3555aacc3026adb67d7d41e0a284b0eb4c05c2f094aa93c` |
| B | `9a2068e779deb8f02e8acf4695e73e9733647768` | `sha256:ec0cee4aaab8ccfc3addc873a18c29985afa6ce9d06b68480a094f1f4d28d734` |

Sequence: **A → B → rollback to A → restore B** in development. Production stayed on A (2/2 replicas); dev ended on B (1/1). Operator checks verified health/readiness, runtime SHA, actual digest and zero restarts at the observed checkpoints. They did not continuously measure availability.

- [App PR #10](https://github.com/SwapnajXD/gitops-platform-app/pull/10) and [CI run 48998056072](https://github.com/SwapnajXD/gitops-platform-app/actions/runs/48998056072) built, scanned and published B.
- [Config PR #13](https://github.com/SwapnajXD/gitops-platform-config/pull/13) promoted B to dev.
- [Config PR #15](https://github.com/SwapnajXD/gitops-platform-config/pull/15) rolled dev back to A using historical config revision `4af15eaa5126fea3ada95d3327f295db637cddb5`.
- [Config PR #16](https://github.com/SwapnajXD/gitops-platform-config/pull/16) restored B via normal promotion, without rollback metadata.
- [Config PR #11](https://github.com/SwapnajXD/gitops-platform-config/pull/11) added trusted registry-digest verification; [PR #12](https://github.com/SwapnajXD/gitops-platform-config/pull/12) demonstrated rejection of a deliberately incorrect digest and was closed unmerged.

The links identify recorded evidence; hosted status has not been refreshed during local cleanup. PR history is the retained rollback evidence; no historical rollback screenshot is available.

## Observability acceptance

Final verification recorded 14 Prometheus targets, all up, and 12 alert rules, all healthy and inactive. Fresh DeployLab production logs from both replicas reached Loki and parsed as structured JSON. Native Alloy and Prometheus validation had passed during integration.

The GitOps dashboard and subsequent DeployLab updates were imported during acceptance; the production dashboard was imported and saved. Source-controlled JSON is [gitops-platform.json](../observability/grafana/gitops-platform.json). Import evidence does not assert byte-for-byte identity of the saved live dashboard and repository JSON. Metrics cover availability, rate, 5xx percentage, P95 latency, DeployLab process RSS and Argo sync/health, with environment and per-pod labels where collected.

[PR #21](https://github.com/SwapnajXD/gitops-platform-config/pull/21) integrated DeployLab observability; [PR #22](https://github.com/SwapnajXD/gitops-platform-config/pull/22) corrected percentage scaling; [PR #23](https://github.com/SwapnajXD/gitops-platform-config/pull/23) recorded the live-verified idle-safe query. [PR #24](https://github.com/SwapnajXD/gitops-platform-config/pull/24), [PR #25](https://github.com/SwapnajXD/gitops-platform-config/pull/25) and [PR #26](https://github.com/SwapnajXD/gitops-platform-config/pull/26) registered production release, enabled production reconciliation and extended observability.

### Monitoring counts by stage

| Stage | Count | Meaning |
|---|---|---|
| Original monitoring design | 7 proposed rules | Included two KSM-dependent rules; this was not the accepted deployed configuration. |
| Accepted app/Argo monitoring scope | 5 source rules | KSM-dependent replica/restart rules were removed when KSM was deferred. |
| DeployLab development integration | 12 live targets / 9 live rules | Recorded at PR #21; an intermediate live inventory before production integration. |
| Final source-controlled rules | 11 project rules | Five app/Argo rules plus three DeployLab dev and three DeployLab prod rules. |
| Final live acceptance | 14 targets / 12 rules | Aggregate live inventory after production integration. The retained evidence does not identify the extra live rule; do not attribute all 12 to this repository. |
| After teardown | 8 shared targets | Project collection and 11 project rules were removed; existing shared monitoring remained. |

Source-rule counts, aggregate live inventories and post-teardown shared targets measure different scopes. These observations are not a guaranteed target/rule count for future deployments.

## Accepted limitations

- Single-node k3s and non-HA Argo CD; no node-level HA or independently measured zero downtime.
- NetworkPolicy disabled. kube-state-metrics, replica-availability and restart monitoring deferred; Argo/app metrics cannot substitute for those signals.
- Monthly VM backup coverage was recorded, but full restore, archive integrity and off-host protection remain unverified.
- Firewall cold-boot persistence, post-deployment LAN rejection and Alloy cold-boot behavior untested. Token renewal/restart verification is not cold-boot proof.
- Alert rule evaluation was verified; alert firing and notification delivery were not tested.
- Log-level classification discrepancy and uninvestigated error-classified entries remain.
- Sequential production rollouts recommended: simultaneous surges can exceed namespace quotas.
- Source-to-image provenance is not fully established. OCI labels, SHA tags, digest resolution and SBOMs are not signed provenance.
- Solo-maintainer governance, best-effort cross-repository freshness and GitHub Actions status-source limitations remain; see [policy](promotion-policy.md).
- Earlier idle 5xx panels lacked samples and error traffic was not exercised. An earlier out-of-order sample was rejected with no recurrence in the inspected window. No sustained load or penetration testing is claimed.
- Hosted CI reported Node.js 20 action deprecation warnings; action maintenance remains future work.
- Independent clean-room reproduction was not tested. EKS, full host provisioning and deferred integrations are outside accepted scope.
- The existing historical review recorded private infrastructure metadata in reachable history and personal author metadata. An owner decision is still needed before publication, and all-refs scanning must cover the final publication refs. Documentation cleanup does not sanitize existing history.

## Screenshots and publication boundaries

Seven screenshots were reviewed and integrated; the [manifest](screenshots/README.md) describes what each shows and which captures are unavailable. Rollback evidence remains the linked PR history. Recorded closeout evidence marks [obsolete promotion PR #14](https://github.com/SwapnajXD/gitops-platform-config/pull/14) closed; hosted status has not been refreshed during cleanup.

Historical infrastructure metadata and personal author metadata need an explicit publication decision. All-refs scanning, live repository protections and credential permissions remain separate checks. The local untracked Alloy regression test also needs separate review. Local workspace scanning has reported zero findings; final refs still require scanning after changes or history remediation. No history remediation or remote publication validation is claimed here.
