# v19.3 — Phase 1 discovery checkpoint (2026-12-07)

Status: IN_PROGRESS / NO_GO. Candidate branch only; no main merge, deployment, schema migration or production data changes. Version name is provisional; app version remains 19.2-rc1 until release.

Base: 5fea8365060db16359af337599c65b9eb6d8d0c7. Tree listing was not truncated (363 entries). Existing v19.2 CI: run 47297500576 on 5ddc4ad9dc1ab5376af22133ed84e6b5ea1c5016, prior report records six successful jobs, 347/348 regression with SQL2014 skipped, 80/80 visual reference views and 800 navigation/layout checks. This is historical evidence, not acceptance of v19.3.

## Scoped reproduced defect: DEC-001 (P1, financial precision)
app/amounts.py stock_quantity and allocate_amount returned unchecked float at the legacy numeric boundary. Examples: quantity 999999999999999.999 became 1000000000000000.0; amount 99999999999999.9999 became 100000000000000.0. Values inside range can also silently lose fractional digits. Sales/purchase callers use stock_quantity; purchase landed cost and sales discount allocation use allocate_amount.
Fix: reuse existing legacy_exact_number guard, retaining numeric API for representable values and rejecting unsafe conversions rather than silently rounding. No rounding policy or schema changes. Does not remove all float usage; earlier input conversions in sales_store and purchasing_store, aggregate precision and SQL/JSON end-to-end still need verification. Full financial precision gate remains BLOCKED.

Local isolated stdlib unittest on original blob 1ab93439650b2fb0f581a600bb1b06fd94622d73: 4 PASS, 4 FAIL (expected reproduced defect); after fix 8 PASS, 0 FAIL. Local patched blob a5bb864baa91db7925ebd578adc12f64e163d73a; test blob 3cbf04efe60b8523a7e4a15b223d42fbaed31006. Full application not locally cloned (network DNS unavailable). CI existing workflow branch allowlist extended only; no test removed.

## Discovery observations (not full audit)
- app/posting_transaction.py: transaction context, rollback, SQL SERIALIZABLE, exclusive transaction-scoped sp_getapplock, request fingerprint and persisted request IDs when provided. Global lock is a possible throughput bottleneck; do not weaken it without actual concurrent SQL tests. Operations with no request key still require separate coverage.
- app/db.py: ODBC pooling and connection lifecycle wrapper present; rollback/close exceptions are suppressed in wrapper; review diagnostics and failure scenarios. Live ODBC settings and server resources not verified.
- app/main.py: 20 router registrations and synchronous health route; no exhaustive route/permission inventory yet.
- SQL migration files 001–028 exist; actual deployed schema and migration history not verified. No schema changes authorized by this checkpoint.
- Existing SQL2014 lab script acceptance/run_sqlserver2014_lab.ps1 requires isolated Windows SQL2014 Express; no lab connected here.

## Gates
Scoped helper regression PASS. Full CI on new SHA NOT_TESTED at commit creation. SQL2014 actual, representative load baseline, full accounting reconciliation, complete UX and ACL coverage, backup/restore and package certification BLOCKED/NOT_TESTED. Phase 1 not closed; phases 2 and 3 not started. No GoldMaster or installer claimed.
