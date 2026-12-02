# CUSTOMER_ONBOARDING.md — 12-Step Enterprise Customer Journey

**Correlation ID:** `INNEROS-BRAIN-CLOUD-20261201`

## Complete End-to-End Customer Journey (Automated & Verified in `tests/test_saas_mvp.py`)

1. **Create Organization:** InnerChispa Superadmin creates tenant (`POST /api/admin/orgs`) with plan limits (`cloud_essential`, `cloud_professional`, or `enterprise_private`).
2. **Invite Initial Admin:** Provisioned during org creation with `org_admin` role.
3. **Login:** Customer admin signs in at `https://brain.innerchispa.us` (`POST /api/auth/login`).
4. **Upload Fictional / Enterprise Documents:** Admin uploads Markdown/TXT/SOP files (`POST /api/tenant/documents` or multipart `/upload`) or configures Notion / Google Drive connectors.
5. **Processing & Deduplication:** Files are stored verbatim in isolated `storage/<tenant_id>/`, hashed with SHA-256 (deduplicating identical uploads), and split into indexed chunks.
6. **Knowledge Graph Generation:** Entities (`project`, `system`, `procedure`, `person_or_team`, `organization`, `document`) and relations are automatically extracted into the live interactive SVG graph.
7. **Grounded Query with Citations:** User asks a question (`POST /api/tenant/ask`) and receives grounded passages citing exact `doc_id` and `sha256` prefixes; clicking graph nodes opens verified source documents.
8. **Connect ChatGPT MCP (OAuth 2.0 PKCE):** Admin registers ChatGPT Custom MCP Connector pointing to `https://brain.innerchispa.us/mcp`, signs in on `/oauth/authorize`, and approves read-only scope `brain:read`.
9. **Query from ChatGPT:** ChatGPT invokes `search_knowledge`, `get_company_procedures`, `get_project_summary`, `get_entity_context`, `fetch_document`, `list_sources`, or `get_memory_status` strictly inside the customer's tenant.
10. **Invite Second Team Member:** Admin invites a `viewer` or `member` (`POST /api/tenant/users`); RBAC enforces read-only vs write access server-side.
11. **Export Verified Backup:** Admin triggers `POST /api/tenant/export` to receive a SHA-256-sealed tenant bundle.
12. **Restore Verification:** Bundle can be restored into a clean cloud instance with full SHA-256 verification and intact graph/audit chain.
