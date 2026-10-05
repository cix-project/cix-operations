# CIX enterprise control register and residual risks

Point-in-time record: 2026-10-05. Owner Matthew Aldous; operator CIX service manager. This is not compliance certification or unattended-service acceptance.

| Area | Verified implementation | Residual issue |
| --- | --- | --- |
| Identity/recovery | GitHub Free cix-project, maldous sole owner; 2FA required; user confirms recovery | Secure-only blocked by SMS/insecure-member readback; authenticator app setup handed to user. Single-owner recovery risk. CIX-59 |
| Least privilege | Base repo permission none; member repo/Pages/team creation/private forks restricted; UI disallows delete/transfer, visibility change, protected-branch rename and admin app installation | Outside-collaborator invitation restriction remains unverified. CIX-59/63 |
| Tokens/apps | OAuth restrictions; fine-grained PAT admin approval, max 90 days; classic PAT org access blocked | Existing owner CLI OAuth is bootstrap only; scoped runtime/rotation/revocation qualification pending CIX-63 |
| Source separation | Public 23-file governance scaffold; private original product source preserved; private operations repo Actions disabled | Main/develop at 8576dd3; development variable false; migration/publication/benchmarks held |
| Branch/check policies | Five active rulesets; nonbypassable required checks; separate review requirement with owner PR-only exception; permanent branches/release tags protected | Safe PR #1 merge BLOCKED. Reviewer identified policy-source integrity gap: PR can modify its own check script/workflow. Trusted-base check and tamper test required CIX-60 |
| CI privilege/cost | Pinned GitHub-owned Actions only; read token; no PR approval; outside contributor approval; 14-day retention; five-minute jobs | No paid runner/service configured. Untrusted-fork/abuse qualification pending CIX-69 |
| Supply chain | Dependency graph, alerts/security updates, dependency review and weekly CodeQL enabled; private vulnerability reporting | CodeQL #1 assessed contextual false positive by scaffold author; alert remains open pending independent disposition. Non-provider/validity secret scanning disabled, availability unproven. CIX-61 |
| Secrets | Secret scanning/push protection enabled; no hooks/deploy keys | Negative scope tests and runtime credential provisioning pending CIX-63 |
| Releases | Immutable releases enabled; release-tag mutation/deletion blocked | No release published; SBOM/attestation/signing/reproducibility/rollback acceptance required before first release CIX-61/RC51 |
| Community/abuse | Issue forms, SECURITY, SUPPORT, code of conduct, moderation runbook; wiki push-access-only | Moderation/abuse qualification and bounded public reply activation pending CIX-62/69 |
| Issue lifecycle | GitHub auto-close on linked PR merge disabled; Linear acceptance evidence required | Native app linkage still pending |
| Bulk changes | Push limit enabled at five branches/tags | Owner retains authority to change policy |
| Linear | Durable team, projects, dependencies, workflow, cycles, templates, histories, documents and shared view | See separate feature register for Basic limitations/incomplete configuration CIX-64 |
| Dot | Intended personal Pro account; CIX Manager created, acknowledged and Paused | Cloud only; no qualified CIX coding environment/credentials/events/dispatch CIX-65 |
| Event reliability | Design requires bounded input/writes, one dispatcher, durable event IDs/cursors/leases and readback-before-retry | Runtime implementation and duplicate/reorder/offline/quota tests pending CIX-66/69 |
| Recovery | Private GitHub + local 0700 destination; manifest/hash/isolated-restore tool; six unit tests pass | First real backup/restore receipt recorded separately CIX-67; retention not automated |
| Reports/support | Mandatory Linear decisions/evidence/handover and project reports | Daily/weekly/monthly cadence and seven-day pilot not active CIX-68/70 |
| Enterprise-only | GitHub SAML/SCIM/IP allowlist/custom roles/audit API and Linear advanced identity/audit/SLAs considered | No purchase. Use explicit logs, owner grants, scoped runtime, manual review/retention; revisit on growth |
| Legal/data | User approved org terms; public-safe scaffold, no private product/customer publication | Domain verification needs controlled domain; product licensing/privacy/support obligations require actual release scope |
| Non-CIX automation | User authorized stop across GitLab/GitHub/Codex/ChatGPT; 12 personal repos Actions disabled; six queued runs canceled; schedules already paused/inactive | One GitLab security-policy project denies inventory. Other users' shared-project automation preserved. CIX holds unchanged |

Next review before pilot, then 2026-11-05. Successful settings responses are not proof: read back actual state and verify behavior. An author review is separate from independent source-authorship QA.
