---
type: Service
labels:
  - Entity
id: currencyservice
name: currencyservice
tier: p0
repo: example/currencyservice
summary: "Converts product and cart amounts across supported currencies."
READS:
  - valid_from: "2026-01-15T00:00:00Z"
    target: "[[Config/fx-refresh-interval]]"
  - valid_from: "2026-01-15T00:00:00Z"
    target: "[[Config/fx-fallback-ttl]]"
---
Reads `fx-refresh-interval` and `fx-fallback-ttl` for exchange-rate caching.

Synthetic data for RelatePack.
