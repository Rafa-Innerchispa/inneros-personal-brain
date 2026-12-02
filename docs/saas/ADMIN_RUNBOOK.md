# ADMIN_RUNBOOK.md & BACKUP_RESTORE.md — Operations, Governance & Continuity

**Correlation ID:** `INNEROS-BRAIN-CLOUD-20261201`

## 1. InnerChispa Superadmin Operations (`/api/admin/*`)

| Task | Endpoint | Audit Trail Event |
| :--- | :--- | :--- |
| Provision new customer org + admin | `POST /api/admin/orgs` | `org.created` + `user.invited` |
| Upgrade/downgrade plan & quotas | `POST /api/admin/orgs/{tenant_id}/plan` | `org.plan_updated` |
| Suspend or reactivate organization | `POST /api/admin/orgs/{tenant_id}/status` | `org.status_changed` (blocks API/MCP immediately on `suspended`) |
| Check platform health & open tickets | `GET /api/admin/health` · `GET /api/admin/support` | Read-only governance metadata |
| Trigger verified platform snapshot | `POST /api/admin/backup/snapshot` | `platform.backup_snapshot` (returns filename, bytes, SHA-256) |

**Strict Privacy Rule:** Superadmin cannot call `/api/tenant/*` knowledge endpoints (`403 Forbidden`). Customer data export or deletion requires explicit customer authorization logged in the SHA-256 chain.

---

## 2. Backup, Encrypted Off-Site Copy & Restore Procedure

1. **Automated Snapshot:** Run `POST /api/admin/backup/snapshot` (or cron invoking `store.create_platform_backup_snapshot()`). Produces `backups/innerchispa_saas_backup_<UTC>.zip` containing SQLite DB + verbatim `storage/<tenant_id>/*` plus a SHA-256 receipt.
2. **Encryption & External Off-Site Copy:** Encrypt each snapshot with `age` or `gpg --symmetric --cipher-algo AES256` before syncing to external S3-compatible object storage (Cloudflare R2 / Vultr Object Storage) with 30-day versioned retention.
3. **Tenant-Level Portable Export & DR Restore:** Verified in `tests/test_saas_mvp.py` (`export_tenant_bundle` → fresh instance → `restore_tenant_bundle` verifying every file's SHA-256 and rebuilding chunks/graph).
4. **Continuity Targets (Engineering Objectives — NOT Contractual SLAs until Measured on Production Cloud):**
   - Critical RPO: `5 minutes` (with continuous WAL/off-site shipping)
   - Critical RTO: `15 minutes` (reproducible Docker + Caddy container deploy)
   - Target Commercial Availability: `99.9%`

---

## 3. Internal InnerOS LAN Continuity (Separation Rule)

- Commercial SaaS (`brain.innerchispa.us`) runs 100% independently in cloud with zero dependency on Intel `192.168.1.4` or AMD `192.168.1.5`.
- Internal InnerOS (`pcdoctor_swarm` on Intel/AMD) continues running on LAN during office internet outages using local persistent queues and safe post-reconnect sync.
- **No Split-Brain Rule:** A low-cost cloud VPS MUST NEVER be configured as a MongoDB write-arbiter for local InnerOS without formal quorum and fencing.
