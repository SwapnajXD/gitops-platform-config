# GitOps deployment configuration

Helm charts, Argo CD desired state, environment values and observability integration for the Kubernetes GitOps & Deployment Platform. This repository deploys the reference Fastify service and DeployLab to separate development and production namespaces.

The portfolio overview lives in the showcase repository. This README covers the configuration component; [acceptance evidence](docs/acceptance.md) records the validated releases, screenshots and limitations.

**Last verified deployment state:** retired on 2026-12-13 after temporary single-node HomeLab validation. The manifests preserve desired state; their presence does not imply running workloads. Clean-room installation and end-to-end redeployment remain untested.

## Structure

```text
argocd/             root/child Applications and scoped AppProjects
charts/             shared Helm chart, schema and namespace controls
envs/               reference service and DeployLab dev/prod values
observability/      Alloy fragment, observer RBAC, dashboard and alerts
scripts/            trusted promotion validation and status reporting
tests/              policy and collector regression checks
docs/               setup, operations, policy, acceptance and screenshots
```

## Delivery workflow

1. Application CI tests, builds, smoke-tests and scans an image, then publishes that validated image to GHCR.
2. CI opens separate dev/prod configuration PRs containing the immutable digest. It cannot approve or merge them.
3. The trusted validator executes from the PR base revision, reads proposed changes as Git data, and reports `gitops/promotion-policy` for the exact head SHA.
4. After review and merge, registered Argo CD Applications reconcile the configuration. CI has no Kubernetes credentials.

Validate development before promoting the same tested digest to production. Rollback uses an exact historical tag/digest pair from the same environment with explicit rollback metadata. See [promotion policy](docs/promotion-policy.md) and [operations](docs/operations.md).

## Environments

| Workload | Namespace | Replicas | Optional NodePort |
|---|---|---|---|
| Reference service dev | gitops-dev | 1 | 30080 |
| Reference service prod | gitops-prod | 2 | 30081 |
| DeployLab dev | gitops-dev | 1 | 30082 |
| DeployLab prod | gitops-prod | 2 | 30083 |

These are the retained desired settings and historical acceptance layout. DeployLab uses one immutable digest across dev/prod, port 3000, disabled experiments and a memory-backed `/dev/shm`. Its values disable duplicate namespace-policy ownership.

## Setup and verification

Supply a healthy k3s cluster, suitable Argo CD installation, registry access, DNS/private networking and compatible monitoring services. The infrastructure repository bootstraps Argo CD; it does not provision VMs or install k3s.

Follow [setup](docs/setup.md) to adapt repository URLs, source/image policy mappings, domains and private collector settings. Apply scoped AppProjects before registering root, and establish access controls before exposing workloads. Argo CD owns application resources; avoid competing manual Helm installations.

Render each environment locally before deployment. For example:

```sh
helm template gitops-platform-dev charts/gitops-platform-app \
  -n gitops-dev -f envs/dev/values.yaml
```

The setup guide includes all four render commands. Use the [operations checklist](docs/operations.md) to compare running digests, health, replicas and fresh telemetry with reviewed configuration. For restoration after retirement, follow the [teardown/redeployment runbook](docs/teardown-redeployment.md).

## Workload controls

The chart provides startup/readiness/liveness probes, requests and limits, quotas, LimitRanges and production PDBs. Pods use UID/GID 10001, a read-only root filesystem, RuntimeDefault seccomp, dropped capabilities and no privilege escalation. Dedicated workload ServiceAccounts disable token automount and have no application RBAC grants.

AppProjects restrict sources, destinations and resource types. Alloy has separate read-only discovery/log permissions without Secrets access. NetworkPolicy is disabled. Development readiness-control routes are unauthenticated and require restricted access; production disables them.

## Observability and evidence

Alloy collects application/Argo metrics and structured pod logs for existing Prometheus, Grafana and Loki services. DeployLab metrics are scraped per pod. Argo manages observer RBAC; collector host setup, credential renewal, dashboard import and receiver configuration require separate integration.

Final historical acceptance recorded 14/14 targets up and 12 healthy inactive live rules. The repository contains 11 project rules; these are different counting scopes. See [monitoring stages](docs/acceptance.md#monitoring-counts-by-stage) for the earlier counts and eight shared targets remaining after teardown.

- [Acceptance and rollback evidence](docs/acceptance.md)
- [Screenshot gallery](docs/screenshots/README.md)
- [Collector, dashboard and rule details](observability/README.md)

## Limitations

Single-node Kubernetes and non-HA Argo CD provide no node-level HA guarantee. KSM is deferred and NetworkPolicy is disabled. Recovery, backup integrity, alert firing/delivery, cold-boot behavior, clean-room installation and redeployment remain unverified. Signed source-to-image provenance is incomplete; solo-maintainer governance and best-effort freshness remain limitations. Load testing, penetration testing and continuous zero-downtime measurement are not claimed. Production rollouts should be sequential because shared quotas constrain overlapping surges.

See [all accepted limitations](docs/acceptance.md#accepted-limitations), including logging discrepancies and historical metadata publication decisions.
