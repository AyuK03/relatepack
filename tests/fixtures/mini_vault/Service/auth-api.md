---
type: Service
labels:
  - Entity
id: auth-api
name: auth-api
tier: p1
repo: org/auth-api
summary: Authenticates user sessions.
DEPENDS_ON:
  - "[[Service/session-cache]]"
---
Auth API depends on `session-cache`.
