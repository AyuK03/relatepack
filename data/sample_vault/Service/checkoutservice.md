---
type: Service
labels:
  - Entity
id: checkoutservice
name: checkoutservice
tier: p0
repo: example/checkoutservice
summary: Orchestrates cart retrieval, payment, and shipping during checkout.
DEPENDS_ON:
  - protocol: grpc
    valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/cartservice]]"
  - protocol: grpc
    valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/paymentservice]]"
  - protocol: grpc
    valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/shippingservice]]"
---
Coordinates order checkout across `cartservice`, `paymentservice`, and `shippingservice` over gRPC.

Synthetic data for RelatePack.
