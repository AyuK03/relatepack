---
type: Service
labels:
  - Entity
id: checkoutservice
name: checkoutservice
tier: p0
repo: example/checkoutservice
summary: "Orchestrates cart retrieval, pricing, payment, and shipping during checkout."
DEPENDS_ON:
  - protocol: "grpc"
    valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/cartservice]]"
  - protocol: "grpc"
    valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/paymentservice]]"
  - protocol: "grpc"
    valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/shippingservice]]"
  - protocol: "grpc"
    valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/productcatalogservice]]"
  - protocol: "grpc"
    valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/currencyservice]]"
---
Coordinates multi-step checkout transactions across cart, catalog, currency, payment, and shipping.

Synthetic data for RelatePack.
