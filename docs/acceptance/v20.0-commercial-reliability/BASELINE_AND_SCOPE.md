# v20.0 baseline — G0/G1 checkpoint
Reference main: 6a4a1b3189987664c64091972b532a63bf708958.
Reference tested SHA: 5403ff5c0fa36a19ef28a634b8bcfb90b2738842 (run 48378102671: all six jobs succeeded). Not v20 evidence.

Verified via GitHub: main still at reference; no v20 branch found before creation. Direct Git clone failed DNS in execution environment. Full file tree, local benchmark, Windows, SQL2014, physical devices and historical clone unavailable. G0 remains open.
Read app/reconciliation.py, app/amounts.py, app/decimal_route.py, app/posting_transaction.py, app/db_bootstrap.py, app/audit_jobs.py, acceptance/run_historical_audit.py, existing audit tests, v19.3 findings and CI workflow. Existing features are not newly implemented here. Reconciliation currently returns count-only checks and limitations, not complete party/asset-to-GL certification. Preserve that distinction.
G1 partial change: durable transient audit retries (30 and 60 seconds, 3 attempts), permanent target/identity failure, tests for restart/deadline/fairness. No SQL schema changes. Old queue rows remain compatible; stop old-version workers before running the new worker because old code does not respect queued retry deadlines. Operator-run drain exits nonzero when pending; repeat without enqueue after the deadline. No automatic scheduling or production audit.
G0–G6 are not closed. Full regression on final SHA required; no PASS asserted here. No production or main writes. No GoldMaster, installation or release approval.
Next: inspect actual financial/asset/party schema and reconciliation sources, add independent SQL fixtures before changing financial behavior; restore/backup and SQL2014 evidence; POS and all other remaining gates.
