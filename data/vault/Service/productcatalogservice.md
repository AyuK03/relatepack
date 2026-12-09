---
type: Service
labels:
  - Entity
id: productcatalogservice
name: productcatalogservice
tier: p0
repo: example/productcatalogservice
summary: "Serves product catalog listings and item search queries."
READS:
  - valid_from: "2026-01-15T00:00:00Z"
    target: "[[Config/catalog-cache-ttl]]"
  - valid_from: "2026-01-15T00:00:00Z"
    target: "[[Config/db-pool-size]]"
---
Reads `catalog-cache-ttl` and `db-pool-size` for catalog query execution.

Synthetic data for RelatePack.
