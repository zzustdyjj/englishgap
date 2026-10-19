# Simple self-service accounts

Approved scope: username + password + confirmation registration, one-time recovery code,
long-lived concurrent sessions, current-device logout only, isolated learning data.
Reserve first001 and keep all existing learning records/files. User authorized implementation
and deployment; backend choices delegated. No billing, invitations, email or admin dashboard.

Implementation decision: central accounts.sqlite3 plus per-account SQLite learning stores.
The reserved owner uses the unchanged original app.db/uploads; new accounts use UUID directories.
This replaces the earlier proposed row ownership implementation, preserving the requested
isolation with fewer changes to existing relational learning logic. Tradeoff: schema upgrades
run for each store; larger-scale database consolidation is future work.

Plan / execution ledger:
- [x] Inspect auth, files, workers, and back up server data.
- [x] Implement account credentials, recovery rotation, session revocation and owner activation.
- [x] Enforce request/stream/file ownership and propagate context into every worker.
- [x] Add simple login/register/recover UI, recovery-code handoff and logout cleanup.
- [x] Run focused multi-account/security/migration checks and existing regressions.
- [x] Review, deploy with an additional stopped-service backup, verify retained data and live isolation.

Baseline backup: /opt/englishgap/backups/before-accounts-20261019-120917
Inventory: 378 messages, 50 gaps, 50 units, 50 encounters, 4 materials, 382 uploaded files.
Owner activation uses a server-generated secret, never the first public registration or a shared password.
Missing account context must fail closed. Recovery rotates the code and invalidates all old sessions.
Account APIs require same-origin request header and validate Origin; private responses are no-store.
Final acceptance uses two temporary accounts and does not modify owner learning data.

Verification: 133 existing pytest tests passed; standalone accounts_check.py passed;
real Edge mobile browser register/recover/logout flow passed; accounts_client.cjs and
edge_voice.cjs passed. Backup CLI validated against all fixture accounts.
Independent review found stale-tab writes and unscoped listening progress; both reproduced,
fixed and verified RED/GREEN. Reviewer found no remaining material blocker.

Deployment: 6afd7ed, server restarted successfully 2026-10-19 12:23:21 CST.
Stopped-service snapshot: /opt/englishgap/backups/accounts-20261019-122243-984985.
Post-deploy comparison: every original table row unchanged; 382 upload SHA256 hashes identical.
Public HTTPS acceptance: secure HttpOnly cookies, self-registration, isolated conversation/memory/file
access, pre-dispatch stale-account rejection, and logout passed. Two acceptance accounts removed.
Server backup.sh now invokes backup_accounts.py for registry + all stores/files; original wrapper saved.
first001 activation secret handed off privately via ignored local output; not included in repository.
APK remains 1.0.5; remote web update is sufficient. No real model calls made by live acceptance.
