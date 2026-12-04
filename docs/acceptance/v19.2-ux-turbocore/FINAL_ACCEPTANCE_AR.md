# تقرير اعتماد المرشح MOIT ERP v19.2 — 4 ديسمبر 2026

## القرار
**RC_WITH_BLOCKERS — اجتياز CI، وليس تصريح إنتاج GoldMaster.**

بصمة المصدر المختبرة: `5ddc4ad9dc1ab5376af22133ed84e6b5ea1c5016`؛ خط أساس main: `8b172f20243c1d3912e4acd12529a00350553f82`. المقارنة وقت الفحص: 89 commit أمام main، 0 خلفه، 34 مساراً متغيراً. لا تغييرات في ملفات sql/**. لا دمج أو نشر.

## أدلة الاختبار
[تشغيل 47297500576](https://github.com/abuhussam/MOIT_Inventory_Web/actions/runs/47297500576): 6/6 jobs PASS. Regression: 348 tests, 347 PASS, 1 skipped (actual Windows SQL2014). SQL engine 16.0.4325.4 Developer, compat 120; two independent business cycles with 100-line purchases and sales, replay unchanged GL. Browser: 80/80 reference views across two engines, two themes and five sizes; 800/800 navigation/layout checks; targeted financial UX contracts PASS. This is not exhaustive per-control, CRUD, zoom or accessibility certification. Invoice DOM and dependency scan PASS. Prior visual failure 20/80 resolved in this rerun.

| الأثر | الرابط |
|---|---|
| Release manifest / results / decision | https://github.com/abuhussam/MOIT_Inventory_Web/actions/runs/47297500576/artifacts/15822573399 |
| Browser screenshots and navigation | https://github.com/abuhussam/MOIT_Inventory_Web/actions/runs/47297500576/artifacts/15823945062 |
| SQL financial lab | https://github.com/abuhussam/MOIT_Inventory_Web/actions/runs/47297500576/artifacts/15822611839 |
| Dependency and source verification | https://github.com/abuhussam/MOIT_Inventory_Web/actions/runs/47297500576/artifacts/15822587870 |
| Invoice catalog | https://github.com/abuhussam/MOIT_Inventory_Web/actions/runs/47297500576/artifacts/15822427100 |
| Regression | https://github.com/abuhussam/MOIT_Inventory_Web/actions/runs/47297500576/artifacts/15822401547 |

Downloaded release-candidate evidence verified: SHA and run match, 335 tracked file checksum entries, all five prerequisite jobs success. RELEASE_DECISION.json explicitly RC_WITH_BLOCKERS; release-evidence job PASS means evidence generation passed, not final authorization.

## موانع الإنتاج المتبقية
1. SQL Server 2014 Express 12.x on isolated Windows lab; same exact SHA and compatibility 120, actual upgrade/restore and business operations evidence.
2. Complete evidence-linked closure of original 32 findings; exhaustive 48-definition control/case/role matrix including real two-user isolation, draft lifecycle, and original acceptance scenarios.
3. True browser zoom and accessibility checks; matched baseline and 30-sample performance/journey measurements (not inferred from single diagnostic measurements).
4. Certified installation/upgrade/rollback and installable ZIP; source manifest is not an installer certification.

## تعليمات المختبر المحلي
Use a separate authorized Windows SQL Server 2014 Express **lab instance**, not production. From a clean clone with dependencies and Playwright browsers installed, checkout exact tested commit and run:
```powershell
git checkout --detach 5ddc4ad9dc1ab5376af22133ed84e6b5ea1c5016
git rev-parse HEAD
powershell -NoProfile -ExecutionPolicy Bypass -File .\acceptance\run_sqlserver2014_lab.ps1 -Server "<ISOLATED_SQL2014_INSTANCE>" -ConfirmIsolatedLab
```
The server placeholder must be replaced with a verified isolated lab instance. Collect the sql2014-evidence-* directory for review. Do not run on production, do not restore over existing production databases. No merge authorized by this checkpoint.

This report is documentation added after the tested SHA. It is not new code acceptance or a declaration of completion of all original mandatory criteria.
