---
type: Service
labels:
  - Entity
id: adservice
name: adservice
tier: p2
repo: example/adservice
summary: "Serves contextual product advertisements for storefront pages."
DEPENDS_ON:
  - protocol: "grpc"
    valid_from: "2026-01-15T00:00:00Z"
    valid_to: "2026-09-01T00:00:00Z"
    target: "[[Service/productcatalogservice]]"
READS:
  - "[[Config/ad-timeout]]"
  - "[[Config/ad-batch-size]]"
---
Reads `ad-timeout` and `ad-batch-size` for advertisement ranking.

Synthetic data for RelatePack.
