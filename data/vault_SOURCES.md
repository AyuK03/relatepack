# D1 Vault Sources

All 100 notes in `data/vault/` are **synthetic data created for RelatePack**. No text was copied from any external postmortem or repository; only architectural topologies and general failure patterns were adapted with synthetic names, values, timestamps, and chains.

## Sources Used

1. **Online Boutique (`GoogleCloudPlatform/microservices-demo`)**
   - **URL:** https://github.com/GoogleCloudPlatform/microservices-demo
   - **Checked licence:** Apache License 2.0 (permissive).
   - **Exact services taken (8):** `frontend`, `checkoutservice`, `cartservice`, `paymentservice`, `shippingservice`, `productcatalogservice`, `currencyservice`, `adservice`.
   - **Exact `DEPENDS_ON` links taken (all real links among those 8 services):**
     - `frontend` → `checkoutservice`, `cartservice`, `shippingservice`, `adservice`, `productcatalogservice`, `currencyservice` (gRPC).
     - `checkoutservice` → `cartservice`, `paymentservice`, `shippingservice`, `productcatalogservice`, `currencyservice` (gRPC).
   - **Simplified / synthetic additions:**
     - **Simplified:** `emailservice`, `recommendationservice`, `loadgenerator`, and external Redis backing `cartservice` are omitted.
     - **Synthetic additions:** Additional synthetic `Service` nodes, historical dependency intervals, and all `Config`, `PR`, `Incident`, `ADR`, and `Team` nodes and timestamps were created for the benchmark.

2. **Dan Luu's Post-Mortems (`danluu/post-mortems`)**
   - **URL:** https://github.com/danluu/post-mortems
   - **Checked licence:** Curated index of links to external company postmortems with no repository-wide OSS licence file; **no text or company names were copied**.
   - **What was used:** General failure patterns only (cache TTL shortening cascades, retry-budget amplification storms, DB connection pool exhaustion, stale fallback expiration, and expired mTLS certificate handshakes).
   - **What was changed:** All entity IDs, numbers, timestamps, and descriptions are synthetic.

## Sources Checked / Rejected

- **`github.com/ggalihpp/awesome-incident-postmortem`:** Did not resolve as a publicly indexed GitHub repo; not used.
- **`TRAC-RCA` (`github.com/grampus-whcz/TRAC-RCA`):** Not used (unverified licence/corpus and unnecessary scale for a curated 100-note synthetic benchmark vault).
- **`RCAEval` (`github.com/phamquiluan/RCAEval`) & `PetShop` (`github.com/amazon-science/petshop-root-cause-analysis`):** Not used (telemetry/metrics/traces only, not PR/Config/ADR change notes).
