# Setup and reproduction

These steps reproduce the independent project against operator-supplied cluster and observability dependencies. Hermes was the temporary HomeLab learning/test/acceptance environment; there is no requirement to keep it deployed there. The implemented bootstrap path integrates with a supplied k3s cluster, rather than provisioning the substrate. They were not executed during documentation closeout. Use an authorized operator workstation and review ownership before applying resources to an existing cluster.

## Prerequisites and order

1. Prepare a healthy k3s cluster with Traefik, namespace capacity, working DNS/networking and registry access. Hermes was the historical single-node acceptance target; this project does not create its VM or install k3s. The two workload namespaces are `gitops-dev` and `gitops-prod`. Preserve existing ownership and workloads.
2. Clone the [app](https://github.com/SwapnajXD/gitops-platform-app), [config](https://github.com/SwapnajXD/gitops-platform-config) and [infra](https://github.com/SwapnajXD/gitops-platform-infra) repositories. Install Git, Helm 3, kubectl and, for bootstrap, Ansible and SSH with sudo access to the target. Optional Argo CD CLI helps inspection.
3. Reuse a healthy shared Argo CD installation where available. After the verified 2026-12-13 teardown, re-register the config repository with a privately supplied read-only credential: its dedicated Argo credential was removed. Do not reinstall retained Argo CD merely to restore repository access. If a suitable target needs bootstrap, follow the infrastructure README to install a reviewed Argo CD release and register this config repository using a read-only deploy key. The accepted Argo CD version was v3.6.4; verify compatibility for a new installation. Review the upstream manifest and `--force-conflicts` bootstrap behavior before adopting an existing install.
4. For a fork, update repository URLs in `argocd/`, the Ansible repository setting, the app CI promotion destination and the trusted application's source/image mappings through reviewed changes. Existing chart defaults and environment values point to the accepted published releases. Keep approved registry and policy mappings consistent.
5. Set up protected branches, required review/checks and scoped application CI credentials as described in the app README and [policy](promotion-policy.md). No CI cluster credentials. Public GHCR images need no pull Secret; private images require an out-of-band scoped pull credential.
6. Review and apply the three AppProjects, then the root Application, from this repository:

```sh
kubectl apply -n argocd -f argocd/projects/gitops-bootstrap.yaml
kubectl apply -n argocd -f argocd/projects/gitops-platform.yaml
kubectl apply -n argocd -f argocd/projects/gitops-observability.yaml
kubectl apply -n argocd -f argocd/root.yaml
```

The root uses `gitops-bootstrap` and creates child Applications. `gitops-observability` manages observer RBAC only, not a monitoring stack. Workload charts manage quotas and LimitRanges; DeployLab disables duplicate namespace-policy ownership. Review automated pruning and resource finalizers before bootstrap or removal.

## Review manifests locally

Use release names matching Argo CD; do not manually `helm install` resources managed by Argo:

```sh
helm template gitops-platform-dev charts/gitops-platform-app -n gitops-dev -f envs/dev/values.yaml
helm template gitops-platform-prod charts/gitops-platform-app -n gitops-prod -f envs/prod/values.yaml
helm template deploylab-dev charts/gitops-platform-app -n gitops-dev -f envs/deploylab/dev/values.yaml
helm template deploylab-prod charts/gitops-platform-app -n gitops-prod -f envs/deploylab/prod/values.yaml
```

These commands are documented for reproduction; no Helm validation was run during closeout. The comments saying “Placeholder” in the GitOps environment values are legacy comments: their full-SHA tags and digests are real accepted releases, not placeholder deployment instructions.

## Access and observability

Configure local DNS/host mappings for `dev.gitops.lab`, `prod.gitops.lab`, `dev.deploylab.lab` and `prod.deploylab.lab` to the cluster ingress address. Direct HTTP NodePort access uses `<cluster-tailscale-host>` and ports 30080–30083. Do not infer public exposure controls from a Service manifest: follow private HomeLab firewall/Tailscale documentation. No host networking changes are performed by this repo.

Use [observability integration](../observability/README.md) to merge the fragment into an existing native Alloy collector, provide a private observer kubeconfig and remote-write URL, and import dashboard/rules into existing Prometheus/Grafana/Loki. Git manages observer RBAC; collector host configuration, credential renewal, dashboard import and Prometheus configuration are operator integration steps. There is no automated Athena stack provisioning here.

The deployment was verified retired on 2026-12-13. For an interview redeployment, retained namespaces and shared services may be reused after ownership/capacity review; restore removed AppProjects, repository/observer access, renewal units and NodePort guard before exposure. Remote-write reception is disabled: re-enable it with reviewed restrictions while preserving the original Prometheus volume and eight shared targets. Merge the project Alloy fragment into restored native Docker logging, load the eleven project rules and verify/reuse the intentionally retained Grafana dashboard. The guarded Athena LAN endpoint alone does not enable remote-write ingestion.

Register root last among bootstrap manifests after reviewing access/dependencies; activate observer collection only once RBAC and fresh credentials exist. The [verified teardown and interview redeployment runbook](teardown-redeployment.md) details monitoring restoration and future checks. A full redeployment has not been verified yet.

Finish with [deployment verification](operations.md) and compare against historical [acceptance](acceptance.md). Record fresh timestamped results for the new session; retained source and screenshots do not establish current availability. A healthy dashboard alone does not verify alert delivery or disaster recovery.
