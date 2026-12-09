---
type: Service
labels:
  - Entity
id: checkout-api
name: checkout-api
tier: p0
repo: org/checkout-api
summary: Handles payment checkout requests.
DEPENDS_ON:
  - protocol: http
    target: "[[Service/session-cache]]"
---
Checkout API depends on `session-cache`.
