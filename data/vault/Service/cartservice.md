---
type: Service
labels:
  - Entity
id: cartservice
name: cartservice
tier: p0
repo: example/cartservice
summary: "Stores and retrieves active shopping cart items in cache."
READS:
  - "[[Config/cart-ttl]]"
  - "[[Config/redis-pool]]"
---
Reads `cart-ttl` and `redis-pool` to manage active shopping cart state.

Synthetic data for RelatePack.
