# MULTITENANT_SECURITY.md — Isolation, Auth & Privacy Controls

**Correlation ID:** `INNEROS-BRAIN-CLOUD-20261201`

## 1. Mandatory Security Invariants (Verified in `tests/test_saas_mvp.py`)

1. **Server-Side Tenant Isolation:** Every database query (`documents`, `chunks`, `graph_nodes`, `graph_edges`, `connectors`, `conversations`, `audit_trail`) and file read (`storage/<tenant_id>/...`) binds `tenant_id` solely from the authenticated session or OAuth token. Any model- or client-supplied `tenant_id` is ignored.
2. **Fail-Closed Authentication & Zero URL Tokens:**
   - Unauthenticated requests to `/api/tenant/*`, `/api/admin/*`, and `/mcp` return `401 Unauthorized` with RFC 9728 `WWW-Authenticate` metadata.
   - Any `?token=` query parameter is unconditionally rejected with `400 Bad Request`.
   - Browser portal keeps session tokens strictly in JS closure memory (`0` usage of `localStorage`, `sessionStorage`, `document.cookie`, or `innerHTML`) and purges all DOM state on sign-out.
3. **OAuth 2.0 PKCE (`S256`) & Token Lifecycle:**
   - Dynamic Client Registration (`/oauth/register`) enforces `https://` or loopback `redirect_uri`.
   - Authorization codes are 300s TTL, single-use (replay returns `400`), and bound to PKCE `S256` `code_challenge`.
   - Refresh tokens rotate on every use (reusing an old refresh token returns `401`).
   - `/oauth/revoke` immediately invalidates tokens (`401`).
4. **Password Security & Recovery:** Salted PBKDF2-SHA256 (`120,000` iterations); password reset uses 15-minute single-use SHA-256 hashed tokens and revokes all active sessions upon reset.
5. **Superadmin Privacy Guard:** Platform `superadmin` (`innerchispa-system`) receives `403 Forbidden` if attempting to read tenant knowledge endpoints (`/api/tenant/documents`, etc.). Superadmin operates exclusively on governance metadata (`/api/admin/*`), and every intervention is logged in the SHA-256 audit chain.
6. **Zero Internal Data Exposure:** Commercial SaaS has zero network or DB connections to local `pcdoctor_swarm`, `InnerSpark-Enjambre-OS`, Intel `192.168.1.4`, or AMD `192.168.1.5`.
