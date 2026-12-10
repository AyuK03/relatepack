---
type: Service
labels:
  - Entity
id: paymentservice
name: paymentservice
tier: p0
repo: example/paymentservice
summary: "Processes card authorizations and returns transaction confirmations."
READS:
  - "[[Config/retry-budget]]"
  - "[[Config/tls-cert-expiry]]"
  - "[[Config/gateway-timeout]]"
---
Reads `retry-budget`, `tls-cert-expiry`, and `gateway-timeout` for payment processor calls.

Synthetic data for RelatePack.
