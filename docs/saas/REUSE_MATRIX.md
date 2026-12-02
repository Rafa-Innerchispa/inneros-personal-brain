# REUSE_MATRIX.md — InnerChispa Cloud Second Brain SaaS

**Correlation ID:** `INNEROS-BRAIN-CLOUD-20261201`
**Audit Date (UTC):** `2026-12-02`
**Policy:** Zero rewrite from scratch; zero mutations to frozen hackathon repositories.

---

## 1. Repository & Component Reuse Matrix

| Component / Repository | Verified Location | Lifecycle / Status | Reusable Assets | Commercial SaaS Action |
| :--- | :--- | :--- | :--- | :--- |
| **`inneros-personal-brain`** | `/home/rlopez/inneros/inneros_core/workspaces/inneros-personal-brain` (HEAD `aa71fbb`) | **ACTIVE (Living Product)** | `CogneeMcpMemoryAdapter`, `CogneeCloudMemoryAdapter`, `CogneeMemoryAdapter`, `memory_curator.py`, `memory_fabric.py`, FastAPI app, static UI | **Primary base** (isolated branch `feat/second-brain-saas-cloud-p0-p1`) |
| **`inneros-personal-brain-battle-2026`** | `/home/rlopez/projects/inneros-personal-brain-battle-2026` | **FROZEN (Hackathon)** | Reference snapshot only | **DO NOT MODIFY** |
| **`30x-enterprise-second-brain-2026`** | `/home/rlopez/inneros/inneros_core/workspaces/30x-enterprise-second-brain-2026` | **FROZEN (30X Makers)** | `DocumentChunker`, `GroundedSearchEngine`, `AuditLedger` (SHA-256 tamper-evident chain), 9-view Enterprise SaaS UI architecture (`Overview`, `Ask Brain`, `KB`, `Graph`, `Diag`, `Onboarding`, `Handoff`, `Memory`, `Integrations`) | **Reuse patterns & logic** in new isolated `saas/` module; **DO NOT MODIFY** hackathon repo |
| **`innerops-agentic-platform`** | `/home/rlopez/inneros/inneros_core/platform` | **ACTIVE (Internal Core)** | `auth_server.py` (`ralfia-auth.service` `:8103`), `oauth_store.py`, `oauth_metadata.py` (ChatGPT PRM/OAuth 2.0), `control_center.py` (fail-closed RBAC, SHA-256 audit chain, no-URL-token middleware), `document_vault.py`, `memory_record_schema.py`, `memory_record_store.py` | **Reuse auth/OAuth/RBAC/vault designs**; NEVER expose internal global MCP or PC Doctor data to SaaS tenants |
| **`inneros-mcp-router-gateway`** | `/home/rlopez/inneros/inneros_core/services/mcp-router-gateway` (`:8250`) | **ACTIVE (Internal Gateway)** | OAuth passthrough + PRM metadata + profile scoping (`profiles.json`) | **Pattern reference** for dedicated commercial read-only SaaS MCP server (`7` tools) |
| **`inneros-cognee-mcp.service`** | Docker `cognee/cognee-mcp:main` (`127.0.0.1:8241`) | **PARTIAL (Installed, disabled)** | Official Cognee MCP container & graph/semantic memory runtime | **Optional semantic/graph backend** (pluggable adapter; SaaS MVP ships standalone SQLite/Mongo + built-in entity-relation graph so it runs on lightweight cloud VPS without heavy containers) |
| **`innerspark-workforce-ai`** | `/home/rlopez/inneros/inneros_core/workspaces/innerspark-workforce-ai` | **ACTIVE (FEMAR / NativeBuilder)** | Multi-org superadmin bootstrap (`seed_superadmin.cjs`), role management, Docker + nginx + Cloud Build patterns | **Reuse org/admin UX patterns** for InnerChispa Admin Console |
| **`innerspark-workforce-connect`** | `/home/rlopez/projects/innerspark-workforce-connect` | **ACTIVE (Integration)** | Incremental pull + deduplication connector pattern | **Reuse connector sync-state pattern** |
| **`creatorcore-website`** | `/home/rlopez/inneros/inneros_core/workspaces/creatorcore-website` | **ACTIVE (Private Design System)** | One Spark V5 / CreatorCore dark graphite palette (`#0b111c`, `#a4e4de` teal, `#ef9e8a` coral, `Space Grotesk` + `JetBrains Mono`, glass panels) | **Visual design baseline** for commercial Second Brain Portal |
| **`inneros-vultr-agent-rush`** | `Rafa-Innerchispa/inneros-vultr-agent-rush` (deployed at `https://vultr.innerchispa.us/`) | **DEPLOYED (Hackathon)** | Caddy TLS (HTTP/2+3) + Uvicorn reverse proxy pattern, strict CSP/security headers, public-demo vs private-auth separation | **DO NOT MODIFY / DO NOT OVERLOAD** existing hackathon app |

---

## 2. Connector Classification Matrix (Section 8)

| Connector | Existing Implementation | Status | MVP Priority | Notes |
| :--- | :--- | :--- | :---: | :--- |
| **Direct Document Upload** | `document_vault.py`, `30x/.../chunker.py` | **AVAILABLE** | **P1 (MVP)** | Implemented natively in SaaS MVP with SHA-256 provenance, chunking, and graph extraction |
| **Google Drive** | `ralfia-memory-curator-drive.service`, `rclone` (`Ralphi-IA-Gdrive:`) | **AVAILABLE (Internal)** / **PARTIAL (Multi-Tenant OAuth)** | **P1/P2 (MVP)** | Needs per-tenant Google OAuth consent flow for commercial customers |
| **Notion** | `notion_bridge.py`, `ralfia-memory-curator-notion@.service`, `InnerSpark-Enjambre-OS.Notion_SOPs` | **PARTIAL** (`NOTION_API_TOKEN` unset in local `.env`) | **P1/P2 (MVP)** | Schema + incremental cursor ready; needs per-tenant OAuth token |
| **Contífico** | `contifico_accounting_sync.py`, `contifico_analytics.py`, `contifico_entities.py` | **AVAILABLE (Internal PC Doctor only)** | **Internal / Enterprise** | Strictly isolated to InnerOS internal memory fabric; NEVER shared with SaaS tenants |
| **WhatsApp** | `whatsapp_evolution_parse.py`, `whatsapp_message_ledger.py` (Evolution API) | **AVAILABLE (Internal)** | **Post-MVP** | Requires per-tenant WhatsApp Business API authorization |
| **Gmail / Email Archive** | `email_archive` + `email_messages` in MongoDB, `sync_email_archive` | **PARTIAL** | **Post-MVP** | Needs per-tenant OAuth (Google Workspace) |
| **Outlook / Microsoft 365** | None deployed yet | **PENDING** | **Post-MVP** | Requires Azure AD / Graph OAuth app |
| **PST Archives** | `ralfia-ingest-pst@.service` (Intel `readpst` workers) | **AVAILABLE (Internal Batch)** | **Enterprise Private** | Heavy offline ingest; suitable for Enterprise Private tier |
| **GitHub** | `local_github_plane.py`, `gh` CLI | **AVAILABLE (Internal)** | **Post-MVP** | Easy per-tenant GitHub App connector in Cloud Professional |
