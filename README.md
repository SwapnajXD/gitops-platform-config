# GitOps Deploy Platform config

This chart deploys the GitOps Deploy Platform HTTP app with a ClusterIP service, health probes, resource limits, and optional Traefik ingress and disruption budget.

Render an environment locally:

```sh
helm template gitops-platform-app charts/gitops-platform-app -n gitops-dev -f envs/dev/values.yaml
helm template gitops-platform-app charts/gitops-platform-app -n gitops-prod -f envs/prod/values.yaml
```

Key values include `image.repository`, `image.tag`, optional `image.digest`, `replicaCount`, `env`, `ingress.enabled`/`ingress.host`, `resources`, and `pdb.enabled`. Environment-specific settings live under `envs/`. A populated digest selects the immutable `repository@digest` image reference.

## Argo CD

Apply the project once by hand, then apply the root app-of-apps Application:

```sh
kubectl apply -n argocd -f argocd/projects/gitops-platform.yaml
kubectl apply -n argocd -f argocd/root.yaml
```

The `root` Application watches `argocd/apps` and creates the dev and prod
Applications. The AppProject is intentionally applied separately; it is not
included in the root app directory.

Check application sync and health with:

```sh
kubectl get applications -n argocd
argocd app get gitops-platform-dev
argocd app get gitops-platform-prod
```

Normal promotion is gated by the freshness check and review of a pull request
that updates one environment's image tag and digest. It accepts only the current
application `main` commit at its published digest. Argo CD automatically syncs
the reviewed config change after merge.

For a deliberate rollback, make a separate pull request for one environment.
Change only its `image.tag` and `image.digest` fields, and include these exact
metadata lines in the PR body:

```text
Rollback-Reason: Explain the operational reason for this rollback.
Rollback-Target-Revision: <full config commit SHA from main first-parent history>
```

The rollback check requires the target revision to be on the base branch's
first-parent history and the exact immutable tag/digest pair to appear in that
same environment's values at that revision. It rejects tag-only history,
arbitrary digests, another environment's reference, unrelated changes, and
changes to the validator or workflow. Keep the normal current-application-main
freshness check for ordinary promotion PRs. Reviewers should verify the prior
deployment evidence and confirm GHCR still serves the digest. The check does
not establish that an historical image was healthy when previously deployed.
Keep the freshness status required on config `main`, require independent review
for workflow and validator changes, and grant no bypass. The CI path restriction
rejects those policy files in a marked rollback PR.

Merge a dev rollback only after the required review, then verify the Argo
Application, running digest, readiness, version response, and restart count.
Restore dev through a separate reviewed PR using the same historical-reference
check when needed. Verify dev is healthy again before preparing any prod
rollback. Keep prod unchanged during the dev acceptance test. Argo CD remains
the only workload deployment mechanism.
