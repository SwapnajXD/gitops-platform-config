# Screenshot evidence

Seven actual captures were visually reviewed during final closeout. No visible credentials, tokens, private URLs/IPs, email addresses or unrelated infrastructure were found. Browser chrome is absent. GitHub images retain the project's public repository/account identity; DeployLab shows project pod names, release SHAs and a request ID. No PNG text/EXIF metadata chunks were present. Files were renamed consistently; pixels were not altered.

The captures are historical evidence from the temporary Hermes acceptance deployment. The operator verified retirement on 2026-12-13; the images remain valid historical project evidence and do not show currently running workloads. The Grafana project dashboard was intentionally retained for interview demonstrations; fresh live telemetry requires redeployment and monitoring restoration. No image has been changed or removed by the lifecycle documentation revision.

## Available captures

| Image | Purpose and actual screen | README placement |
|---|---|---|
| [github-actions-pipeline.png](github-actions-pipeline.png) | Successful app CI run #23 for release B commit `9a2068e`: test → image → publish → promote, with test summary. Displayed CI duration is not commit-to-ready time. | CI/CD section |
| [trusted-promotion-policy.png](trusted-promotion-policy.png) | Config PR #27 merged at `5018b5e`, with four passing checks including `gitops/promotion-policy`. The sidebar shows no reviews, consistent with the solo-maintainer governance limitation. | Linked from environment/deployment section |
| [gitops-dev.png](gitops-dev.png) | GitOps homepage with environment `dev`, release B full SHA, version and build time. | Linked from environment/deployment section |
| [gitops-prod.png](gitops-prod.png) | Production capture supplied by the operator: homepage version and release A full SHA. The page itself does not display the environment label. | Linked from environment/deployment section |
| [deploylab-dev.png](deploylab-dev.png) | DeployLab runtime page with `dev`, source SHA, healthy/ready probes and experiments disabled. | Linked from DeployLab section |
| [deploylab-prod.png](deploylab-prod.png) | DeployLab runtime page with `prod`, same source SHA, ready probes, disabled experiments and an HTTP 200 response. A single capture does not establish continuous availability or both replicas. | DeployLab section |
| [grafana-gitops-overview.png](grafana-gitops-overview.png) | Imported dashboard crop: GitOps dev/prod scrape availability, request rate, 5xx ratio, P95 and Argo sync; DeployLab **development** availability/rate/5xx/P95/process memory. Some panels are idle or empty. It is not a production DeployLab dashboard capture. | Observability section |

Only three images are embedded in the main README to keep it readable. Other captures are linked above and from their relevant sections. Accepted image digests, replica counts, target/rule counts, production dashboard import and fresh Loki delivery remain backed by the [acceptance record](../acceptance.md); these screenshots do not independently prove every accepted behavior.

## Unavailable optional captures

No files were supplied for the following recommended screens. Names below are capture targets only, not links or required implementation work:

| Recommended filename | Purpose and exact screen |
|---|---|
| `argocd-overview.png` | Argo Applications overview filtered to the six project Applications, with Synced/Healthy status |
| `grafana-deploylab-prod.png` | Saved production DeployLab dashboard with environment/time range, availability, rate, 5xx, P95 and process memory |
| `loki-structured-logs.png` | Grafana Explore/Loki recent production query showing both DeployLab production pods and expanded parsed JSON |
| `rollback-evidence.png` | Actual historical GitHub PR #15 merged timeline/files and rollback target; PR #13/#16 history provides promotion/restoration context |

No placeholder or recreated historical evidence is included. Use [existing rollback PR history](../acceptance.md#rollback-evidence) when historical images are unavailable. Do not trigger another rollback for documentation. Missing optional captures do not reopen accepted functionality or block the documentation commits.
