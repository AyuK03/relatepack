---
type: Service
labels:
  - Entity
id: adservice
name: adservice
tier: p2
repo: example/adservice
summary: Serves contextual product advertisements for storefront pages.
READS:
  - "[[Config/ad-timeout]]"
---
Reads `ad-timeout` to bound advertisement lookup calls for `frontend`.

Synthetic data for RelatePack.
