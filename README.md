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

Normal promotion is gated by a trusted freshness check and review of a pull
request that updates one environment's image tag and digest. The
`pull_request_target` workflow and validator run from the PR base commit; PR
files are fetched as Git objects and read as data only. No PR workflow, script,
test, hook, package manager or binary is executed by that privileged workflow.
It accepts only the current application `main` commit and verifies that the
proposed digest exactly matches the manifest digest currently resolved by an
anonymous, read-only HTTPS request to the approved public package
`ghcr.io/swapnajxd/gitops-platform-app`. The chart default and any environment
repository override must match that repository. Missing tags, registry errors,
malformed manifests or digest mismatches fail validation. No registry
credentials or extra runtime dependencies are used. Argo CD automatically
syncs the reviewed config change after merge.

The workflow publishes the `gitops/promotion-policy` commit status against the
exact PR head SHA. It sets `pending` before validation and writes `success` only
when both status setup and validation succeeded; a failed or skipped validation
is reported as `failure`. PR `opened`, `synchronize`, `reopened`, `edited` and
`ready_for_review` events cause revalidation. The validation job has
`contents: read`; only the status-reporting jobs have `statuses: write`. All
checkouts use pinned actions and disable persisted credentials.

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

### Trusted validation bootstrap and repository settings

The first installation of this trusted workflow cannot validate itself: GitHub
uses the currently protected base workflow until the bootstrap PR is merged.
Make the bootstrap PR policy-only. Manually inspect the complete workflow,
validator, status reporter and test diff against the trusted base; do not treat
the old PR-controlled workflow result as evidence. Merge only through the
existing protected PR process. After it lands, configure `main` to require the
`gitops/promotion-policy` commit status, select GitHub Actions as its expected
source if that option is available, disallow bypasses and direct pushes, and
retain required human review for policy changes. Require review of the latest
push and dismiss stale approvals. Do not enable write tokens for fork PRs.

Later policy changes must be isolated to the allowlisted policy files and carry
exactly one `Policy-Change: yes` PR-body line. The trusted validator checks
scope only for these changes; it does not claim to validate new policy
semantics. Manually inspect and review such PRs under the repository's protected
review rules before merging. Do not combine policy changes with environment
image updates or rollback metadata.

**Status-source limitation:** GitHub can require the `gitops/promotion-policy`
context and identify the GitHub Actions app as its source, but that does not
identify this particular workflow. A PR-controlled workflow that can obtain a
token with `statuses: write` could publish the same context against the head
SHA. Fork PR tokens are read-only unless write tokens are explicitly enabled;
same-repository workflows may request permissions in their workflow file.
Therefore protect `main`, keep fork write tokens disabled, treat repository
writers who can run write-enabled workflows as trusted, and review workflow
changes carefully. This status mechanism does not provide isolation against a
malicious repository writer; stronger source isolation would require a separate
trusted GitHub App or equivalent integration, which is not part of this setup.

For ordinary promotions, recheck the application `main` SHA and digest
immediately before manually merging. If it advanced after the latest trusted
check, stop and refresh the promotion. This is best-effort operational
revalidation, not an atomic cross-repository merge-time guarantee. Preserve
manual PR merges; Argo CD remains the only deployment mechanism.

Merge a dev rollback only after the required review, then verify the Argo
Application, running digest, readiness, version response, and restart count.
Restore dev through a separate reviewed PR using the same historical-reference
check when needed. Verify dev is healthy again before preparing any prod
rollback. Keep prod unchanged during the dev acceptance test. Argo CD remains
the only workload deployment mechanism.
