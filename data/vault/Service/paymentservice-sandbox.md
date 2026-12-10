---
type: Service
labels:
  - Entity
id: paymentservice-sandbox
name: paymentservice-sandbox
tier: p2
repo: example/paymentservice-sandbox
summary: "Isolated sandbox payment service used for processor replay testing."
READS:
  - "[[Config/retry-budget-sandbox]]"
---
Reads `retry-budget-sandbox` for synthetic processor fault-injection runs.

Synthetic data for RelatePack.
