---
type: Team
labels:
  - Entity
id: team-checkout
name: team-checkout
oncall_channel: "#oncall-checkout"
OWNS:
  - valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/checkoutservice]]"
  - valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/cartservice]]"
  - valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/cartservice-v2]]"
---
Owns order orchestration and shopping cart services.

Synthetic data for RelatePack.
