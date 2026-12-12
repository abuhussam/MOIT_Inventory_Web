# Final reliability increment — 12 ديسمبر 2026
## baseline
0a7427979497eda6868898d2deab7bac898d55f3 / 48952001279: 6/6 PASS. No production or main changes.
## changes
- 6bf46ee: optional read-only branch/store scope expands to stock movement page and detail and binary attachments. Authorization includes both non-null endpoints. Filter applied to SQL count and page and detail and attachment JOIN. Denied and missing ID return 404 for detail/attachment. Writes remain denied for scoped users. Unconfigured users retain existing behavior. Maximum 500 IDs per dimension, bound params, SQL2014-compatible syntax. No new migration.
- a1953da: actual SQL isolated transfer test with separate restricted app/session; allowed purchase receipt and denied inter-store transfer and attachment; independent SQL list count and IDs. Reduce item cost N+1 to batches <=1000, retain exact legacy value/fallback and search catalogue. Push date boundaries to financial SQL query, keep all opening-period lines for TB and balance sheet. JournalDate is DATE (SQL007). Treasury totals use Decimal and checked legacy conversion. Release gate now NO_GO consistently on failed CI.
- e69dc3a: corrected private report fixture argument convention without weakening original precision tests. Added 2001 item/3 batch query assertion, exact treasury ticks, reporting window/opening balance, both-end scope predicate. SQL lab compares cost list values to single-item lookup for full/filtered/empty result.
## failure evidence
48954967666 old scope test expected 403 for newly allowed list. Replaced with explicit fixture (authorized 90001, denied cross-store 90002, foreign 90003), exact count and IDs and attachment deny; all still forbidden routes retained.
48955081375 regression 4 errors from legacy positional-only _fetch_posted_lines test stub; use positional date boundaries; keep previous numeric assertions. New CI 48955461185 pending at observation.
## visual evidence
Artifact 16607368572 from green baseline, downloaded and inspected. 800 navigation/layout PASS; 320 screenshots, all SHA256 matched; ExecutiveKPIs controls present in all 20 theme/viewport/engine cases (11 controls each). ArchiveReports no actionable controls but rendered report cards verified in contact sheets. Broad visual sample across four combinations: Chromium mobile light, desktop dark and light; Firefox mobile dark and desktop light. Header still consumes noticeable mobile space; this is not all-dialog/accessibility certification. No new UI styling in this increment.
## pilot policy
config.local.json record_scope_pilot is {} by default. Example synthetic mapping only: {"2":{"username":"store_clerk","branch_ids":[1],"store_ids":[2]}}. Never deploy example IDs. Explicit operator mapping; no automatic branch grant from BranchStores. Not a supported full restricted user UI yet; no write, search, unreviewed lookups or global dashboard. Full lifecycle and production rollout require approved policy and native tests.
## status
Current code e69dc3a7b6b8fd0aff747c6ad9fbe635bace0eae. New CI still running. No final package certification, no production authorization.
