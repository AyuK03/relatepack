# data/eng_vault.rl

```mermaid
flowchart LR
  n_ad_batch_size["Config: ad-batch-size"]
  n_ad_timeout["Config: ad-timeout"]
  n_adr_001["ADR: adr-001<br/>Minimum cart cache TTL 120s"]
  n_adr_002["ADR: adr-002<br/>Minimum cart cache TTL 1800s"]
  n_adr_003["ADR: adr-003<br/>Cap payment retry budget at 5"]
  n_adr_004["ADR: adr-004<br/>Cap payment retry budget at 3"]
  n_adr_005["ADR: adr-005<br/>Minimum catalog DB pool size 10"]
  n_adr_006["ADR: adr-006<br/>Minimum catalog DB pool size 20"]
  n_adr_007["ADR: adr-007<br/>Minimum catalog cache TTL 300s"]
  n_adr_008["ADR: adr-008<br/>Minimum payment gateway timeout 2000ms"]
  n_adr_009["ADR: adr-009<br/>Minimum currency fallback TTL 3600s"]
  n_adr_010["ADR: adr-010<br/>Minimum carrier rate TTL 1800s"]
  n_adr_011["ADR: adr-011<br/>Minimum cart Redis pool 32"]
  n_adr_012["ADR: adr-012<br/>Minimum shipping timeout 1500ms"]
  n_adservice["Service: adservice"]
  n_carrier_rate_ttl["Config: carrier-rate-ttl"]
  n_cart_ttl["Config: cart-ttl"]
  n_cart_ttl_v2["Config: cart-ttl-v2"]
  n_cartservice["Service: cartservice"]
  n_cartservice_v2["Service: cartservice-v2"]
  n_catalog_cache_ttl["Config: catalog-cache-ttl"]
  n_checkoutservice["Service: checkoutservice"]
  n_currencyservice["Service: currencyservice"]
  n_db_pool_size["Config: db-pool-size"]
  n_frontend["Service: frontend"]
  n_fx_fallback_ttl["Config: fx-fallback-ttl"]
  n_fx_refresh_interval["Config: fx-refresh-interval"]
  n_gateway_timeout["Config: gateway-timeout"]
  n_inc_101["Incident: inc-101"]
  n_inc_102["Incident: inc-102"]
  n_inc_103["Incident: inc-103"]
  n_inc_104["Incident: inc-104"]
  n_inc_105["Incident: inc-105"]
  n_inc_106["Incident: inc-106"]
  n_inc_107["Incident: inc-107"]
  n_inc_201["Incident: inc-201"]
  n_inc_202["Incident: inc-202"]
  n_inc_203["Incident: inc-203"]
  n_inc_204["Incident: inc-204"]
  n_inc_205["Incident: inc-205"]
  n_inc_206["Incident: inc-206"]
  n_inc_207["Incident: inc-207"]
  n_paymentservice["Service: paymentservice"]
  n_paymentservice_sandbox["Service: paymentservice-sandbox"]
  n_pr_301["PR: pr-301<br/>Cap cart Redis pool to 16"]
  n_pr_302["PR: pr-302<br/>Raise cart Redis pool to 32"]
  n_pr_305["PR: pr-305<br/>Trim catalog DB pool to 8"]
  n_pr_306["PR: pr-306<br/>Restore catalog DB pool to 40"]
  n_pr_308["PR: pr-308<br/>Lower currency fallback TTL to 120s"]
  n_pr_309["PR: pr-309<br/>Restore currency fallback TTL to 86400s"]
  n_pr_310["PR: pr-310<br/>Increase payment gateway retry limit"]
  n_pr_315["PR: pr-315<br/>Restore payment retry budget to 2"]
  n_pr_320["PR: pr-320<br/>Pin legacy payment mTLS certificate date"]
  n_pr_321["PR: pr-321<br/>Rotate valid payment mTLS certificate"]
  n_pr_325["PR: pr-325<br/>Test 90s cart cache TTL"]
  n_pr_326["PR: pr-326<br/>Restore cart cache TTL to 7200s"]
  n_pr_330["PR: pr-330<br/>Lower payment gateway timeout to 800ms"]
  n_pr_331["PR: pr-331<br/>Restore payment gateway timeout to 3000ms"]
  n_pr_480["PR: pr-480<br/>Trial shorter 100s cart TTL"]
  n_pr_481["PR: pr-481<br/>Revert cart TTL back to 7200s"]
  n_pr_482["PR: pr-482<br/>Trial 900ms payment gateway timeout"]
  n_pr_483["PR: pr-483<br/>Revert payment gateway timeout to 3000ms"]
  n_pr_484["PR: pr-484<br/>Trial 300s currency fallback TTL"]
  n_pr_485["PR: pr-485<br/>Revert currency fallback TTL to 86400s"]
  n_pr_502["PR: pr-502<br/>Tune v2 cart cache expiration window"]
  n_pr_504["PR: pr-504<br/>Reduce cart cache lifetime for fresh inventory c"]
  n_pr_507["PR: pr-507<br/>Reduce 504 gateway timeouts on adservice during "]
  n_pr_509["PR: pr-509<br/>Add request timeout logging to checkoutservice"]
  n_pr_512["PR: pr-512<br/>Tighten payment gateway RPC deadline"]
  n_pr_514["PR: pr-514<br/>Emit payment gateway latency histograms"]
  n_pr_516["PR: pr-516<br/>Address 502 payment authorization timeout spikes"]
  n_pr_520["PR: pr-520<br/>Shorten product catalog cache window"]
  n_pr_522["PR: pr-522<br/>Add fallback banner copy to frontend"]
  n_pr_524["PR: pr-524<br/>Tune ad-batch-size for 503 storefront product er"]
  n_pr_526["PR: pr-526<br/>Shorten currency fallback window"]
  n_pr_528["PR: pr-528<br/>Fix currency timeout spike in adservice banner c"]
  n_pr_530["PR: pr-530<br/>Shrink catalog DB pool and cache window for slim"]
  n_pr_534["PR: pr-534<br/>Lower shipping carrier rate cache TTL"]
  n_pr_545["PR: pr-545<br/>Log empty ad slot impressions in adservice"]
  n_pr_602["PR: pr-602<br/>Raise sandbox payment retry budget to 25"]
  n_pr_701["PR: pr-701<br/>Set default ad-batch-size to 15"]
  n_pr_702["PR: pr-702<br/>Set shipping timeout baseline to 1800ms"]
  n_pr_703["PR: pr-703<br/>Standardize currency refresh interval at 300s"]
  n_pr_704["PR: pr-704<br/>Add OpenTelemetry trace context propagation to c"]
  n_pr_705["PR: pr-705<br/>Expose health probe endpoint on shippingservice"]
  n_pr_706["PR: pr-706<br/>Add gRPC keepalive tuning on productcatalogservi"]
  n_pr_707["PR: pr-707<br/>Enable gzip compression on currencyservice respo"]
  n_pr_708["PR: pr-708<br/>Refactor checkoutservice order idempotency key h"]
  n_pr_709["PR: pr-709<br/>Set ad-timeout to 500ms baseline"]
  n_productcatalogservice["Service: productcatalogservice"]
  n_redis_pool["Config: redis-pool"]
  n_retry_budget["Config: retry-budget"]
  n_retry_budget_sandbox["Config: retry-budget-sandbox"]
  n_shipping_timeout["Config: shipping-timeout"]
  n_shippingservice["Service: shippingservice"]
  n_team_checkout["Team: team-checkout"]
  n_team_fulfillment["Team: team-fulfillment"]
  n_team_payments["Team: team-payments"]
  n_team_storefront["Team: team-storefront"]
  n_tls_cert_expiry["Config: tls-cert-expiry"]
  n_adr_001 -->|GOVERNS| n_cart_ttl
  n_adr_002 -->|GOVERNS| n_cart_ttl
  n_adr_002 -->|SUPERSEDES| n_adr_001
  n_adr_003 -->|GOVERNS| n_retry_budget
  n_adr_004 -->|GOVERNS| n_retry_budget
  n_adr_004 -->|SUPERSEDES| n_adr_003
  n_adr_005 -->|GOVERNS| n_db_pool_size
  n_adr_006 -->|GOVERNS| n_db_pool_size
  n_adr_006 -->|SUPERSEDES| n_adr_005
  n_adr_007 -->|GOVERNS| n_catalog_cache_ttl
  n_adr_008 -->|GOVERNS| n_gateway_timeout
  n_adr_009 -->|GOVERNS| n_fx_fallback_ttl
  n_adr_010 -->|GOVERNS| n_carrier_rate_ttl
  n_adr_011 -->|GOVERNS| n_redis_pool
  n_adr_012 -->|GOVERNS| n_shipping_timeout
  n_adservice -->|DEPENDS_ON| n_productcatalogservice
  n_adservice -->|READS| n_ad_batch_size
  n_adservice -->|READS| n_ad_timeout
  n_cartservice -->|READS| n_cart_ttl
  n_cartservice -->|READS| n_redis_pool
  n_cartservice_v2 -->|READS| n_cart_ttl_v2
  n_checkoutservice -->|DEPENDS_ON| n_cartservice
  n_checkoutservice -->|DEPENDS_ON| n_currencyservice
  n_checkoutservice -->|DEPENDS_ON| n_paymentservice
  n_checkoutservice -->|DEPENDS_ON| n_productcatalogservice
  n_checkoutservice -->|DEPENDS_ON| n_shippingservice
  n_currencyservice -->|READS| n_fx_fallback_ttl
  n_currencyservice -->|READS| n_fx_refresh_interval
  n_frontend -->|DEPENDS_ON| n_adservice
  n_frontend -->|DEPENDS_ON| n_cartservice
  n_frontend -->|DEPENDS_ON| n_checkoutservice
  n_frontend -->|DEPENDS_ON| n_currencyservice
  n_frontend -->|DEPENDS_ON| n_productcatalogservice
  n_frontend -->|DEPENDS_ON| n_shippingservice
  n_inc_101 -->|AFFECTED| n_checkoutservice
  n_inc_101 -->|CAUSED_BY| n_pr_301
  n_inc_101 -->|RESOLVED_BY| n_pr_302
  n_inc_102 -->|AFFECTED| n_frontend
  n_inc_102 -->|CAUSED_BY| n_pr_305
  n_inc_102 -->|RESOLVED_BY| n_pr_306
  n_inc_103 -->|AFFECTED| n_checkoutservice
  n_inc_103 -->|CAUSED_BY| n_pr_308
  n_inc_103 -->|RESOLVED_BY| n_pr_309
  n_inc_104 -->|AFFECTED| n_checkoutservice
  n_inc_104 -->|CAUSED_BY| n_pr_310
  n_inc_104 -->|RESOLVED_BY| n_pr_315
  n_inc_105 -->|AFFECTED| n_paymentservice
  n_inc_105 -->|CAUSED_BY| n_pr_320
  n_inc_105 -->|RESOLVED_BY| n_pr_321
  n_inc_106 -->|AFFECTED| n_cartservice
  n_inc_106 -->|CAUSED_BY| n_pr_325
  n_inc_106 -->|RESOLVED_BY| n_pr_326
  n_inc_107 -->|AFFECTED| n_checkoutservice
  n_inc_107 -->|CAUSED_BY| n_pr_330
  n_inc_107 -->|RESOLVED_BY| n_pr_331
  n_inc_201 -->|AFFECTED| n_checkoutservice
  n_inc_202 -->|AFFECTED| n_checkoutservice
  n_inc_203 -->|AFFECTED| n_frontend
  n_inc_204 -->|AFFECTED| n_checkoutservice
  n_inc_205 -->|AFFECTED| n_frontend
  n_inc_206 -->|AFFECTED| n_shippingservice
  n_inc_207 -->|AFFECTED| n_adservice
  n_paymentservice -->|READS| n_gateway_timeout
  n_paymentservice -->|READS| n_retry_budget
  n_paymentservice -->|READS| n_tls_cert_expiry
  n_paymentservice_sandbox -->|READS| n_retry_budget_sandbox
  n_pr_301 -->|MODIFIED| n_redis_pool
  n_pr_302 -->|MODIFIED| n_redis_pool
  n_pr_305 -->|MODIFIED| n_db_pool_size
  n_pr_306 -->|MODIFIED| n_db_pool_size
  n_pr_308 -->|MODIFIED| n_fx_fallback_ttl
  n_pr_309 -->|MODIFIED| n_fx_fallback_ttl
  n_pr_310 -->|MODIFIED| n_retry_budget
  n_pr_315 -->|MODIFIED| n_retry_budget
  n_pr_320 -->|MODIFIED| n_tls_cert_expiry
  n_pr_321 -->|MODIFIED| n_tls_cert_expiry
  n_pr_325 -->|MODIFIED| n_cart_ttl
  n_pr_326 -->|MODIFIED| n_cart_ttl
  n_pr_330 -->|MODIFIED| n_gateway_timeout
  n_pr_331 -->|MODIFIED| n_gateway_timeout
  n_pr_480 -->|MODIFIED| n_cart_ttl
  n_pr_481 -->|MODIFIED| n_cart_ttl
  n_pr_482 -->|MODIFIED| n_gateway_timeout
  n_pr_483 -->|MODIFIED| n_gateway_timeout
  n_pr_484 -->|MODIFIED| n_fx_fallback_ttl
  n_pr_485 -->|MODIFIED| n_fx_fallback_ttl
  n_pr_502 -->|MODIFIED| n_cart_ttl_v2
  n_pr_504 -->|MODIFIED| n_cart_ttl
  n_pr_507 -->|MODIFIED| n_ad_timeout
  n_pr_509 -->|MODIFIED| n_checkoutservice
  n_pr_512 -->|MODIFIED| n_gateway_timeout
  n_pr_514 -->|MODIFIED| n_paymentservice
  n_pr_516 -->|MODIFIED| n_shipping_timeout
  n_pr_520 -->|MODIFIED| n_catalog_cache_ttl
  n_pr_522 -->|MODIFIED| n_frontend
  n_pr_524 -->|MODIFIED| n_ad_batch_size
  n_pr_526 -->|MODIFIED| n_fx_fallback_ttl
  n_pr_528 -->|MODIFIED| n_ad_timeout
  n_pr_530 -->|MODIFIED| n_catalog_cache_ttl
  n_pr_530 -->|MODIFIED| n_db_pool_size
  n_pr_534 -->|MODIFIED| n_carrier_rate_ttl
  n_pr_545 -->|MODIFIED| n_adservice
  n_pr_602 -->|MODIFIED| n_retry_budget_sandbox
  n_pr_701 -->|MODIFIED| n_ad_batch_size
  n_pr_702 -->|MODIFIED| n_shipping_timeout
  n_pr_703 -->|MODIFIED| n_fx_refresh_interval
  n_pr_704 -->|MODIFIED| n_cartservice
  n_pr_705 -->|MODIFIED| n_shippingservice
  n_pr_706 -->|MODIFIED| n_productcatalogservice
  n_pr_707 -->|MODIFIED| n_currencyservice
  n_pr_708 -->|MODIFIED| n_checkoutservice
  n_pr_709 -->|MODIFIED| n_ad_timeout
  n_productcatalogservice -->|READS| n_catalog_cache_ttl
  n_productcatalogservice -->|READS| n_db_pool_size
  n_shippingservice -->|DEPENDS_ON| n_currencyservice
  n_shippingservice -->|READS| n_carrier_rate_ttl
  n_shippingservice -->|READS| n_shipping_timeout
  n_team_checkout -->|OWNS| n_cartservice
  n_team_checkout -->|OWNS| n_cartservice_v2
  n_team_checkout -->|OWNS| n_checkoutservice
  n_team_fulfillment -->|OWNS| n_shippingservice
  n_team_payments -->|OWNS| n_currencyservice
  n_team_payments -->|OWNS| n_paymentservice
  n_team_payments -->|OWNS| n_paymentservice_sandbox
  n_team_storefront -->|OWNS| n_adservice
  n_team_storefront -->|OWNS| n_frontend
  n_team_storefront -->|OWNS| n_productcatalogservice
```
