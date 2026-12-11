---
type: Service
labels:
  - Entity
id: cartservice-v2
name: cartservice-v2
tier: p1
repo: example/cartservice-v2
summary: Next-generation cart cache service running in shadow mode.
READS:
  - "[[Config/cart-ttl-v2]]"
---
Reads `cart-ttl-v2` to test shorter shopping cart cache lifetimes in shadow traffic.

Synthetic data for RelatePack.
