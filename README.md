# GitOps Deploy Platform config

This chart deploys the GitOps Deploy Platform HTTP app with a ClusterIP service, health probes, resource limits, and optional Traefik ingress and disruption budget.

Render an environment locally:

```sh
helm template gitops-platform-app charts/gitops-platform-app -n gitops-dev -f envs/dev/values.yaml
helm template gitops-platform-app charts/gitops-platform-app -n gitops-prod -f envs/prod/values.yaml
```

Key values include `image.repository` and required `image.tag`, `replicaCount`, `env`, `ingress.enabled`/`ingress.host`, `resources`, and `pdb.enabled`. Environment-specific settings live under `envs/`. The `sha-0000000` image tags are placeholders; CI will update `image.tag` in a later step.
