# GitOps Deploy Platform config

This chart deploys the GitOps Deploy Platform HTTP app with a ClusterIP service, health probes, resource limits, and optional Traefik ingress and disruption budget.

Render an environment locally:

```sh
helm template gitops-platform-app charts/gitops-platform-app -n gitops-dev -f envs/dev/values.yaml
helm template gitops-platform-app charts/gitops-platform-app -n gitops-prod -f envs/prod/values.yaml
```

Key values include `image.repository` and required `image.tag`, `replicaCount`, `env`, `ingress.enabled`/`ingress.host`, `resources`, and `pdb.enabled`. Environment-specific settings live under `envs/`. The `sha-0000000` image tags are placeholders; CI will update `image.tag` in a later step.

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

Production promotion is gated by review and merge of a pull request that updates
`envs/prod/values.yaml`; Argo CD automatically syncs that change after merge.
The `image.tag` value in `envs/*/values.yaml` is the deployment trigger. To roll
back, use `git revert` on the commit that changed the environment values, then
merge the revert through the usual pull request workflow. Argo CD will reconcile
the reverted value.
