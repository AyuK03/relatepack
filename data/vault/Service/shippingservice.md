---
type: Service
labels:
  - Entity
id: shippingservice
name: shippingservice
tier: p1
repo: example/shippingservice
summary: "Estimates shipping rates and dispatches fulfillment labels."
DEPENDS_ON:
  - protocol: "grpc"
    valid_from: "2026-01-15T00:00:00Z"
    valid_to: "2026-09-01T00:00:00Z"
    target: "[[Service/currencyservice]]"
READS:
  - "[[Config/shipping-timeout]]"
  - "[[Config/carrier-rate-ttl]]"
---
Reads `shipping-timeout` and `carrier-rate-ttl` for carrier rate quotes.

Synthetic data for RelatePack.
