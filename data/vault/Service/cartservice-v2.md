---
type: Service
labels:
  - Entity
id: cartservice-v2
name: cartservice-v2
tier: p1
repo: example/cartservice-v2
summary: "Shadow-traffic cart cache service evaluating alternative expiration settings."
READS:
  - "[[Config/cart-ttl-v2]]"
---
Reads `cart-ttl-v2` to benchmark short-lived cart entries in shadow traffic.

Synthetic data for RelatePack.
