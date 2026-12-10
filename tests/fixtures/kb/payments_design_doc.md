# Payments Service Design Document

Status: approved. Owner: Platform Payments team.

## Goals and non-goals

The service processes card payments and refunds for the Orders platform. Goals: exactly-once payment capture, an audit trail for every state change, and independent scaling from the order service. Non-goals: fraud scoring and multi-currency settlement, which are handled by other teams.

## Architecture

The service is a stateless Go application running on Kubernetes behind an internal gateway. State is stored in PostgreSQL 15 with one primary and two read replicas. State changes are published to the Kafka topic `payments.events`, which has 6 partitions keyed by payment id.

## Reliability targets

The availability SLO is 99.9% per month. The p99 latency target for the capture endpoint is 300 ms. The system is sized for a peak load of 2,000 transactions per second.

## Failure handling

Calls to the card processor are wrapped in a circuit breaker. The breaker opens after 5 consecutive failures and stays open for 30 seconds before a half-open probe. Failed captures are retried by a background worker up to 3 times.

## Data retention

Invoices and payment records are kept for 7 years to meet accounting rules. Application logs are kept for 90 days. Card numbers are never stored; only processor tokens are persisted.

## Security

Data at rest is encrypted with AES-256 and all traffic uses TLS 1.3. Personally identifiable information is tokenized before it reaches the event stream. Secrets are loaded from the cluster secret manager and rotated every 90 days.

## Decision record: Kafka over RabbitMQ

We chose Kafka because consumers need to replay history for audits and because partitioned ordering by payment id removes the need for distributed locks. RabbitMQ was rejected because replay requires extra plugins and ordering guarantees are weaker across consumers.
