# Sample Vault Sources

All notes in `data/sample_vault/` are **synthetic data created for RelatePack**. No text was copied from any external postmortem or repository; only architectural topologies and high-level failure patterns were adapted with changed names, values, timestamps, and chains.

## Sources Used

1. **Online Boutique (`GoogleCloudPlatform/microservices-demo`)**
   - **URL:** https://github.com/GoogleCloudPlatform/microservices-demo
   - **Checked licence:** Apache License 2.0 (permissive).
   - **Exact services taken (6):** `frontend`, `checkoutservice`, `cartservice`, `paymentservice`, `shippingservice`, `adservice`.
   - **Exact `DEPENDS_ON` links taken (all real links among those 6 services):**
     - `frontend` → `checkoutservice`, `cartservice`, `shippingservice`, `adservice` (all gRPC in Online Boutique)
     - `checkoutservice` → `cartservice`, `paymentservice`, `shippingservice` (all gRPC in Online Boutique)
   - **Simplified / omitted:**
     - **Simplified:** The other 5 Online Boutique components (`productcatalogservice`, `currencyservice`, `emailservice`, `recommendationservice`, `loadgenerator`) and external Redis backing `cartservice` are omitted for this small sample.
     - **Synthetic additions:** `cartservice-v2` (look-alike trap), all `Config`, `PR`, `Incident`, `ADR`, and `Team` nodes, and all timestamps are synthetic.

2. **Dan Luu's Post-Mortems (`danluu/post-mortems`)**
   - **URL:** https://github.com/danluu/post-mortems
   - **Checked licence:** Curated index of links to external company postmortems; no repository-wide OSS licence file is bundled, so **no text or company names were copied**.
   - **What was used:** Two general failure patterns only: (a) shortening a cache TTL config causing a cache-miss cascade (`pr-504` → `cart-ttl` → `cartservice` → `checkoutservice` → `inc-201`), and (b) raising a retry budget without backoff causing a retry storm (`pr-310` → `retry-budget` → `paymentservice` → `checkoutservice` → `inc-104`).
   - **What was changed:** All entity names, numbers, timestamps, and narrative text are synthetic.

## Sources Checked / Rejected

- **`github.com/ggalihpp/awesome-incident-postmortem`:** Checked via web search; repository did not resolve as a publicly indexed GitHub repo, so it was not used.
- **`TRAC-RCA` (`github.com/grampus-whcz/TRAC-RCA`):** Not used (unverified corpus and unnecessary scale for a small synthetic sample).
- **`RCAEval` (`github.com/phamquiluan/RCAEval`) & `PetShop` (`github.com/amazon-science/petshop-root-cause-analysis`):** Not used (telemetry/metrics/traces only, not PR/Config/ADR change notes).
