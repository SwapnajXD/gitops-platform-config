# Operations and recovery

Use an authorized workstation and the correct kubeconfig. Routine checks below are read-only; rollback requires a protected PR. CI must not receive operator credentials.

## Active deployment versus historical evidence

This independent platform was temporarily validated on Hermes for learning and acceptance. Operations below apply only when it is actively registered on a target cluster; the [acceptance record](acceptance.md) describes historical success, not current service status. The operator verified retirement on 2026-12-13; this documentation revision records those supplied results without executing live changes. Project workloads/endpoints are absent in the last verified state.

The [verified teardown and interview redeployment runbook](teardown-redeployment.md) records completed root/child removal, retired project integrations and retained shared services. Its read-only inventory and teardown procedure are reference material for future sessions. Restore repository/observer credentials, firewall protection and monitoring before using active-deployment checks again. Do not delete the `argocd` namespace or a pre-existing workload namespace as project cleanup.

## Verify an active deployment

```sh
kubectl -n argocd get applications
kubectl -n gitops-dev get deployments,pods,services,ingresses
kubectl -n gitops-prod get deployments,pods,services,ingresses
kubectl -n gitops-prod get resourcequota,limitrange,pdb
kubectl -n gitops-dev get pods -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.status.containerStatuses[*].imageID}{"\n"}{end}'
kubectl -n gitops-prod get pods -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.status.containerStatuses[*].imageID}{"\n"}{end}'
```

Expect the [six accepted Applications and workload counts](acceptance.md). Compare the running image IDs to the environment values; inspect readiness and restart counts. Request `/healthz`, `/readyz`, `/version` and `/metrics` via the appropriate NodePort or ingress. Expected NodePorts: GitOps dev/prod 30080/30081; DeployLab dev/prod 30082/30083. Use `<cluster-tailscale-host>` for private access. Check all replicas, not only a load-balanced response.

If unhealthy, use `kubectl describe pod <pod> -n <namespace>`, pod events and `kubectl logs <pod> -n <namespace>` (or `--previous` after restart). Review Argo sync errors, image availability, namespace quota and probe failures before proposing a change. Run production rollouts sequentially; overlapping surge pods can exceed quota.

## Reviewed rollback

1. Select the last known-good exact tag/digest pair for the affected environment from config `main` first-parent history. Check prior acceptance and GHCR retention; a historical Git reference alone does not prove health.
2. Open a PR changing only that environment's image fields. Add `Rollback-Reason:` and `Rollback-Target-Revision:` metadata with a meaningful reason and full historical config SHA. See [policy](promotion-policy.md) for exact rules.
3. Wait for trusted validation and required human review, then merge through normal protections. Argo CD reconciles the Git change. An Argo UI rollback is not durable while automatic sync follows Git.
4. Check Synced/Healthy, expected live digest, ready replicas, endpoint revision, restart count and fresh telemetry. Restore the newer release through a separate reviewed PR, using normal promotion if current source freshness permits. Keep production unchanged during a development demonstration.

The accepted [A → B → A → B exercise](acceptance.md) established controlled development rollback, not zero downtime. Future stateful migrations would need separate data-compatibility/recovery planning.

## Observability checks

After verified teardown, original Alloy Docker logging was restored and validated, eleven project alerts were removed, remote-write reception was disabled and eight shared Prometheus targets were healthy with the original data volume preserved. The retained interview dashboard may display historical data within normal retention; it is not evidence of an active project deployment. For a new demonstration, restore guarded remote-write reception, project collection/rules and fresh data as described in the runbook.

In Prometheus inspect target health and rule evaluation. Final acceptance was 14/14 targets up and 12 healthy inactive rules; counts are a dated observation, not a permanent service objective. Review request rate, 5xx percentage and P95 only with suitable traffic and time windows. Scrape availability is not an external uptime measurement. In Grafana select the intended environment and review imported dashboard revision; source JSON is not automatically imported by Argo.

In Loki select a recent time range and use:

```logql
{namespace="gitops-prod", pod=~"deploylab-prod-.+", container=~".+"} | json
```

Confirm fresh records from both production replicas. Preserve the documented log classification discrepancy. KSM-based restart and replica telemetry, alert firing and notification delivery remain outside verified acceptance.

## Backup and recovery reference

Existing HomeLab monthly VM backups cover Hermes; backup integrity, off-host copies and an isolated full restore have not been verified. The cluster uses SQLite. A consistent database backup must use SQLite's backup API or an approved stopped-service procedure; copying a live `state.db` alone can omit WAL state. Include cluster configuration, manifests, certificates and keys in protected encrypted backup storage. Keep actual VM IDs, storage paths and restore commands in private HomeLab documentation.

Recovery planning must record versions, checksums, retention and destination, restore to an isolated VM, and verify API, Argo state and workload recovery before claiming recoverability. These are unexecuted recovery requirements, not a request to change infrastructure during closeout. Git and GHCR do not replace cluster and credential backups.
