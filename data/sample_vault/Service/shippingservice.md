---
type: Service
labels:
  - Entity
id: shippingservice
name: shippingservice
tier: p1
repo: example/shippingservice
summary: Estimates shipping rates and dispatches fulfillment labels.
READS:
  - "[[Config/shipping-timeout]]"
---
Reads `shipping-timeout` for carrier quote RPC deadlines.

Synthetic data for RelatePack.
