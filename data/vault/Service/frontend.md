---
type: Service
labels:
  - Entity
id: frontend
name: frontend
tier: p0
repo: example/frontend
summary: "Serves the storefront HTTP interface and routes user requests."
DEPENDS_ON:
  - "[[Service/checkoutservice]]"
  - protocol: "grpc"
    valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/cartservice]]"
  - protocol: "grpc"
    valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/shippingservice]]"
  - protocol: "grpc"
    valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/adservice]]"
  - protocol: "grpc"
    valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/productcatalogservice]]"
  - protocol: "grpc"
    valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/currencyservice]]"
---
Storefront HTTP gateway routing customer traffic to core commerce microservices over gRPC.

Synthetic data for RelatePack.
