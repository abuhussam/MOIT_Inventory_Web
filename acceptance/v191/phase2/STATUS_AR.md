# المرحلة الثانية — الحزمة 2.1 / مرشح إصلاح غير معتمد

Base audit: 5ff87b6d09b223bff87b065e350288fa1b0a6fd4.
Source fixes: ca1514f (customer), 258117c (inventory), dfd4926 (currency).
- Customer update now uses field presence, fixed SQL column allowlist and changed fields only in browser. Explicit empty string clears optional text.
- Inventory HTTP create/update forward UUID to existing PostingRequests; live SQL requires key; legacy Demo calls retained. Status lookup scoped to actor and current screen permission. Same open form replays same payload; attachment delivery separated. Persistence across refresh/relogin and record-level authorization remain unverified.
- Sales quote endpoint converts base to document currency with Decimal, dated rate snapshot sent explicitly; stale async replies/manual prices protected. Existing pricing reference-currency policy remains. No historical recalculation.
- Tests added: three Demo/API regression modules and isolated SQL2022 browser/SQL cases. CI workflow branch filter extended to run once for this candidate. No local end-to-end run (GitHub DNS blocked); SQL2014 Express/Windows still absent. Test statuses must be read from actual candidate run; this document does not claim PASS.
- All 3 findings: remediation implemented, runtime verification pending. No SQL migration or settings change, no merge, no deployment. Full remaining P0 authorization checks, P1/P2 packages and acceptance gates remain open. Do not release.
