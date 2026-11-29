# Detailed setup and operations guide

A sample annual-coupon bond pricing API with GitHub Actions CI/CD, GHCR artifacts,
SonarQube, Vault and hardened Kubernetes delivery. This replaces the previous
nginx/Node sample. No cloud infrastructure is provisioned and no live deployment
has been performed.

<details>
<summary><strong>Application</strong></summary>

- Python 3.12/3.13, Flask, Gunicorn, decimal cash-flow pricing.
- `POST /api/v1/bonds/price`: discounts annual coupons and principal; returns a
  two-decimal USD price and a server-generated request ID.
- `GET /health/live`, `GET /health/ready`, `GET /metrics`.
- Validated finite inputs, bounded rates/maturity/notional, 16 KiB request limit,
  explicit JSON errors, security headers and no caching.
- Structured request/error logs; pricing spans exported over OTLP/HTTP when
  `OTEL_EXPORTER_OTLP_ENDPOINT` is set.

This is an intentionally unauthenticated educational pricing calculator, not a
trading system. It has no persistence, customer data or external dependencies.
Before production use, add business authentication/authorization, audit retention,
approved financial conventions and load/capacity testing. The readiness probe is
intentionally simple because pricing has no downstream dependencies.

### Run locally

Install Python 3.12+ and [uv](https://docs.astral.sh/uv/getting-started/installation/).
From PowerShell:

```powershell
uv sync --python 3.12
uv run flask --app fixed_income.app:create_app run --host 127.0.0.1 --port 8080
```

In another terminal:

```powershell
$body = @{ face_value = 1000; coupon_rate = 5; yield_rate = 5; years = 10 } | ConvertTo-Json
Invoke-RestMethod -Uri http://127.0.0.1:8080/api/v1/bonds/price -Method Post -ContentType application/json -Body $body
```

Expected price: `"1000.00"`. Rates are percentages; years must be an integer from
1 to 100. Face value is 0.01 through 1,000,000,000; coupon/yield are 0 through
100. Numeric strings are also accepted. Negative yields and fractional coupon
periods are deliberately outside this sample's scope.
Final prices use Decimal's half-even rounding.

### Local quality checks

```powershell
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen mypy
uv run --frozen pytest --junitxml=reports\junit.xml
uv run --frozen bandit -r src scripts -c pyproject.toml
uv export --frozen --all-groups --no-emit-project --no-hashes -o reports\requirements.txt
uv run --frozen pip-audit --disable-pip --no-deps -r reports\requirements.txt
uv build --no-build-isolation
```

`uv sync` must succeed before frozen commands. Gunicorn is installed only on
Linux; use Flask's development server on Windows, never for production.

### Dependency-lock bootstrap

The authoring environment can reach PyPI's index but not its package download
host due to TLS handshake failures. Official PyPI was retained by request; no
mirror or disabled TLS validation was introduced. Consequently, **`uv.lock` is
not committed yet** and the full dependency-based suite has not run locally.

The `dependency-lock` CI job resolves once using official PyPI, publishes
`uv.lock`, and every dependency-consuming job downloads that same lock and uses
`--frozen`. Download the first run's `dependency-lock` artifact and commit
`uv.lock`, or generate it locally with `uv lock --python 3.12`. Once committed,
CI runs `uv lock --check` and rejects a stale lock. Until then, dependency
selection is consistent within a run, but not reproducible across runs.

### Container

```powershell
uv lock --python 3.12
docker build -t fixed-income:local .
docker run --rm -p 127.0.0.1:8080:8080 --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges fixed-income:local
```

The multi-stage Dockerfile uses digest-pinned official Python and uv images,
installs frozen runtime dependencies, runs as UID 10001, and has a health check.
One Gunicorn worker with four threads keeps in-process Prometheus counters
accurate; scale Kubernetes replicas rather than increasing workers without
configuring Prometheus multiprocess collection.

</details>

<details>
<summary><strong>CI stages and blocking gates</strong></summary>

See [.github/workflows/ci.yml](.github/workflows/ci.yml).

| Stage | Implementation | Gate |
| --- | --- | --- |
| Dependency resolution | uv, one shared lock artifact | Frozen resolution; committed lock must be current |
| Code quality | Ruff lint/format, strict mypy | Any violation fails |
| Unit and API tests | pytest on Python 3.12 and 3.13 | Every test passes; branch-aware coverage **>=90%** |
| SAST | Bandit on application and delivery Python | Any unsuppressed finding fails |
| Dependency security | pip-audit on runtime and development lock | Any known vulnerability fails |
| Secret detection | Gitleaks across all fetched Git history; Trivy filesystem secrets | Any detected secret fails; Gitleaks reports are redacted |
| IaC/compliance | Helm schema/lint/render; Trivy on Kubernetes manifests; ShellCheck; actionlint | Valid templates/workflows; no HIGH/CRITICAL findings |
| SonarQube | Self-hosted scan; waits up to 300 seconds for server gate | Missing configuration, scan failure or failed gate blocks main |
| Package | Wheel, sdist, clean-environment wheel import/pricing check, multi-stage Docker image | Build and installed-wheel check succeed |
| Container security | Trivy on the exact built tarball, CycloneDX SBOM | No HIGH/CRITICAL vulnerabilities, including unfixed findings |
| Integration/DAST | Hardened production container, API smoke, OWASP ZAP active API scan | Correct price/health; no medium/high ZAP alerts; scanner errors/incomplete reports fail |
| Aggregate gate | `ci-gate` checks every applicable job result | Failure, cancellation or unexpected skip blocks |
| Publication | GHCR commit tag, immutable digest, Cosign signature/SBOM attestation, GitHub provenance | Only successful `push` to `main`; never PR, manual or scheduled runs |

Tests cover pricing, malformed inputs, HTTP behavior, metrics, release-manifest
binding, DAST report validation and exact canary thresholds. A dependency-free
shell harness tests successful blue-green switching plus rollback after rolling,
preview, post-switch, canary-gate and first-install failures using mocked Helm.
Coverage and JUnit
reports, security reports, packages, SBOM and DAST logs are retained as artifacts.
Low/informational ZAP findings are retained for review, but do not block.

Fork and Dependabot PRs cannot access Sonar secrets, so only their Sonar job is
explicitly skipped. All other gates remain mandatory. Main always requires
Sonar before publication. No `pull_request_target` execution or write token is
used for PR code.

All third-party Actions are pinned to upstream commit SHAs. Dependency, Docker
base-image and workflow updates are managed by Dependabot. Review updates and
scanner database changes; there are no vulnerability exceptions. One approved,
file-scoped IaC routing exception is described below.
Gitleaks and ZAP scanner images are digest-pinned too; review and refresh those
digests under your organization's approved tool-image policy.

</details>

<details>
<summary><strong>Required GitHub and external configuration</strong></summary>

### GitHub repository

1. Enable Actions and GHCR publishing. Ensure GHCR grants this repository
   read/write package access; target image is `ghcr.io/<owner>/<repository>`.
2. Use `main` as the protected default branch. Require PRs, approval from
   code owners, up-to-date branches and the **`ci-gate`** check; disable
   administrator bypass, force pushes and unreviewed workflow changes.
3. Create environments **dev, qa, uat, staging, production**. Limit deployment
   branches to `main`; require QA/UAT/staging/production reviewers and prevent
   self-review. Configure production change approval and release windows.
4. Set repository variable **`SONAR_HOST_URL`** and secret **`SONAR_TOKEN`**.
   These are not checked into files. GitHub build provenance must be available
   for your repository/account; private repositories may require an eligible plan.
5. Set the following on each environment:

| Name | Kind | Purpose |
| --- | --- | --- |
| `VAULT_ADDR` | variable | HTTPS Vault address reachable from runner |
| `VAULT_ROLE` | variable | Environment-scoped GitHub JWT authentication role |
| `VAULT_KUBECONFIG_PATH` | variable | Vault KV v2 path, e.g. `secret/data/fixed-income/dev`; field `kubeconfig` |
| `VAULT_CA_CERT` | optional secret | Private CA PEM if Vault does not use a public CA |
| `RELEASE_STRATEGY` | optional variable | `rolling` (default), `blue-green`, or `canary` |
| `INGRESS_HOST` | optional variable | Real HTTPS host; enables ingress and external API smoke |
| `MONITORING_ENABLED` | optional variable | `true` after Prometheus Operator CRDs are installed |
| `TRACING_ENDPOINT` | optional variable | `http://tempo.observability.svc.cluster.local:4318` |
| `PROMETHEUS_URL` | canary variable | Runner-reachable, access-controlled Prometheus API |

Hosted Ubuntu runners need access to SonarQube, Vault, Kubernetes and monitoring
APIs. For private networks, replace `runs-on` in trusted Sonar/deployment jobs with
isolated environment-specific runners. **Do not run untrusted PR code on shared
privileged self-hosted runners.** No live credentials or resources are included.
Absent Vault configuration causes a visible deployment failure, not a successful
no-op. Approvals must be configured in GitHub; YAML cannot enforce their existence.

### SonarQube

Create project key `fixed-income-api` (or update
[sonar-project.properties](sonar-project.properties)). Same-repository PR analysis
requires a SonarQube edition that supports PR analysis. Use a scoped analysis
token and attach a quality gate with:

- New-code coverage **>=90%**, duplicated lines **<=3%**.
- Reliability, security and maintainability ratings **A**.
- New security hotspots **100% reviewed**.
- No new blocker/critical issues.

The scanner **waits for the actual server-side gate**. Those conditions must be
configured on SonarQube; the properties file cannot define server gate policy.
Confirm your chosen edition supports the intended conditions and branch/PR model.

### Vault and Kubernetes

An administrator applies the Kustomize overlays before pipeline deployment:

```powershell
kubectl apply -k deploy\platform\dev
kubectl apply -k deploy\platform\qa
kubectl apply -k deploy\platform\uat
kubectl apply -k deploy\platform\staging
kubectl apply -k deploy\platform\production
```

The overlays define restricted Pod Security namespaces, resource quotas, limits,
namespace-scoped `delivery` service accounts/RBAC, administrator-managed default-deny
NetworkPolicies and read-only Alloy log RBAC.
The delivery identity cannot create namespaces, CRDs or cluster roles. Helm
creates only application resources inside its namespace.

On Kubernetes 1.30+, the administrator must also apply:

```powershell
kubectl apply -f deploy\platform\routing-admission-policy.yaml
```

RBAC limits routing updates/deletes to named application Services/Ingresses.
Kubernetes RBAC cannot restrict CREATE by resource name, so the fail-closed
ValidatingAdmissionPolicy also limits creation to those names. Confirm the policy
has no CEL type-check warnings and test an allowed and a rejected creation using
the delivery identity before issuing its Vault credentials. Admission enforcement
has not been tested against a live cluster here.

Trivy's `KSV-0056` prohibits *any* routing writes, including those required for
Helm blue-green/canary deployment. The approved exception in
[.trivyignore.yaml](.trivyignore.yaml) applies only to the single delivery Role's
source file and expires **2027-02-28**. It does not exempt other Roles, secrets or
vulnerabilities. Platform administrators own the NetworkPolicies; delivery has
no permission to change them, and the script rejects such credentials.
Re-review the exception before expiry. A production GitOps/release controller
can further separate build credentials from routing changes.

Configure Vault's GitHub JWT authentication with issuer
`https://token.actions.githubusercontent.com`, audience `vault`, short TTLs,
and claims bound to the exact repository, protected environment and reusable
workflow identity (`job_workflow_ref`). Give each role read permission only for
its own kubeconfig path. Store a kubeconfig authenticating as that namespace's
`delivery` identity with CA validation and **short-lived, rotated credentials**.
Retrieving a KV secret does not itself create short-lived Kubernetes tokens;
credential issuance/rotation must be implemented by your platform team. No
permanent admin kubeconfig or static Vault token is used by this pipeline.

Prerequisites: Kubernetes compatible with the pinned kubectl v1.35 client
(server v1.34-v1.36, or adjust the client version to your cluster), a
NetworkPolicy-enforcing CNI, nginx
ingress for weighted canaries, DNS/TLS secrets in each namespace, and Prometheus
Operator CRDs before enabling monitoring. For private GHCR images, pre-create a
read-only pull secret and add its name to each environment's `imagePullSecrets`.
GitHub's ephemeral publication token is not a Kubernetes image-pull credential.

</details>

<details>
<summary><strong>CD, release strategies and rollback</strong></summary>

[.github/workflows/cd.yml](.github/workflows/cd.yml) starts only after successful
main-push CI. It downloads the release artifact from that exact run, verifies
repository/commit/run/digest, and validates the Cosign certificate identity and
SBOM attestation. The same immutable digest is promoted:

```text
Verified release -> dev -> QA -> UAT -> staging -> production
```

Each environment uses [.github/workflows/deploy.yml](.github/workflows/deploy.yml)
and [scripts/deploy.sh](scripts/deploy.sh). Promotions are serialized; approvals
hold downstream environments. New runs can supersede pending runs under GitHub
concurrency semantics; for strict FIFO release queues use an external release
controller rather than assuming GitHub concurrency is a queue.

- **Rolling:** update only the active slot, `maxUnavailable: 0`, one surge pod,
  readiness/startup/liveness probes, PDB and topology spreading.
- **Blue-green:** deploy the inactive color with the candidate digest, test its
  preview service, then switch the stable Service selector and test again.
  Keep the previous color for recovery.
- **Canary:** stage and test the inactive color, route 10% through nginx, observe
  five minutes, then require **>=100 pricing requests**, **5xx <=1%**, and
  **p95 <=500ms** from Prometheus before switching the stable service.
  Missing, ambiguous, non-finite or inconsistent telemetry fails closed.
  Supply real traffic or controlled external load; no traffic means rollback.
- First installation has no previous color, so it bootstraps the blue slot
  using rolling installation regardless of the requested strategy.
- Helm uses atomic upgrades and waits. Any preview test, canary gate, final
  smoke or external TLS/API failure restores the **pre-deployment revision**,
  not the intermediate staging revision. A failed first install is removed.
- No cross-environment rollback is automatic: a production failure restores
  production and stops promotion; already successful lower environments remain.

Platform administrators can recover manually:

```powershell
helm history fixed-income -n production
helm rollback fixed-income <known-good-revision> -n production --wait --timeout 5m
```

Record the incident, image digest, approvals and known-good revision. Fix pending
or failed Helm states before retrying; the script refuses to overwrite them.

</details>

<details>
<summary><strong>Observability</strong></summary>

[deploy/observability](deploy/observability) contains values for upstream
Prometheus/Grafana, Loki, Alloy and Tempo Helm charts plus a Grafana dashboard
and monitoring NetworkPolicy. The application chart defines ServiceMonitors and
alerts for availability, >1% pricing errors and >500ms p95 pricing latency.

Before applying, create namespace `observability`, an approved storage class,
the `grafana-admin` secret (`admin-user`, `admin-password`) and
`alertmanager-routing` secret (`alertmanager.yaml`) using your secret-management
process. Configure that Alertmanager secret with your real on-call receivers;
no dummy webhook, password or success-shaped notification is provided.

```powershell
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo add grafana https://grafana.github.io/helm-charts
helm repo update
helm upgrade --install monitoring prometheus-community/kube-prometheus-stack -n observability -f deploy\observability\monitoring-values.yaml
helm upgrade --install loki grafana/loki -n observability -f deploy\observability\loki-values.yaml
helm upgrade --install tempo grafana/tempo -n observability -f deploy\observability\tempo-values.yaml
helm upgrade --install alloy grafana/alloy -n observability -f deploy\observability\alloy-values.yaml
kubectl apply -f deploy\observability\dashboard.yaml
kubectl apply -f deploy\observability\network-policy.yaml
```

Select and pin organizationally approved **chart versions** with `--version`
before provisioning; upstream charts are external dependencies, not vendored or
installed by CI. Verify their values against those versions. Loki/Tempo here are
single-instance reference deployments; production needs HA, durable encrypted
object storage, retention/backup policy, capacity testing and tenant/auth controls.
They are not exposed publicly. Access Grafana/Prometheus with authenticated
platform access or port-forwarding; restrict any runner-facing Prometheus gateway.

Alloy collects Kubernetes pod logs using per-environment read-only Roles, not a
Docker socket or cluster-admin role. Use Grafana Loki queries such as
`{namespace="dev"} | json`; request records include a request ID and a pricing
trace ID for Tempo correlation. Test alert delivery and OTLP reception after
provisioning; configuration files alone do not demonstrate working monitoring.

</details>

<details>
<summary><strong>Job-description coverage</strong></summary>

| Requested capability | Reference implementation |
| --- | --- |
| Build, test, package, scan, deploy | Complete staged GitHub Actions workflow |
| Dev/QA/UAT/staging/production | Ordered environment promotion with approvals |
| Docker/Kubernetes/cloud-native | Multi-stage image, GHCR, hardened Helm chart |
| Infrastructure as Code | Kustomize namespace/governance/RBAC; Helm application resources |
| Rolling/blue-green/canary/rollback | Two-color deployment and metric-based gates |
| Quality/security/compliance | Ruff, mypy, coverage, Sonar, Bandit, pip-audit, Gitleaks, Trivy, ZAP |
| Secrets/least privilege | Vault OIDC, scoped RBAC, read-only root filesystem, restricted namespaces |
| Artifact/release governance | Wheels/sdist, SBOM, digest promotion, Cosign, provenance, protected branches/environments |
| Logs/metrics/traces/dashboards/alerts | JSON logs, Prometheus, Grafana, Alloy, Loki, OTLP/Tempo, PrometheusRule |
| Operational automation/troubleshooting | Python gates, Bash promotion, health probes, rollout diagnostics and recovery commands |
| Team onboarding/mentoring | Executable sample, setup instructions, policies and runbook in this README |

GitHub Actions and GHCR were selected explicitly. TeamCity/Bamboo, Artifactory/
Nexus and Bitbucket in the JD are alternative enterprise products, not additional
live integrations in this reference. The gate commands can be reused by those
CI systems; registry changes require consistent publication, verification and
pull-credential updates. Basic Java is a language skill, not a dependency of this
Python sample.

</details>

<details>
<summary><strong>Verification status</strong></summary>

Verified locally: Ruff lint/format, ShellCheck (including workflow commands),
actionlint, pricing/release/security boundary checks, consistent canary query
timestamps, nine mocked rollout/rollback/authorization cases, 30 Helm variants,
five Kustomize overlays, Trivy IaC security with the approved scoped exception,
and filesystem secret scanning.

Not executed here: full pytest/coverage, mypy, Bandit, pip-audit and package
builds because official PyPI downloads fail TLS; container builds/runtime/ZAP
because Docker is unavailable. SonarQube quality-gate execution, signed registry
publication, Vault exchange, live Kubernetes/admission enforcement and monitoring
require configured external services. The supplied workflow performs these
checks; this reference is not a claim that those live integrations already passed.

</details>