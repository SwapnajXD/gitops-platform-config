# Kubernetes GitOps & Deployment Platform

A Kubernetes delivery platform that turns application commits into tested container images and reviewed, immutable deployments. GitHub Actions produces the release; a protected configuration pull request records the desired image digest; Argo CD reconciles Helm workloads on a supplied Kubernetes cluster while the project is registered for deployment.

This is an independent project designed for reproducible deployment, testing and removal. The HomeLab Hermes k3s cluster was a **temporary learning, test and acceptance environment**, not a permanent hosting commitment. Cluster and monitoring services are external dependencies; a clean-room installation has not been independently validated.

**Functionally complete within the accepted scope.** Historical operator acceptance recorded six Argo CD Applications Synced and Healthy, four application/environment deployments, and working metrics, dashboards and structured logs. This repository is the primary project entry point. See [acceptance evidence and limitations](docs/acceptance.md). **Last verified deployment state: retired on 2026-12-13**, with shared HomeLab services retained. [Verified teardown and interview redeployment](docs/teardown-redeployment.md) preserves the lifecycle evidence.

## Problem statement

Application builds and cluster deployments need separate trust boundaries. Rebuilding during promotion, deploying mutable tags, or letting CI write directly to Kubernetes makes releases harder to review and recover. This project separates source, desired deployment state and cluster bootstrap, promotes the tested image by digest, and makes rollback a reviewed Git change.

## Delivery architecture

```mermaid
flowchart LR
  Commit[Application Git commit] --> CI[GitHub Actions]
  CI --> Test[Lint and unit tests]
  Test --> Build[Build one Docker image]
  Build --> Smoke[Container smoke test]
  Smoke --> Scan[Trivy vulnerability gate]
  Smoke --> SBOM[SPDX SBOM artifact]
  Scan --> Registry[GHCR image and immutable digest]
  Registry --> PR[Configuration pull request]
  PR --> Policy[Trusted base branch policy and review]
  Policy --> Main[Configuration main branch]
  Main --> Argo[Argo CD reconciliation]
  Argo --> Helm[Helm workloads on target Kubernetes cluster]
  Registry --> Helm
  Helm --> Dev[gitops-dev namespace]
  Helm --> Prod[gitops-prod namespace]
  Client[Browser] --> Ingress[Traefik ingress]
  Client --> NodePort[Optional NodePort through Tailscale]
  Ingress --> Helm
  NodePort --> Helm
  Ansible[Ansible Argo CD bootstrap] --> Argo
```

CI has no Kubernetes credentials. Hermes supplied the Kubernetes substrate for the recorded acceptance run. The infrastructure repository implements Ansible Argo CD bootstrap against an operator-supplied k3s cluster; it contains no Terraform root or provisioned VM resources. Terraform belongs to the external infrastructure provisioning layer, not a requirement to keep this project on HomeLab. Optional EKS deployment is not implemented.

## Technology stack

| Layer | Implementation |
|---|---|
| Application | Node.js 22, Fastify, Pino JSON logs, prom-client; separate DeployLab workload |
| CI and artifacts | GitHub Actions, Docker Buildx, Trivy, SPDX SBOM, GHCR |
| Deployment | Immutable image digests, protected GitHub PRs, trusted promotion policy |
| Kubernetes | Helm, Argo CD, Traefik; historical acceptance on temporary single-node Hermes k3s |
| Infrastructure configuration | Ansible bootstrap; operator-supplied VM/network/cluster prerequisites |
| Observability | Native Grafana Alloy, Prometheus, Grafana and Loki; Hermes/Athena provided the acceptance integration |
| Private access | Tailscale with optional NodePort Services |

## Repositories and structure

| Repository | Responsibility |
|---|---|
| [gitops-platform-app](https://github.com/SwapnajXD/gitops-platform-app) | Reference service, endpoint tests, container and release workflow |
| [gitops-platform-config](https://github.com/SwapnajXD/gitops-platform-config) | This repository: desired state, Helm, Argo CD, policy and observability |
| [gitops-platform-infra](https://github.com/SwapnajXD/gitops-platform-infra) | Existing-cluster integration and Ansible Argo CD bootstrap |

```text
argocd/             root Application, child Applications and scoped AppProjects
charts/             shared application Helm chart and namespace controls
envs/               GitOps and DeployLab dev/prod values
observability/      Alloy fragment, observer RBAC, dashboard JSON and alert rules
scripts/            trusted promotion validation and commit-status reporting
tests/              policy and collector regression checks
docs/               setup, operations, acceptance, evidence and screenshot manifest
```

## CI/CD and immutable promotion

1. Application pull requests run lint, coverage tests and promotion-helper tests, then build one image, smoke-test it and scan the image archive with Trivy. The gate rejects fixable HIGH/CRITICAL vulnerabilities (`ignore-unfixed: true`). The workflow generates an SPDX SBOM and retains scan evidence.
2. A successful push to application `main` publishes that validated image to GHCR without rebuilding. Full-SHA tags provide traceability; the registry digest provides deployment identity. A mutable `main` tag exists for convenience and weekly rescanning.
3. After checking source freshness, CI opens separate dev and prod configuration PRs. It cannot approve or merge them. Review development before accepting production promotion of the same tested digest.
4. The trusted policy runs from the configuration PR's base commit, reads proposed files as Git data, and publishes `gitops/promotion-policy` against the exact head SHA. Normal image changes must match approved application source and registry digest. DeployLab has its own approved source mapping.
5. A reviewed merge changes Git desired state. While the root and child Applications are registered on the target cluster, Argo CD reconciles it automatically with pruning, self-heal and bounded child-Application retries. No manual Helm deployment or CI `kubectl` deployment is part of this lifecycle.

Source freshness is checked at validation time and should be rechecked before merge; it is not atomic across repositories. GitHub Actions status attribution does not isolate policy from a malicious trusted repository writer. See [trusted policy and rollback rules](docs/promotion-policy.md).

The accepted release B run completed all four CI jobs:

![Successful release B CI pipeline with test, image, publish and promote jobs](docs/screenshots/github-actions-pipeline.png)

## Environments and historical acceptance deployment

| Workload | Argo CD Application | Namespace | Replicas | Traefik host | NodePort |
|---|---|---|---|---|---|
| GitOps development | `gitops-platform-dev` | `gitops-dev` | 1 | `dev.gitops.lab` | 30080 |
| GitOps production | `gitops-platform-prod` | `gitops-prod` | 2 | `prod.gitops.lab` | 30081 |
| DeployLab development | `deploylab-dev` | `gitops-dev` | 1 | `dev.deploylab.lab` | 30082 |
| DeployLab production | `deploylab-prod` | `gitops-prod` | 2 | `prod.deploylab.lab` | 30083 |

At acceptance, together with `root` and `gitops-observability`, all six Applications were verified **Synced and Healthy**. Config [PR #27](https://github.com/SwapnajXD/gitops-platform-config/pull/27) merged at `5018b5e` with all four trusted policy checks passing. All four NodePort Services deployed successfully and browser access was confirmed. Existing ingress configuration was preserved.

The table and screenshots describe the accepted historical deployment. **Verified retirement — 2026-12-13:** the operator confirmed removal of root and all five children, six project pods, four NodePorts and project workload/observer resources. The last verified state is retired, not currently serving these applications. Shared infrastructure, empty namespaces and the Grafana interview dashboard were retained. See [teardown evidence and redeployment](docs/teardown-redeployment.md). This documentation pass records supplied evidence; it did not perform live operations.

During an active deployment, access NodePort using `http://<cluster-tailscale-host>:<nodeport>` from an authorized Tailscale client. Host firewall, systemd and routing details belong in the operator's HomeLab documentation. Configured boot dependencies do not establish firewall cold-boot persistence.

Captured evidence: [PR #27 and its four passing checks](docs/screenshots/trusted-promotion-policy.png), [GitOps dev on release B](docs/screenshots/gitops-dev.png) and [GitOps prod on release A](docs/screenshots/gitops-prod.png).

## Kubernetes security and workload controls

The chart provides startup, readiness and liveness probes, CPU/memory requests and limits, namespace ResourceQuotas and LimitRanges, and production PodDisruptionBudgets. Pods run as UID/GID 10001 with a read-only root filesystem, `RuntimeDefault` seccomp, dropped capabilities and no privilege escalation. Dedicated application ServiceAccounts have no application RBAC grants and disable token automount.

AppProjects restrict sources, destinations and managed resource types. Alloy uses a separate read-only observer identity for discovery and pod logs, without Secrets access or write verbs. CI publication and cross-repository promotion credentials are separate from Argo CD's read-only repository key. NetworkPolicy remains disabled. Development enables readiness-control routes for demonstrations; production disables them. These are unauthenticated development controls and need restricted access.

## Infrastructure provisioning and reproduction

Hermes VM, k3s, Traefik, Tailscale and Athena monitoring already existed and were temporarily used to validate the independent project. Equivalent operator-provided Kubernetes and observability dependencies can support another deployment; the checked-in host labels, source mappings, DNS and private collector settings require adaptation. This project does not claim to have provisioned the acceptance infrastructure. Ansible installs/configures non-HA Argo CD and its repository credential; it does not install k3s or configure host networking. The [infrastructure README](https://github.com/SwapnajXD/gitops-platform-infra#readme) describes prerequisites, configuration and recovery boundaries.

Start with [setup and reproduction](docs/setup.md): prepare the supplied cluster and namespace capacity, bootstrap or reuse Argo CD, configure repository access, apply all three scoped AppProjects, then register the root Application. Adapt repository URLs, DNS and private collector configuration for an independent installation. These are reproduction instructions, not a claim that a clean-room installation was tested.

## Observability architecture

```mermaid
flowchart LR
  App[GitOps application metric Services] --> Alloy[Native Alloy collector]
  Pods[DeployLab per-pod metrics] --> Alloy
  Argo[Argo CD metrics Service] --> Alloy
  Logs[Kubernetes structured pod logs] --> Alloy
  RBAC[Read-only observer identity] --> Alloy
  Alloy -->|remote write| Prometheus[Prometheus receiver]
  Alloy -->|existing Loki writer| Loki[Loki receiver]
  Prometheus --> Rules[Prometheus alert rule evaluation]
  Prometheus --> Grafana[Grafana]
  Loki --> Grafana
```

The diagram shows the portable integration roles; the historical installation used native Alloy on Hermes and Prometheus/Grafana/Loki on Athena. Those shared services are not project teardown targets.

Dashboards cover application scrape availability, HTTP request rate, HTTP 5xx percentage, P95 latency, DeployLab process memory and Argo CD synchronization/health. DeployLab collection addresses individual pod IPs, preserving namespace, environment and pod labels; GitOps app and Argo metrics use discovered Service ClusterIPs. Structured logs retain namespace, pod and container labels and support JSON parsing in Loki.

At acceptance, **14/14 Prometheus targets were up** and **12 alert rules were healthy and inactive**. Fresh structured logs were verified from both DeployLab production replicas. Environment-specific GitOps/DeployLab dashboard sections are source-controlled; imported GitOps/DeployLab dashboards and a saved production dashboard were verified by the operator. Repository JSON alone does not establish the exact live dashboard revision. Alert firing and notification delivery were not tested. See [collector, dashboards and rules](observability/README.md).

The imported dashboard capture shows GitOps dev/prod and DeployLab development panels. Idle or empty panels do not establish error-path behavior or continuous availability.

![Imported GitOps dashboard with application and Argo metrics plus DeployLab development telemetry](docs/screenshots/grafana-gitops-overview.png)

## Controlled rollback demonstration

Development followed **Release A → Release B → Rollback to A → Restore B** through protected configuration PRs. Production remained on release A throughout the development exercise. The policy accepted an exact historical tag/digest pair from the same environment's first-parent history; a separate restore PR returned development to B. Argo CD reconciled each reviewed change.

[Acceptance evidence](docs/acceptance.md) links the actual PR history and release digests. No continuous availability measurement or zero-downtime guarantee is claimed. The [operations runbook](docs/operations.md) explains verification and durable Git-based rollback.

## DeployLab integration

DeployLab uses the shared Helm chart with independent Argo CD Applications and values. The accepted development and production deployments used the **same immutable image**, with one and two replicas respectively; the committed values preserve that desired state for reproduction. Runtime adaptations include image-digest metadata injection, a memory-backed 16 MiB `/dev/shm`, port 3000 and disabled experiments. DeployLab does not duplicate namespace quota ownership. Production rollouts should run sequentially because shared namespace surge capacity is constrained.

DeployLab production exposes runtime release identity, readiness and disabled experiments; the [development capture](docs/screenshots/deploylab-dev.png) shows the same source revision. The identical immutable image is recorded in environment values and the acceptance record.

![DeployLab production runtime, ready probes, disabled experiments and successful HTTP response](docs/screenshots/deploylab-prod.png)

## Teardown and redeployment

The deployment lifecycle is **prepare dependencies → register GitOps → validate → retire project integrations → redeploy when needed**. Project completion and evidence remain valid after resources are removed; repository contents are the reproducible deployment definition, not a declaration that a cluster is currently running them.

The [verified teardown and interview redeployment runbook](docs/teardown-redeployment.md) records root removal non-cascading, child cleanup through existing cascading finalizers, retirement of dedicated credentials/renewal/RBAC and the project firewall guard without restarting k3s. Original native Alloy Docker logging was restored and validated. Eleven project Prometheus alerts were removed, remote-write reception was disabled, the original data volume was preserved and all eight shared targets were healthy. Hermes observed memory use fell from 3154 MiB to 2921 MiB; this is a point observation, not a sustained resource guarantee.

Shared k3s, Argo CD, Traefik, Docker, Tailscale and monitoring remain, along with empty project namespaces, the Grafana dashboard for interviews and Athena's guarded Prometheus LAN endpoint. Floci was already stopped; AWS project resources were untouched.

For an approved interview redeployment, restore the removed read-only repository credential, AppProjects, observer renewal/access, NodePort protection and monitoring integration; register root last. Re-enable guarded remote-write reception, merge the Alloy fragment into the restored Docker logging baseline, reload the 11 project rules and reuse the retained dashboard. Follow [setup](docs/setup.md) and the runbook; fresh deployment/telemetry verification is required. End-to-end redeployment and clean-room installation remain untested.

## Active deployment verification

Read-only checks from an authorized operator workstation (set `CLUSTER_TAILSCALE_HOST` privately first):

```sh
kubectl -n argocd get applications
kubectl -n gitops-dev get deployments,pods,services,ingresses
kubectl -n gitops-prod get deployments,pods,services,ingresses
kubectl -n gitops-prod get resourcequota,limitrange,pdb
curl -fsS "http://${CLUSTER_TAILSCALE_HOST}:30080/healthz"
curl -fsS "http://${CLUSTER_TAILSCALE_HOST}:30080/readyz"
curl -fsS "http://${CLUSTER_TAILSCALE_HOST}:30080/version"
```

Repeat endpoint checks for each NodePort; compare live container `imageID` and runtime revision with the reviewed values. Check Grafana/Prometheus and fresh Loki logs separately. See [operations](docs/operations.md) for commands and interpretation. Acceptance is historical operator evidence; this documentation pass did not query or mutate Kubernetes.

## Screenshots

Seven supplied screenshots were reviewed for sensitive information. Three are embedded above; the [screenshot manifest and gallery](docs/screenshots/README.md) links all available images, explains exactly what they show, and lists optional missing captures. Historical rollback evidence remains the [actual PR history](docs/acceptance.md#rollback-evidence); no historical screenshot was fabricated.

## Operational limitations

- Accepted Hermes topology was single-node; no node-level high availability or measured zero-downtime guarantee.
- NetworkPolicy disabled; kube-state-metrics and replica/restart telemetry deferred.
- Full VM restore, backup integrity and off-host backup unverified.
- Firewall cold-boot persistence, post-deployment LAN rejection and Alloy cold-boot behavior untested.
- Alert firing/notification delivery, sustained load and penetration testing untested.
- Source-to-image provenance is not fully established; immutable references and SBOMs do not prove it.
- Solo-maintainer governance; trusted repository writers remain within the policy trust boundary.
- Sequential production rollouts recommended due to shared namespace quotas.
- Log-level classification discrepancy and uninvestigated error-classified entries remain documented.
- Earlier rejected out-of-order sample had no recurrence in the inspected window; earlier idle 5xx panels and unexercised error traffic do not prove error-path behavior.
- Historical exposure/author metadata decisions and current repository protections need owner review before changing repository visibility; no history rewrite or visibility change is part of closeout.

The complete [acceptance record](docs/acceptance.md) preserves these boundaries. EKS, full host provisioning and deferred integrations are future options outside the accepted scope.
