---
type: Service
labels:
  - Entity
id: paymentservice
name: paymentservice
tier: p0
repo: example/paymentservice
summary: Processes card authorizations and returns transaction confirmations.
READS:
  - "[[Config/retry-budget]]"
---
Reads `retry-budget` to bound upstream gateway retry attempts.

Synthetic data for RelatePack.
