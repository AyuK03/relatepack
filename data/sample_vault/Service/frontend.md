---
type: Service
labels:
  - Entity
id: frontend
name: frontend
tier: p0
repo: example/frontend
summary: Serves the storefront HTTP interface and routes user requests.
DEPENDS_ON:
  - "[[Service/checkoutservice]]"
  - protocol: grpc
    valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/cartservice]]"
  - protocol: grpc
    valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/shippingservice]]"
  - protocol: grpc
    valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/adservice]]"
---
Storefront gateway that renders pages and routes requests to `checkoutservice`, `cartservice`, `shippingservice`, and `adservice`.

Synthetic data for RelatePack.
