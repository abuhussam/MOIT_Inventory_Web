# v19.2 Phase 5 certification lab — OPEN / RC_WITH_BLOCKERS

Exact code candidate: 5e2303adbbbaf48b3f0f4e49febf74d9c70b6446
Cumulative CI: https://github.com/abuhussam/MOIT_Inventory_Web/actions/runs/47292929685
Phase4 code candidate: 90b78479eac15930f1edd6aaf00dc6f4181eaa69 (run 47292773157).

Phase1 run 47289498216: all five jobs succeeded (347 regression passes, one actual Windows SQL2014 skip). 800 navigation/layout checks and targeted real-browser confirmation/shortcut tests passed; not all acceptance findings closed.
Phase2/3 corrected draft guard remains subject to CI; previous failure in run 47290553352 at immediate Escape reopen fixed by checking open class. Phase2 correction run 47291524149 and phase3 correction run 47291532428 queued on latest check.
Phase4 earlier run 47291824915: regression, supply-chain and invoice-dom passed; SQL2022 and browser in progress at last observation.

Current cumulative additions: Excel TSV 3-column exact-code preview, 1–100 rows, explicit default unit, append only to sales/purchase drafts, no auto posting. 37/37 phase3 isolated contracts executed, including 100 parsed rows (not actual posting). New browser preview fixture, actual SQL 100-line purchase/sale and replay/GL/stock checks, and 80 demo screenshot/layout cases across five viewport sizes and two themes are wired into CI; no result claimed until execution. 8/8 earlier phase4 isolated scheduler/source contracts passed; no matched before/after performance percentage claimed.

Phase5 additions: guarded Windows SQL2014 Express runner, explicit isolated lab switch, source SHA, seven categories of lab steps and evidence logs; CI release evidence gate records actual job results, SHA and tracked-file checksums, refuses green CI gate if any mandatory job is not successful, does not grant GoldMaster. Latest cumulative CI queued. Docs-only checkpoint; use exact code candidate SHA for lab execution.

Outstanding mandatory gates: actual SQL2014 Windows lab, all 32 finding closure evidence, full 48-definition screen/control coverage, 40 reference case replays, full draft/actor isolation, 100 navigation cycles, true zoom/accessibility checks, matched 30-sample performance and journey metrics, full financial acceptance and certified installable ZIP. No main merge or production write. No GoldMaster.

## Follow-up checkpoint — 2026-12-04
- Prior cumulative phase4 run 47291824915: ALL FIVE jobs completed successfully. Actual SQL2022/120 browser logs show Chromium and Firefox 100-row draft retention and intentional discard after immediate reopen. Actual browser logs show independent field-error and POS invalid/clear contracts in both engines plus 800 navigation/layout passes.
- Final code candidate 5e2303adbbbaf48b3f0f4e49febf74d9c70b6446, run 47292929685: regression completed successfully; 348 unittest cases, 347 pass / 1 Windows SQL2014 skip. Phase3 paste contracts executed; no actual 100-line posting evidence on this SHA yet. Other mandatory CI jobs queued at inspection.
- Added FINDINGS_CLOSURE.csv with all 32 original findings, existing evidence scope and pending gate; no unverified closure marked. SCREEN_CONTROL_MATRIX.csv contains all 48 original definitions; it is an inventory, not completed dynamic per-control coverage.
- Local clone retry failed DNS resolution of github.com; remote GitHub Actions and connector evidence used. No additional code changes after the candidate SHA in this checkpoint (documentation only). Actual Windows 2014 lab, full performance/zoom/accessibility and all finding gates still open.

## Final candidate SQL / supply-chain / invoice evidence — 2026-12-04
Code SHA: 5e2303adbbbaf48b3f0f4e49febf74d9c70b6446; run 47292929685.
- Regression, SQL2022/120, supply-chain and invoice-dom jobs completed PASS. Browser job in progress at reference-view layout and screenshot step; its targeted financial UX contract step passed. Release-evidence dependency gate not completed.
- SQL job 144905432029: both independent business cycles passed 100-line purchase and sale postings and replay unchanged GL; verified SQL engine 16.0.4325.4 Developer Edition compat 120, not SQL2014. Chromium and Firefox 100-row draft retention and intentional discard passed.
- Supply-chain job 144905432039: 333 tracked files verified; pip advisory scan reported no known vulnerabilities in scanned dependencies. Not a guarantee of absence of all security defects.
- Invoice DOM job 144905432143: eight diagnostics PASS, 1/10/50/100 rows and synthetic 10,000-item catalog for both sales and purchase. At 100 rows each 4,100 option nodes, first quantity and selection/manual price preserved. Opening sample: sales 514.698 ms; purchase 1050.498 ms. Single-run diagnostics, not matched baseline or P95 claims.
- No new source fix warranted by completed jobs. No main merge. GoldMaster remains blocked by actual SQL2014, final visual/nav result and remaining original acceptance gates.

## Visual gate failure and corrective candidate
Run 47292929685 completed NO_GO: regression, sql2022, invoice-dom and supply-chain PASS; browser FAIL on reference-view gate; release-evidence FAIL as designed. Downloaded artifact 15821442714 and parsed visual-results.json: 80 cases, 60 PASS, 20 FAIL. 16 failures at width 768 in Chromium/Firefox/light/dark due to closed sidebar navigation click outside viewport (test opened sidebar only below 600px, application breakpoint 860px). Four failures at width 1024: Dashboard global horizontal overflow exactly 5px across both engines/themes. No JS errors in those four cases. Reviewed actual screenshot. Fixed test to open drawer according to visible menu control and assert open state; added per-case logging and overflow candidate geometry. CSS fix targets narrow chart track sizing, responsive gauge/donut SVG and legend wrapping, single column chart row at 861–1120px. Exact offending dashboard element not established from old artifact; corrective hypothesis requires real rerun. Original zero-overflow assertion and all 80 cases retained.
New code candidate: 5ddc4ad9dc1ab5376af22133ed84e6b5ea1c5016
New full CI: https://github.com/abuhussam/MOIT_Inventory_Web/actions/runs/47297500576 (queued at inspection).
No financial logic change, no main merge. Current decision NO_GO for failed prior SHA; new candidate unverified / RC_WITH_BLOCKERS, pending all CI and actual SQL2014 and original gates.
