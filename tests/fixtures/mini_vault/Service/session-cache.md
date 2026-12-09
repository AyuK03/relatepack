---
type: Service
labels:
  - Entity
id: session-cache
name: session-cache
tier: p0
repo: org/session-cache
summary: Caches session tokens.
READS:
  - "[[Config/jwt_ttl]]"
---
Session cache reads `jwt_ttl`.
