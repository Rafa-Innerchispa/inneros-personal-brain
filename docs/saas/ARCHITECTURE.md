# ARCHITECTURE.md & MULTITENANT_SECURITY.md — InnerChispa Cloud Second Brain SaaS

**Correlation ID:** `INNEROS-BRAIN-CLOUD-20261201`
**Target Hostname (Pending DNS Confirmation):** `brain.innerchispa.us`

---

## 1. Cloud-Native Decoupled Architecture (Zero Dependency on Local Intel 1.4 / AMD 1.5)

```mermaid
flowchart LR
  Client["Customer Browser (One Spark V5 Portal)"] --> Proxy["Caddy TLS / Reverse Proxy"]
  ChatGPT["ChatGPT Business / Pro (OAuth 2.0 MCP)"] --> Proxy
  Proxy --> Auth["Auth & OAuth 2.0 Service (JWT/Opaque + RBAC)"]
  Proxy --> API["Enterprise Second Brain API (FastAPI)"]
  Proxy --> MCP["Commercial Read-Only MCP (/mcp)"]
  API --> Store["Durable Raw Document Store (SHA-256 per tenant)"]
  API --> DB["Tenant-Isolated Metadata, Chunks, Audit Chain & Events"]
  API --> Graph["Knowledge Graph & Semantic Search Engine (Built-in + Optional Cognee Adapter)"]
  MCP --> Auth
  MCP --> DB
  MCP --> Graph
```

### Ten Logical Services
1. **Customer Web Portal (`saas/ui/`):** One Spark V5 / CreatorCore-grade dark UI covering all 15 commercial workflows (Login, Access Recovery, Onboarding, Dashboard, Interactive Knowledge Graph, Smart Search, Documents & Sources, Conversations, Users & Roles, Connectors, ChatGPT MCP Setup, Sync Status, Plan Usage, Audit & Export, Support).
2. **Enterprise API (`saas/app.py`):** Stateless FastAPI service enforcing server-side `tenant_id` scoping on every query and mutation.
3. **Auth & OAuth 2.0 Service (`saas/auth.py`):** Per-tenant salted PBKDF2-SHA256 passwords, short-lived signed/opaque session tokens, OAuth 2.0 authorization code + PKCE + refresh/revoke flow for ChatGPT MCP, strict RBAC (`superadmin`, `org_admin`, `member`, `viewer`).
4. **Commercial Read-Only MCP (`saas/mcp_server.py`):** Dedicated HTTPS JSON-RPC/Streamable-HTTP MCP exposing ONLY 7 read-only tools (`search_knowledge`, `fetch_document`, `list_sources`, `get_entity_context`, `get_project_summary`, `get_company_procedures`, `get_memory_status`). Derives `tenant_id` **exclusively** from the authenticated OAuth/Bearer principal — any model-supplied `tenant_id` parameter is ignored/rejected.
5. **Durable Document Storage (`saas/storage.py`):** Per-tenant isolated directories (`storage/<tenant_id>/<doc_id>_<sha256>`) storing original uploaded files verbatim with immutable SHA-256 references stored in the database.
6. **Persistence & Event Store (`saas/store.py`):** SQLite WAL (MVP / single-node VPS) with clean repository interface portable to MongoDB / PostgreSQL for multi-node scale.
7. **Semantic & Knowledge Graph Engine (`saas/graph_engine.py`):** Deterministic document chunking, TF-IDF/BM25 grounded retrieval with exact document/chunk citations, and real entity-relation extraction (people, projects, systems, procedures, documents) producing a live navigable graph — with pluggable adapter hook for Cognee when deployed on larger compute.
8. **Async Processing:** Background ingestion worker queue with explicit job states (`QUEUED` → `PROCESSING` → `INDEXED` / `FAILED`).
9. **Tamper-Evident Audit Trail:** Per-tenant SHA-256 hash-chained audit ledger (`prev_hash` → `hash`) recording logins, uploads, queries, MCP tool calls, role changes, exports, and admin interventions.
10. **Backup & Restore (`saas/backup.py`):** Tenant-scoped JSON/ZIP export and full database + document store snapshot/restore verification with SHA-256 manifests.

---

## 2. Multi-Tenant Security Invariants

- **Server-Side Enforcement Only:** Every SQL/storage lookup includes `WHERE tenant_id = ?` bound to the authenticated session/OAuth token. Frontend filters are cosmetic only.
- **No Cross-Tenant Leakage:** Verified by automated isolation tests between two fictional organizations (`org-helios`, `org-meridian`): Tenant A cannot read, search, graph-traverse, fetch, export, or MCP-query Tenant B's documents or entities (`403`/`404`).
- **No Internal Data Exposure:** Zero connection to local `pcdoctor_swarm`, `InnerSpark-Enjambre-OS`, Intel `192.168.1.4`, or AMD `192.168.1.5`.
- **Fail-Closed Auth & Zero URL Tokens:** Missing/invalid tokens return `401`; `?token=` in query string is unconditionally rejected with `400`.
- **Admin Governance:** InnerChispa `superadmin` can manage orgs, plans, limits, suspension, health, and backups — without indiscriminate browsing of tenant document bodies; every administrative action is logged in the SHA-256 audit chain.

---

## 3. Commercial Tiers & Continuity Targets (Subject to Measurement)

| Tier | Tenancy Model | Included Capabilities | Pricing Status |
| :--- | :--- | :--- | :--- |
| **Cloud Essential** | Shared cloud with strict logical isolation | Managed portal, direct doc upload, grounded search, interactive graph, read-only ChatGPT MCP | **Not published** — pending live unit-cost validation |
| **Cloud Professional** | Shared cloud + higher quotas | Multi-department RBAC, Google Drive + Notion incremental sync, audit exports, webhooks | **Not published** — pending live unit-cost validation |
| **Enterprise Private** | Dedicated cloud VPS or on-premise (optional local AMD/Qwen) | Dedicated DB/storage, PST/Contífico/custom connectors, custom retention & SLA | **Custom quote** |

- **Engineering Continuity Targets (NOT contractual SLAs until measured):** Critical RPO `5 min`, Critical RTO `15 min`, Target Availability `99.9%`.
- **Internal InnerOS LAN Continuity:** Local Intel/AMD continue operating independently on LAN if office internet drops; cheap cloud VPS is NEVER promoted to write-arbiter for local MongoDB without formal quorum/fencing.
