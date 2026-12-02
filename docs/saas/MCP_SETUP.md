# MCP_SETUP.md — Commercial Read-Only MCP for ChatGPT Business / Pro

**Correlation ID:** `INNEROS-BRAIN-CLOUD-20261201`
**Reference:** https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt

---

## 1. Security Architecture

- **Dedicated Commercial Surface:** Separate HTTPS endpoint (`https://brain.innerchispa.us/mcp`) — NEVER exposes internal InnerOS/Ralfi IA global tools (`8102`/`8250`) or PC Doctor data.
- **OAuth 2.0 Mandatory:** Exposes RFC 9728 Protected Resource Metadata (`/.well-known/oauth-protected-resource`) and OAuth 2.0 Authorization Server Metadata (`/.well-known/oauth-authorization-server`) with token issuance, expiration, refresh, revocation, audience (`aud`), and scope (`brain:read`) enforcement.
- **Server-Derived Tenant Binding:** Every tool call extracts `tenant_id` solely from the verified OAuth token. Any `tenant_id` argument passed by the LLM is ignored/rejected.
- **Read-Only v1 Scope (7 Tools):**
  1. `search_knowledge` — Grounded full-text/semantic search with document citations.
  2. `fetch_document` — Fetch full text & SHA-256 provenance of an authorized tenant document.
  3. `list_sources` — List indexed sources, sync status, and counts for the tenant.
  4. `get_entity_context` — Explore a knowledge graph entity, its connected neighbors, and supporting documents.
  5. `get_project_summary` — Summarize project entities and linked documentation for the tenant.
  6. `get_company_procedures` — Retrieve tenant SOPs and procedures with source references.
  7. `get_memory_status` — Report tenant document counts, graph nodes/edges, quota usage, and audit chain integrity.

---

## 2. Customer Admin Setup Guide (ChatGPT Business / Pro)

1. Sign in to **InnerChispa Second Brain** (`https://brain.innerchispa.us`) as an Organization Admin.
2. Navigate to **ChatGPT MCP** → click **Generate OAuth Client / Connect ChatGPT** (or complete OAuth authorization directly from ChatGPT Connectors).
3. In ChatGPT (**Settings → Connectors / Apps → Create Custom MCP Connector**):
   - **Name:** `InnerChispa Second Brain`
   - **MCP Server URL:** `https://brain.innerchispa.us/mcp`
   - **Authentication:** `OAuth`
4. Complete the InnerChispa OAuth login screen with your organization credentials and approve `brain:read` scope.
5. Verify by asking ChatGPT: *"Call `get_memory_status` and list our company procedures with citations."*
6. To disconnect immediately, click **Revoke Token** in the Second Brain portal — subsequent ChatGPT calls immediately receive `HTTP 401`.

> **Distribution Readiness Note:** Architecture and metadata are structured for future submission to the ChatGPT Apps/Connectors ecosystem; this product is **not** claimed to be approved or published in the OpenAI directory yet.
