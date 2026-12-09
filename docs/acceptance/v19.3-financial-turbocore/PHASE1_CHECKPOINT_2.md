# Phase 1 / checkpoint 2 — Financial input and CI gate

Base: 5d2f7d3ed4c0f78bbefb8e09bcf7615c56da216e; branch: feature/v19.3-financial-turbocore. No production change or schema migration.
Previous run 47902884503: verified actual job results, regression PASS (355 passed, 1 skipped, 356 total; all eight v19.3 precision tests passed), sql2022 PASS, browser PASS; invoice-dom, supply-chain and release-evidence SKIPPED due to branch filters despite overall success. This is not a full gate. New changes extend all three filters.

Historical SQL2022 evidence on previous SHA only (actual job 146920172495): 20 replays/rollback/WAC/aging/journal checks; 20 distinct sessions, 20 invoices, 20 journals, P95 0.709s (single scenario); 20-session mixed workload 70 requests, posting P95 698.827ms from 10 samples; movement report 100k rows P95 371.602ms from 5 samples, LOW_SAMPLE; synthetic populated backup 0.17s, restore 3.383s. These measurements are diagnostic, not matched baseline or SQL2014 certification.

## New fixes
- FIN-002: SalesLinePayload/PurchaseLinePayload used float coercion before validation; e.g. decimal string 0.12500000000000000001 became 0.125, bypassing scale validation. Shared pre-validator rejects unsafe coercions for line quantity and price, invoice rate/discount/tax and purchase landed cost. Existing representable float payload and request fingerprint shape preserved. Already-parsed JSON float lexemes and browser Number precision remain unresolved; no full decimal transport claim.
- FIN-003: create_sales_invoice/create_purchase_invoice converted quantity and price to float before persisted-scale validation. Validate original quantity and price in service instead, reject missing price and unsafe legacy conversion. Zero price remains permitted where existing policy permits it. Exact decimal addition for line subtotals and sales COGS aggregates, maintaining numeric response compatibility. No change to costing method, tax policy or schema. Other financial float paths require continued audit.
- CI-001: ensure invoice-dom, supply-chain and release-evidence execute on v19.3 branch; no tests removed. Ten new regression methods, not claimed passed before actual run.

## Gates
Previous SHA: scoped PASS only. New SHA: NOT_TESTED pending CI at this checkpoint.
Full financial reconciliation, all route and posting contracts, SQL2014 Windows lab, representative matched baseline/soak, execution plans and complete audit remain open. No index, isolation, lock or SQL migration changes without measured evidence. Phase 1 IN_PROGRESS; no phase 2 or production release.
