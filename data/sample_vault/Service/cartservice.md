---
type: Service
labels:
  - Entity
id: cartservice
name: cartservice
tier: p0
repo: example/cartservice
summary: Stores and retrieves active shopping cart items in cache.
READS:
  - "[[Config/cart-ttl]]"
---
Reads `cart-ttl` to determine how long cart entries remain cached.

Synthetic data for RelatePack.
