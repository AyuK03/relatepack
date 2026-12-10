---
type: Team
labels:
  - Entity
id: team-payments
name: team-payments
oncall_channel: "#oncall-payments"
OWNS:
  - valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/paymentservice]]"
  - valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/paymentservice-sandbox]]"
  - valid_from: "2026-01-15T00:00:00Z"
    target: "[[Service/currencyservice]]"
---
Owns payment authorization and currency conversion services.

Synthetic data for RelatePack.
