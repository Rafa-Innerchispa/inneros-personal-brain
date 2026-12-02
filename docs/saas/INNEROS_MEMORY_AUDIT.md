# INNEROS_MEMORY_AUDIT.md — MongoDB Memory Fabric & 6-Client Audit

**Correlation ID:** `INNEROS-BRAIN-CLOUD-20261201`
**Audit Date (UTC):** `2026-12-02`
**Mode:** Strictly Read-Only (zero duplicate records created, zero automatic financial reconciliation).

---

## 1. MongoDB Topology (Intel `127.0.0.1:27017`, Docker `mongodb`)

| Database | Key Collections (Verified Counts) | Role |
| :--- | :--- | :--- |
| **`pcdoctor_swarm`** | `crm_parties` (1,164), `crm_identity_map` (1,751), `clients` (37), `client_hubs` (37), `contacts` (8,104), `contifico_documents` (6,115), `contifico_document_lines` (21,882), `contifico_personas` (1,168), `contifico_transactions` (7,470), `accounting_payables` (48,104), `communication_observation` (48,725), `communication_event` (7,444), `ralfia_memory_records` + `ralfia_memory_file_index` + `ralfia_memory_curator_checkpoint`, `ops_quote_drafts`, `ralfia_commercial_missions`, `audit_log` (191) | Primary InnerOS / PC Doctor operational memory & Contífico mirror |
| **`InnerSpark-Enjambre-OS`** | `Notion_SOPs` (2,496), `DB04_Clientes` (34), `DB27_Cotizaciones` (78), `DB38_LineasCotizacion` (341), `DB45_ReportesTecnicos` (21), `DB08_Proyectos` (21), `DB32_Facturas` (11), `DB25_Servicios` (15) | Mirrored Notion operational & commercial databases |
| **`hackathon_autopilot`** | `users` (8), `sessions` (6), `pending_approvals` (4), `codebases` (100) | Portal SSO users & sessions |
| **`inneros`** | `mcp_router_sessions` (6,262) | MCP Router Gateway sessions |

**Supporting Vector Store:** Qdrant (`127.0.0.1:6333`, Up 2 days on both Intel and AMD).
**Notion Live API:** `NOTION_API_TOKEN` not configured in local `.env` (audited via MongoDB mirror `InnerSpark-Enjambre-OS.Notion_SOPs` instead; live Notion sync pending token configuration).

---

## 2. Six-Client Canonical Memory Audit (Read-Only)

| Client | Canonical `party_id` Count | Canonical `quote_id`s (`ops_quote_drafts`) | Contífico Docs | Memory Records / Files | Notion Mirror (`InnerSpark-Enjambre-OS`) | Data Quality Finding |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **Aires del Batán** | **8** (`party_6a538b50…` etc.) | 0 | 10 (latest `15/07/2025`) | 269 records / 55 indexed files / 4 emails | `DB04`: 1, `DB27`: 1, `Notion_SOPs`: 4 | **High party fragmentation (8 party_ids)** — needs owner-reviewed alias merge rule (no auto-merge) |
| **Promarvi** | **1** (`party_6a538b57ef22fd5dd79e3f12`) | 0 | 1 (`16/11/2020`) | 1 email archive / 2 contacts | 0 | Sparse recent records in MongoDB/Notion mirror |
| **Gran Victoria** | **3** (`party_6a538b53…`, `55…`, `56…`) | 0 | 3 (latest `01/06/2023`) | 16 records / 3 indexed files | `DB04`: 1, `DB27`: 1, `DB38`: 14, `Notion_SOPs`: 26 | **3 party_ids**; quote lines live in Notion mirror (`DB38`) rather than `ops_quote_drafts` |
| **SOPAR** | **1** (`party_6a538b4eef22fd5dd79e2bf6`) | **4** (`quotedraft_6a98390e…`, `6aa181c3…`, `6aa181ea…`, `6aa18a13…`) | 0 matched directly | 73 records / 12 files / 1 commercial mission | `DB04`: 1, `DB27`: 6, `DB38`: 8, `DB45` (Tech Reports): 2, `Notion_SOPs`: 64 | **Richest canonical linkage** (`party_id` + `quote_id` + tech reports) |
| **Villablanca** | **1** (`party_6a538b4eef22fd5dd79e2c06`) | 0 | 1 persona | 1 field visit (`2026-08-14`) / 2 contacts | `DB04`: 1, `DB27`: 2, `DB38`: 2, `Notion_SOPs`: 24 | Clean single `party_id`; quotes present in Notion mirror (`DB27`) |
| **Ceibos Point** | **5** (`party_6a538b4f…`, `50…`, `55…`, `58…`, `59…`) | 0 | 21 (latest `10/11/2025`) | 179 records / 27 files / 5 emails | `Notion_SOPs`: 3 | **5 party_ids** across Contífico/CRM — needs canonical parent-party mapping |

---

## 3. Architectural Separation Rule (Section 9)

1. **Strict Firewall:** `pcdoctor_swarm` and `InnerSpark-Enjambre-OS` belong exclusively to **InnerOS Internal Memory Fabric** (PC Doctor / InnerChispa). They MUST **NEVER** be mounted, queried, or shared inside the multi-tenant **InnerChispa Cloud Second Brain SaaS** database.
2. **Cognee Role:** Cognee serves as a **derived semantic index & knowledge-graph projection** over canonical records (`party_id`, `quote_id`, `doc_id`, `source_sha256`) — NEVER as a second competing source of truth for financial or legal figures.
3. **Contradictory Financial Figures:** Preserve source provenance (`contifico_documents` vs `DB27_Cotizaciones` vs `ops_quote_drafts`) with explicit timestamps and conflict flags; never overwrite or auto-reconcile financial discrepancies without human approval.
