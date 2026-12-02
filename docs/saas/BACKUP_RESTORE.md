# BACKUP_RESTORE.md — Verified Backup & Disaster-Recovery Playbook

**Correlation ID:** `INNEROS-BRAIN-CLOUD-20261201`

## 1. Tested Recovery Paths (Verified in `tests/test_saas_mvp.py`)

| Path | Mechanism | Integrity Proof |
| :--- | :--- | :--- |
| **Tenant Portable Backup** | `POST /api/tenant/export` (`export_tenant_bundle`) | Per-document `sha256` + `bundle_sha256` + SHA-256 audit chain head |
| **Tenant DR Restore** | `store.restore_tenant_bundle(bundle)` into clean data dir | Rejects any corrupted byte (`400 Backup integrity mismatch`), re-indexes chunks & rebuilds knowledge graph |
| **Platform Full Snapshot** | `POST /api/admin/backup/snapshot` (`create_platform_backup_snapshot`) | Verifiable ZIP (`second_brain_saas.sqlite3` + `storage/*`) + SHA-256 logged in `innerchispa-system` audit chain |

## 2. Production Off-Site Encryption & Retention Checklist (Pre-Go-Live)
1. Encrypt snapshots before leaving cloud host (`age -r <owner_pubkey> -o snapshot.zip.age snapshot.zip`).
2. Ship encrypted archives to independent off-site object storage (e.g. Cloudflare R2 or Vultr Object Storage in separate region).
3. Run automated weekly restore drill into an ephemeral container and verify `verify_audit_chain()` + sample `fetch_document()` SHA-256 match.
4. Never connect the commercial SaaS backup pipeline to internal `pcdoctor_swarm` backups.
