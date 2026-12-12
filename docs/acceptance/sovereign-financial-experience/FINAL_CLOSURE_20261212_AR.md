# إغلاق مركز — 12 ديسمبر 2026
Baseline: 9e4f7a7595ea86ad050de985022acc2e9002723f, CI 48965938632 (6/6).
- Release persistent demo login SQLite connection on owning guard collection; close audit connection if initialization fails. New lifecycle tests.
- Recover committed transfer request only for explicitly enabled create grants, recheck current record and both endpoints under the same transaction; reject update/duplicate operation. New HTTP negative tests and SQL lab assertions.
- Preserve all existing accounting rules and opt-in scope policy; no schema migration. Unreviewed routes remain denied for scoped actors.
- New SHA needs independent CI. No claim of full ACL, historical data, visual or native certification; no main merge, deployment or pilot authorization.
- Native field stage: pinned candidate package and manifest; isolated SQL2014 Express / Windows labs, read-only ERP_AUDIT_* historical copy, native hardware, visual, installation, recovery, load and approved pilot evidence. Existing acceptance/run_sqlserver2014_lab.ps1 requires a clean pinned Git checkout. The field handoff may also use an external verified-ZIP runner.
