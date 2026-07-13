# Senior DevOps / SRE Take-Home Assessment

A small account-read API surrounded by production-oriented platform controls.

## Included

- FastAPI service with PostgreSQL
- Required endpoints: `/healthz`, `/readyz`, `/metrics`, `/api/accounts/{id}`
- Docker and Docker Compose
- Helm chart with probes, rolling updates, HPA, PDB, resource controls, non-root execution and NetworkPolicy
- Terraform for ECR, Secrets Manager, SQS with DLQ and least-privilege IAM
- AWS mapping for EKS and RDS
- GitHub Actions for lint, tests, image build, Trivy scanning, Helm checks and Terraform validation
- Prometheus metrics and request IDs
- `DECISIONS.md` covering trade-offs and omitted work

## Architecture

```text
Client -> Kubernetes Service -> Account Service (2+ pods) -> PostgreSQL/RDS
                                      |
                                      +-> SQS standard queue -> DLQ

Secrets Manager -> External Secrets/IRSA -> Kubernetes Secret
```

Docker Compose is the local substitute for RDS. The Helm chart targets EKS. Terraform is authored for validation only; no paid cloud deployment is required.

## Run locally

Prerequisite: Docker Desktop.

```bash
docker compose up --build
```

Test in another terminal:

```bash
curl http://localhost:8080/healthz
curl http://localhost:8080/readyz
curl http://localhost:8080/api/accounts/1
curl http://localhost:8080/metrics
```

Swagger UI:

```text
http://localhost:8080/docs
```

Stop:

```bash
docker compose down -v
```

## Validate locally

```bash
python -m pip install -r requirements-dev.txt
ruff check app tests
pytest -q

docker build -t account-service:local .

helm lint helm/account-service
helm template account-service helm/account-service

terraform -chdir=terraform fmt
terraform -chdir=terraform init -backend=false
terraform -chdir=terraform validate
```

A real `terraform plan` may require AWS credentials because providers can call AWS APIs. The assessment does not require `apply`.

## Endpoint behaviour

| Endpoint | Behaviour |
|---|---|
| `GET /healthz` | Liveness only; confirms the process is alive |
| `GET /readyz` | Returns 503 while draining or when PostgreSQL is unreachable |
| `GET /metrics` | Prometheus exposition format |
| `GET /api/accounts/{id}` | Reads one row from PostgreSQL; returns 404 or 503 appropriately |

## AWS production mapping

- **EKS:** the Helm workload runs on a centrally managed cluster.
- **ECR:** immutable repository with scan-on-push.
- **RDS PostgreSQL:** private subnets, encryption, Multi-AZ, backups and deletion protection.
- **Secrets Manager:** stores database credentials; retrieved with External Secrets and IRSA.
- **SQS:** standard queue with a DLQ and bounded retries.
- **IAM:** workload receives only secret-read and queue-send permissions.

## Deployment and rollback

The image should be built once, scanned, and published with the Git commit SHA. Promotion changes only the immutable image digest/tag. Kubernetes rolls out with `maxUnavailable: 0`; readiness prevents traffic until PostgreSQL is reachable.

Rollback is a Helm rollback or Git revert to the last known image digest. Database changes should use expand/migrate/contract and run as a separate migration job.

## Intentional limitations

- EKS is not provisioned because a platform-owned cluster is the usual organisational boundary.
- The app creates its tiny local schema automatically; production would use Alembic or Flyway.
- TLS ingress, WAF, cert-manager, External Secrets and Prometheus Operator are platform dependencies, documented rather than installed.
- Terraform does not apply infrastructure.
