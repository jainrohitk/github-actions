# Python DevSecOps reference project

A sample Python API showing how code moves from testing to secure deployment.
**This is a learning/reference project, not a production-ready trading system.**

## What the application does

Calculates an annual-coupon bond's price from its face value, coupon rate,
yield and maturity. Uses Decimal arithmetic with half-even rounding.

| Endpoint | Purpose |
| --- | --- |
| `POST /api/v1/bonds/price` | Calculate a bond price in USD |
| `GET /health/live` | Check that the process is alive |
| `GET /health/ready` | Check readiness |
| `GET /metrics` | Expose Prometheus metrics |

Example input:

```json
{"face_value": 1000, "coupon_rate": 5, "yield_rate": 5, "years": 10}
```

Returns price `"1000.00"`, currency `"USD"` and a request ID.
Rates are percentages. The sample has no database or authentication.

## Pipeline at a glance

```text
Code push / PR
  -> Dependency lock
  -> Lint + types + tests + security + infrastructure checks
  -> SonarQube quality gate
  -> Python packages + Docker image + container scan + API/DAST tests
  -> Aggregate gate
  -> Publish signed image to GHCR (main pushes only)
  -> Verify release -> dev -> QA -> UAT -> staging -> production
```

Some jobs run in parallel. Every applicable gate must pass before publication.
The same immutable image digest is promoted without rebuilding.

| Check | Tool / rule |
| --- | --- |
| Formatting and code quality | Ruff, mypy |
| Tests | pytest on Python 3.12/3.13; branch-aware coverage >=90% |
| Sonar quality | SonarQube server-side gate; configuration required |
| Code, dependencies and secrets | Bandit, pip-audit, Gitleaks |
| Infrastructure and container security | Trivy; block HIGH/CRITICAL findings |
| Dynamic API security | OWASP ZAP; block medium/high alerts |
| Supply chain | CycloneDX SBOM, Cosign signatures, GitHub provenance |

## Key technologies

- **uv:** manages Python versions, dependencies, virtual environments and tools.
- **Flask:** implements the API; **Gunicorn:** serves it inside the Linux container.
- **Docker / GHCR:** package and store the application image.
- **Helm / Kubernetes:** deploy with rolling, blue-green or canary strategies.
- **Vault:** exchanges GitHub OIDC identity for deployment credentials.
- **Prometheus / Grafana:** metrics, dashboards and alerts.
- **Alloy / Loki / Tempo:** log collection, log storage and tracing.

Deployment failures restore the previous Helm revision. Canary promotion requires
at least 100 pricing requests in five minutes, <=1% 5xx errors and p95 <=500ms.
Approvals must be configured in GitHub environments.

## Where to look

| Path | Contents |
| --- | --- |
| [src/fixed_income](src/fixed_income) | API, validation and pricing logic |
| [tests](tests) | Python tests and mocked deployment regressions |
| [pyproject.toml](pyproject.toml) | Dependencies and quality-tool settings |
| [.github/workflows/ci.yml](.github/workflows/ci.yml) | CI checks, packaging and publication |
| [.github/workflows/cd.yml](.github/workflows/cd.yml) | Verified five-environment promotion |
| [.github/workflows/deploy.yml](.github/workflows/deploy.yml) | Reusable environment deployment |
| [Dockerfile](Dockerfile) | Non-root, multi-stage container |
| [deploy](deploy) | Helm, platform policies and observability configuration |
| [scripts](scripts) | Deployment, release validation and security gates |

## Run just the application

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then:

```powershell
uv sync --python 3.12
uv run flask --app fixed_income.app:create_app run --host 127.0.0.1 --port 8080
```

Run tests with `uv run pytest`. No Kubernetes, Vault or SonarQube is needed
for local application use. Flask's development server is not for production.

## Current status and limitations

- **Verified:** static linting, workflow checks, core logic checks, nine mocked
  deployment cases, 30 Helm variants, five platform overlays, IaC and secret scans.
- **Not yet verified:** full Python tests/coverage/builds (PyPI download TLS
  failures), Docker runtime/DAST (Docker unavailable), and live external integrations.
- **Dependency lock:** `uv.lock` is not committed yet. CI bootstraps one shared
  lock per run; download and commit it for reproducibility across runs.
- **Full CI/CD needs:** SonarQube, GHCR permissions, Kubernetes, Vault,
  environment approvals and monitoring configuration.
- **Security exception:** one approved routing-RBAC exception in
  [.trivyignore.yaml](.trivyignore.yaml), expiring 2027-02-28; administrator-managed
  NetworkPolicies and a routing admission policy are required safeguards.

For installation, credentials, quality-gate policy and recovery procedures,
see [the detailed setup guide](SETUP.md).
