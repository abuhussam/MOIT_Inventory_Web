# MOIT ERP v19.2 — execution checkpoint / RC_WITH_BLOCKERS

Base: 8b172f20243c1d3912e4acd12529a00350553f82
Code candidate: 7e67616029a6fa3596b4506d4d63c192c54bc578
Latest CI: https://github.com/abuhussam/MOIT_Inventory_Web/actions/runs/47289806326

Previous run 47288686005: SQL browser failed waiting for #newTxBtn after navigating from Units to Transactions. Likely cause: six-tab cap refused navigation even with recyclable tabs. Fix permits inactive unpinned clean-tab recycling while retaining cap and all-pinned refusal. Also added per-view root/abort guard, direct item and transaction result routing, archive exact-ID preview within filtered ACL-protected listing, shared modal dirty guard and POS discard confirmation. 7/7 earlier isolated contracts passed using mock abort controller; updated contracts and real browser tests await current CI.

At verification time latest five jobs were queued; no final result claimed. All affected findings remain OPEN pending runtime evidence. SQL Server 2014 actual Windows engine, financial reconciliation, comprehensive 40-case baseline, all dynamic screen controls, real two-user isolation, full draft inventory and 100 navigation cycles remain unverified. SQL2022/120 is not SQL2014 certification. No main merge, deployment, SQL schema change or production data action. No phase closure or GoldMaster until mandatory gates are verified. Docs-only checkpoint does not change candidate code.
