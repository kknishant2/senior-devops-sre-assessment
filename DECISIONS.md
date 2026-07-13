# Decisions and Trade-offs

## Dominant constraint

The dominant constraint is the assessment time box. I prioritised one narrow service implemented correctly across application, container, Kubernetes, infrastructure, CI/CD, observability and security. I consciously avoided building a large application or a complete cloud platform.

## Reliability

`/healthz` checks only process liveness. It does not check PostgreSQL because restarting healthy processes during a database outage causes restart storms.

`/readyz` returns 503 when PostgreSQL is unavailable or the pod is draining. This removes the pod from service without killing it. The Deployment uses two replicas, zero unavailable pods during rolling updates, a PodDisruptionBudget, startup/liveness/readiness probes and an HPA.

A suitable initial SLO is 99.9% successful account reads over 28 days, with p95 latency below 250 ms. Alerts should use error-budget burn rates rather than CPU alone.

## PostgreSQL

Locally, PostgreSQL runs in Docker. In AWS, the mapping is private encrypted RDS PostgreSQL with Multi-AZ, automated backups, deletion protection and Performance Insights.

The demo uses short-lived connections for clarity. Production should use a bounded pool or RDS Proxy, with strict connection and query timeouts. Schema changes should run separately and follow expand/migrate/contract so old and new application versions remain compatible during rollout.

## Messaging

SQS standard queues are selected because durable at-least-once delivery and elasticity matter more than strict ordering.

Consumers must be idempotent. Every event carries a stable event ID; the consumer records processed IDs or performs an idempotent upsert in the same transaction as the business change.

Failed messages retry through visibility timeout and backoff. After five receives they enter the DLQ. DLQ depth and oldest-message age should alert the owning team. Redrive is manual after the poison-message cause is understood.

For future write endpoints, the service should use the transactional outbox pattern: write the business record and outbox event in one PostgreSQL transaction, then publish asynchronously. This avoids a database-success/message-loss dual-write failure.

## Container and supply chain

The image runs with a fixed non-root UID. Kubernetes disables privilege escalation, drops all Linux capabilities, applies the runtime-default seccomp profile and uses a read-only root filesystem.

Dependencies are pinned. CI builds the final image and Trivy blocks high or critical vulnerabilities with available fixes. Production improvements would include an SBOM, Cosign signatures, admission-policy enforcement and scheduled base-image refreshes.

## Secrets and identity

No production credential is committed to Git or Helm values. Terraform stores generated database credentials in Secrets Manager.

On EKS, the service account should use IRSA and receive only `secretsmanager:GetSecretValue` for its own secret and `sqs:SendMessage` for its own queue. External Secrets Operator can materialise the value into a Kubernetes Secret. Rotation should be tested with a rolling restart or dual-credential method.

## Network security

The service is `ClusterIP` only. NetworkPolicy restricts selected pods to HTTP ingress, DNS, and PostgreSQL egress. In AWS, RDS belongs in private subnets and should allow port 5432 only from the EKS workload security group.

Public traffic should terminate TLS at an ALB, with WAF and authentication where required.

## CI/CD

Pull requests run linting, tests, image build and vulnerability scan, Helm lint/render and Terraform validation. Main should publish the exact tested image using an immutable Git SHA or digest.

Cloud authentication should use GitHub OIDC rather than long-lived keys. Production deploys require protected environments and approval. Rollback is a Git revert or Helm rollback.

I intentionally do not run `terraform apply` in this assessment.

## Observability

The service exposes Prometheus counters and latency histograms, health endpoints and request IDs. Logs go to stdout and must exclude credentials, balances and unnecessary customer data.

Operational dashboards should combine request rate, error ratio, latency, readiness failures, PostgreSQL saturation, queue age and DLQ depth. OpenTelemetry tracing is a reasonable next step when more services are introduced.

## Deliberately omitted

- Full EKS creation: normally owned by a shared platform module.
- Service mesh: unjustified for one service.
- In-cluster production PostgreSQL: RDS is safer for a regulated workload.
- Complex business logic: the task evaluates platform engineering.
- Automatic DLQ redrive: unsafe before understanding poison messages.
- Full migration tooling: documented as the immediate next production step.

These omissions are intentional and make the remaining risks explicit.
