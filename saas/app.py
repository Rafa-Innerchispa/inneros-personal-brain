"""InnerChispa Cloud Second Brain SaaS — FastAPI Application + Commercial Read-Only MCP.

- Customer Portal & Enterprise REST API (strict server-side tenant_id isolation)
- InnerChispa Superadmin Console (metadata/lifecycle only — zero indiscriminate raw doc access)
- Dedicated Commercial Read-Only MCP (/mcp) with OAuth 2.0 discovery & 7 scoped read-only tools
- Unconditional fail-closed auth & URL ?token= rejection (HTTP 400)
"""

from __future__ import annotations

import html
import os
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Body, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from saas.core import ROLE_RANK, SaaSError, SecondBrainSaaSStore, now_iso

UI_DIR = Path(__file__).resolve().parent / "ui"

MCP_TOOLS_SPEC: List[Dict[str, Any]] = [
    {
        "name": "search_knowledge",
        "description": "Search your organization's indexed documents and return grounded excerpts with SHA-256 source citations (read-only).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Natural language search query"},
                "top_k": {"type": "integer", "default": 5, "minimum": 1, "maximum": 15},
            },
            "required": ["query"],
        },
    },
    {
        "name": "fetch_document",
        "description": "Retrieve full verified text and SHA-256 provenance of a single document belonging to your organization (read-only).",
        "inputSchema": {
            "type": "object",
            "properties": {"doc_id": {"type": "string"}},
            "required": ["doc_id"],
        },
    },
    {
        "name": "list_sources",
        "description": "List authorized document sources, connectors, and sync status for your organization (read-only).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_entity_context",
        "description": "Inspect a knowledge-graph entity, its connected neighbors, and supporting document IDs (read-only).",
        "inputSchema": {
            "type": "object",
            "properties": {"entity": {"type": "string"}},
            "required": ["entity"],
        },
    },
    {
        "name": "get_project_summary",
        "description": "Summarize project entities and supporting documents indexed in your organization's Second Brain (read-only).",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string", "default": ""}},
        },
    },
    {
        "name": "get_company_procedures",
        "description": "Retrieve Standard Operating Procedures (SOPs), runbooks, and policies indexed for your organization (read-only).",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string", "default": ""}},
        },
    },
    {
        "name": "get_memory_status",
        "description": "Return document count, knowledge-graph statistics, plan quota usage, and SHA-256 audit chain integrity (read-only).",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


class LoginBody(BaseModel):
    email: str
    password: str


class CreateOrgBody(BaseModel):
    tenant_id: str
    name: str
    plan: str = "cloud_essential"
    admin_email: Optional[str] = None
    admin_name: Optional[str] = None
    admin_password: Optional[str] = None


class OrgStatusBody(BaseModel):
    status: str


class InviteUserBody(BaseModel):
    email: str
    full_name: str = ""
    role: str = "member"
    password: str


class UploadDocJsonBody(BaseModel):
    title: str
    filename: str = "document.md"
    content: str
    doc_type: str = "document"
    source_type: str = "direct_upload"


class AskBody(BaseModel):
    question: str
    top_k: int = Field(4, ge=1, le=12)


class OAuthMintBody(BaseModel):
    ttl_seconds: int = Field(3600, ge=60, le=86400)


class RevokeBody(BaseModel):
    token: str


def _extract_bearer(authorization: Optional[str], x_token: Optional[str]) -> Optional[str]:
    if x_token and x_token.strip():
        return x_token.strip()
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return None


def create_saas_app(
    data_dir: Optional[str | Path] = None,
    *,
    public_base_url: str = "https://brain.innerchispa.us",
) -> FastAPI:
    resolved_dir = Path(
        data_dir
        or os.environ.get("INNERCHISPA_SAAS_DATA_DIR")
        or (Path.home() / ".local" / "share" / "innerchispa_second_brain_saas")
    )
    store = SecondBrainSaaSStore(resolved_dir)
    base_url = public_base_url.rstrip("/")

    app = FastAPI(
        title="InnerChispa Cloud — Second Brain SaaS",
        description="Cloud-native multi-tenant enterprise Second Brain, interactive knowledge graph, and read-only ChatGPT OAuth MCP.",
        version="1.0.0-p1",
    )
    app.state.store = store

    @app.middleware("http")
    async def security_middleware(request: Request, call_next):
        if "token" in request.query_params:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"detail": "Insecure access rejected: authentication tokens in URL query parameters are forbidden."},
            )
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    def require_auth(
        authorization: Optional[str],
        x_token: Optional[str],
        *,
        min_role: str = "viewer",
        required_scope: Optional[str] = None,
        allow_superadmin_tenant_ops: bool = False,
    ) -> Dict[str, Any]:
        raw = _extract_bearer(authorization, x_token)
        if not raw:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Unauthorized: missing Bearer token.",
                headers={"WWW-Authenticate": f'Bearer resource_metadata="{base_url}/.well-known/oauth-protected-resource"'},
            )
        try:
            principal = store.authenticate_token(raw, required_scope=required_scope)
        except SaaSError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)
        if ROLE_RANK.get(principal["role"], 0) < ROLE_RANK.get(min_role, 99):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"Forbidden: role {principal['role']!r} lacks {min_role!r}")
        if not allow_superadmin_tenant_ops and principal["role"] == "superadmin" and principal["tenant_id"] == "innerchispa-system":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Privacy guard: platform superadmin cannot access private tenant knowledge endpoints indiscriminately.",
            )
        return principal

    # ------------------------------------------------------------------
    # Liveness & OAuth 2.0 / MCP Discovery (RFC 9728 / RFC 8414)
    # ------------------------------------------------------------------

    @app.get("/api/livez")
    def livez() -> Dict[str, Any]:
        return {"status": "ok", "service": "innerchispa-second-brain-saas", "cloud_independent": True}

    @app.get("/.well-known/oauth-protected-resource")
    def oauth_prm() -> Dict[str, Any]:
        return {
            "resource": f"{base_url}/mcp",
            "authorization_servers": [base_url],
            "scopes_supported": ["brain:read"],
            "bearer_methods_supported": ["header"],
        }

    @app.get("/.well-known/oauth-authorization-server")
    def oauth_as_meta() -> Dict[str, Any]:
        return {
            "issuer": base_url,
            "authorization_endpoint": f"{base_url}/oauth/authorize",
            "token_endpoint": f"{base_url}/oauth/token",
            "registration_endpoint": f"{base_url}/oauth/register",
            "revocation_endpoint": f"{base_url}/oauth/revoke",
            "scopes_supported": ["brain:read"],
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
        }

    @app.post("/oauth/register", status_code=status.HTTP_201_CREATED)
    def oauth_register(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        try:
            return store.register_oauth_client(
                client_name=str(payload.get("client_name") or "ChatGPT MCP Client"),
                redirect_uris=list(payload.get("redirect_uris") or []),
            )
        except SaaSError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    @app.get("/oauth/authorize", response_class=HTMLResponse)
    def oauth_authorize_form(
        client_id: str = Query(...),
        redirect_uri: str = Query(...),
        code_challenge: str = Query(...),
        code_challenge_method: str = Query("S256"),
        scope: str = Query("brain:read"),
        state: str = Query(""),
        response_type: str = Query("code"),
    ) -> HTMLResponse:
        if response_type != "code":
            raise HTTPException(status_code=400, detail="Only response_type=code is supported")
        try:
            cli = store.get_oauth_client(client_id)
        except SaaSError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)
        if redirect_uri not in cli["redirect_uris"]:
            raise HTTPException(status_code=400, detail="Unregistered redirect_uri")
        e = html.escape
        page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Authorize {e(cli['client_name'])}</title>
<style>body{{background:#0b111c;color:#edf2f8;font-family:system-ui,sans-serif;display:grid;place-items:center;min-height:100vh;margin:0}}
.box{{max-width:440px;width:92%;background:#101a28;border:1px solid #233344;border-radius:14px;padding:24px}}
label{{display:block;font-size:13px;color:#9eb0c2;margin:10px 0 4px}}input{{width:100%;padding:9px;border-radius:8px;border:1px solid #233344;background:#090f19;color:#edf2f8}}
button{{margin-top:16px;width:100%;padding:10px;border-radius:8px;border:1px solid #a4e4de;background:#1f4f61;color:#edf2f8;font-weight:600;cursor:pointer}}</style></head>
<body><form class="box" method="post" action="/oauth/authorize">
<h2>Authorize {e(cli['client_name'])}</h2>
<p style="color:#9eb0c2;font-size:13px">Read-only access (<code>brain:read</code>) strictly scoped to your organization's Second Brain.</p>
<input type="hidden" name="client_id" value="{e(client_id)}">
<input type="hidden" name="redirect_uri" value="{e(redirect_uri)}">
<input type="hidden" name="code_challenge" value="{e(code_challenge)}">
<input type="hidden" name="code_challenge_method" value="{e(code_challenge_method)}">
<input type="hidden" name="scope" value="{e(scope)}">
<input type="hidden" name="state" value="{e(state)}">
<label>Organization Email</label><input name="email" type="email" required>
<label>Password</label><input name="password" type="password" required>
<button type="submit">Approve Read-Only MCP Access</button>
</form></body></html>"""
        return HTMLResponse(page)

    @app.post("/oauth/authorize")
    def oauth_authorize_submit(
        client_id: str = Form(...),
        redirect_uri: str = Form(...),
        code_challenge: str = Form(...),
        code_challenge_method: str = Form("S256"),
        scope: str = Form("brain:read"),
        state: str = Form(""),
        email: str = Form(...),
        password: str = Form(...),
    ):
        try:
            login_res = store.login(email, password)
            principal = login_res["user"]
            code = store.create_oauth_auth_code(
                client_id=client_id,
                redirect_uri=redirect_uri,
                scope=scope,
                code_challenge=code_challenge,
                code_challenge_method=code_challenge_method,
                principal=principal,
            )
            sep = "&" if "?" in redirect_uri else "?"
            qs = urllib.parse.urlencode({"code": code, **({"state": state} if state else {})})
            return RedirectResponse(url=f"{redirect_uri}{sep}{qs}", status_code=status.HTTP_302_FOUND)
        except SaaSError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    @app.post("/oauth/token")
    async def oauth_token_exchange(request: Request) -> Dict[str, Any]:
        ctype = (request.headers.get("content-type") or "").lower()
        if "application/json" in ctype:
            data = await request.json()
        else:
            form = await request.form()
            data = dict(form)
        grant_type = str(data.get("grant_type") or "")
        client_id = str(data.get("client_id") or "")
        try:
            if grant_type == "authorization_code":
                return store.exchange_oauth_code(
                    client_id=client_id,
                    code=str(data.get("code") or ""),
                    redirect_uri=str(data.get("redirect_uri") or ""),
                    code_verifier=str(data.get("code_verifier") or ""),
                    audience=f"{base_url}/mcp",
                )
            if grant_type == "refresh_token":
                return store.refresh_oauth_token(
                    client_id=client_id,
                    refresh_token=str(data.get("refresh_token") or ""),
                    audience=f"{base_url}/mcp",
                )
            raise SaaSError(400, f"Unsupported grant_type {grant_type!r}")
        except SaaSError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    # ------------------------------------------------------------------
    # Auth, Access Recovery & Session Endpoints
    # ------------------------------------------------------------------

    @app.post("/api/auth/login")
    def api_login(body: LoginBody) -> Dict[str, Any]:
        try:
            return store.login(body.email, body.password)
        except SaaSError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    @app.post("/api/auth/recovery/request")
    def api_recovery_request(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        return store.request_password_recovery(str(payload.get("email") or ""))

    @app.post("/api/auth/recovery/confirm")
    def api_recovery_confirm(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        try:
            return store.confirm_password_recovery(
                email=str(payload.get("email") or ""),
                recovery_token=str(payload.get("recovery_token") or ""),
                new_password=str(payload.get("new_password") or ""),
            )
        except SaaSError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/auth/me")
    def api_me(
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        return require_auth(authorization, x_token, min_role="viewer", allow_superadmin_tenant_ops=True)

    @app.post("/api/auth/mcp-token")
    def api_mint_mcp_token(
        body: OAuthMintBody = Body(default_factory=OAuthMintBody),
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="org_admin")
        try:
            return store.issue_oauth_mcp_token(principal=p, audience=f"{base_url}/mcp", scope="brain:read", ttl_seconds=body.ttl_seconds)
        except SaaSError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    @app.post("/oauth/revoke")
    def api_revoke(
        body: RevokeBody,
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="viewer", allow_superadmin_tenant_ops=True)
        return store.revoke_token(body.token, actor=p["email"], actor_role=p["role"])

    # ------------------------------------------------------------------
    # InnerChispa Platform Superadmin Console (Governance Only)
    # ------------------------------------------------------------------

    @app.get("/api/admin/orgs")
    def admin_list_orgs(
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        require_auth(authorization, x_token, min_role="superadmin", allow_superadmin_tenant_ops=True)
        return {"observed_at": now_iso(), "organizations": store.list_organizations_admin()}

    @app.post("/api/admin/orgs", status_code=status.HTTP_201_CREATED)
    def admin_create_org(
        body: CreateOrgBody,
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="superadmin", allow_superadmin_tenant_ops=True)
        try:
            org = store.create_organization(
                tenant_id=body.tenant_id,
                name=body.name,
                plan=body.plan,
                actor=p["email"],
                actor_role=p["role"],
            )
            admin_user = None
            if body.admin_email and body.admin_password:
                admin_user = store.invite_user(
                    tenant_id=org["tenant_id"],
                    email=body.admin_email,
                    full_name=body.admin_name or "Organization Admin",
                    role="org_admin",
                    password=body.admin_password,
                    actor=p["email"],
                    actor_role=p["role"],
                )
            return {"organization": org, "initial_admin": admin_user}
        except SaaSError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    @app.post("/api/admin/orgs/{tenant_id}/status")
    def admin_set_org_status(
        tenant_id: str,
        body: OrgStatusBody,
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="superadmin", allow_superadmin_tenant_ops=True)
        try:
            return store.set_org_status(tenant_id=tenant_id, new_status=body.status, actor=p["email"], actor_role=p["role"])
        except SaaSError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    # ------------------------------------------------------------------
    # Tenant-Scoped Customer Portal APIs (Server-Derived tenant_id ONLY)
    # ------------------------------------------------------------------

    @app.get("/api/tenant/overview")
    def tenant_overview(
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="viewer")
        return store.get_tenant_status(p["tenant_id"])

    @app.get("/api/tenant/users")
    def tenant_list_users(
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="org_admin")
        return {"tenant_id": p["tenant_id"], "users": store.list_users(p["tenant_id"])}

    @app.post("/api/tenant/users", status_code=status.HTTP_201_CREATED)
    def tenant_invite_user(
        body: InviteUserBody,
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="org_admin")
        try:
            return store.invite_user(
                tenant_id=p["tenant_id"],
                email=body.email,
                full_name=body.full_name,
                role=body.role,
                password=body.password,
                actor=p["email"],
                actor_role=p["role"],
            )
        except SaaSError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    @app.get("/api/tenant/documents")
    def tenant_list_docs(
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="viewer")
        return {"tenant_id": p["tenant_id"], "documents": store.list_documents(p["tenant_id"])}

    @app.post("/api/tenant/documents", status_code=status.HTTP_201_CREATED)
    def tenant_upload_doc_json(
        body: UploadDocJsonBody,
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="member")
        try:
            return store.upload_document(
                tenant_id=p["tenant_id"],
                title=body.title,
                filename=body.filename,
                content_bytes=body.content.encode("utf-8"),
                doc_type=body.doc_type,
                source_type=body.source_type,
                actor=p["email"],
                actor_role=p["role"],
            )
        except SaaSError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    @app.post("/api/tenant/documents/upload", status_code=status.HTTP_201_CREATED)
    async def tenant_upload_doc_multipart(
        file: UploadFile = File(...),
        title: str = Form(""),
        doc_type: str = Form("document"),
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="member")
        raw = await file.read()
        try:
            return store.upload_document(
                tenant_id=p["tenant_id"],
                title=title or (file.filename or "Uploaded document"),
                filename=file.filename or "upload.txt",
                content_bytes=raw,
                doc_type=doc_type,
                source_type="direct_upload",
                content_type=file.content_type or "text/plain",
                actor=p["email"],
                actor_role=p["role"],
            )
        except SaaSError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    @app.get("/api/tenant/documents/{doc_id}")
    def tenant_fetch_doc(
        doc_id: str,
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="viewer")
        try:
            return store.fetch_document(p["tenant_id"], doc_id)
        except SaaSError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    @app.post("/api/tenant/ask")
    def tenant_ask(
        body: AskBody,
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="viewer")
        return store.ask_brain(
            tenant_id=p["tenant_id"],
            user_id=p["user_id"],
            actor=p["email"],
            actor_role=p["role"],
            question=body.question,
            top_k=body.top_k,
        )

    @app.get("/api/tenant/graph")
    def tenant_graph(
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="viewer")
        return store.get_graph(p["tenant_id"])

    @app.get("/api/tenant/audit")
    def tenant_audit(
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="org_admin")
        return {
            "tenant_id": p["tenant_id"],
            "chain": store.verify_audit_chain(p["tenant_id"]),
            "events": store.list_audit(p["tenant_id"], limit=50),
        }

    @app.post("/api/tenant/export")
    def tenant_export(
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="org_admin")
        return store.export_tenant_bundle(tenant_id=p["tenant_id"], actor=p["email"], actor_role=p["role"])

    @app.get("/api/tenant/onboarding")
    def tenant_onboarding(
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="viewer")
        return store.get_onboarding_checklist(p["tenant_id"])

    @app.post("/api/tenant/connectors/{provider}/configure")
    def tenant_configure_connector(
        provider: str,
        payload: Dict[str, Any] = Body(...),
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="org_admin")
        try:
            return store.configure_connector(
                tenant_id=p["tenant_id"],
                provider=provider,
                authorized_scope=str(payload.get("authorized_scope") or "read_only"),
                source_refs=list(payload.get("source_refs") or []),
                actor=p["email"],
                actor_role=p["role"],
            )
        except SaaSError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    @app.post("/api/tenant/connectors/{provider}/sync")
    def tenant_sync_connector(
        provider: str,
        payload: Dict[str, Any] = Body(...),
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="member")
        try:
            return store.sync_connector_items(
                tenant_id=p["tenant_id"],
                provider=provider,
                items=list(payload.get("items") or []),
                actor=p["email"],
                actor_role=p["role"],
            )
        except SaaSError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    @app.get("/api/tenant/support")
    def tenant_list_support(
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="viewer")
        return {"tenant_id": p["tenant_id"], "tickets": store.list_support_tickets(p["tenant_id"])}

    @app.post("/api/tenant/support", status_code=status.HTTP_201_CREATED)
    def tenant_create_support(
        payload: Dict[str, Any] = Body(...),
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="viewer")
        return store.create_support_ticket(
            tenant_id=p["tenant_id"],
            subject=str(payload.get("subject") or "Support Request"),
            message=str(payload.get("message") or ""),
            severity=str(payload.get("severity") or "P3"),
            actor=p["email"],
            actor_role=p["role"],
        )

    @app.post("/api/admin/orgs/{tenant_id}/plan")
    def admin_update_plan(
        tenant_id: str,
        payload: Dict[str, Any] = Body(...),
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="superadmin", allow_superadmin_tenant_ops=True)
        try:
            return store.update_org_plan(
                tenant_id=tenant_id,
                plan=str(payload.get("plan") or ""),
                actor=p["email"],
                actor_role=p["role"],
            )
        except SaaSError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    @app.get("/api/admin/health")
    def admin_platform_health(
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        require_auth(authorization, x_token, min_role="superadmin", allow_superadmin_tenant_ops=True)
        orgs = store.list_organizations_admin()
        return {
            "status": "healthy",
            "cloud_independent": True,
            "observed_at": now_iso(),
            "tenants_total": len(orgs),
            "tenants_active": sum(1 for o in orgs if o["status"] == "active"),
            "open_support_tickets": len([t for t in store.list_support_tickets() if t["status"] == "open"]),
            "platform_audit_chain": store.verify_audit_chain("innerchispa-system"),
        }

    @app.get("/api/admin/support")
    def admin_list_support(
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        require_auth(authorization, x_token, min_role="superadmin", allow_superadmin_tenant_ops=True)
        return {"tickets": store.list_support_tickets()}

    @app.post("/api/admin/backup/snapshot")
    def admin_backup_snapshot(
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="superadmin", allow_superadmin_tenant_ops=True)
        return store.create_platform_backup_snapshot(actor=p["email"], actor_role=p["role"])

    # ------------------------------------------------------------------
    # Dedicated Commercial Read-Only MCP Endpoint (/mcp, JSON-RPC 2.0)
    # ------------------------------------------------------------------

    @app.post("/mcp")
    def commercial_mcp_endpoint(
        rpc: Dict[str, Any] = Body(...),
        authorization: Optional[str] = Header(None),
        x_token: Optional[str] = Header(None, alias="X-InnerChispa-Token"),
    ) -> Dict[str, Any]:
        p = require_auth(authorization, x_token, min_role="viewer", required_scope="brain:read")
        tenant_id = p["tenant_id"]  # ALWAYS server-derived; never from LLM arguments!
        rpc_id = rpc.get("id")
        method = str(rpc.get("method") or "")
        params = rpc.get("params") or {}

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {
                    "protocolVersion": "2025-03-26",
                    "serverInfo": {"name": "innerchispa-second-brain-mcp", "version": "1.0.0"},
                    "capabilities": {"tools": {"listChanged": False}},
                },
            }

        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": rpc_id, "result": {"tools": MCP_TOOLS_SPEC}}

        if method == "tools/call":
            tname = str(params.get("name") or "")
            args = params.get("arguments") or {}
            if not isinstance(args, dict):
                args = {}

            try:
                if tname == "search_knowledge":
                    out = {
                        "tenant_id": tenant_id,
                        "results": store.search_knowledge(tenant_id, str(args.get("query") or ""), top_k=int(args.get("top_k", 5))),
                    }
                elif tname == "fetch_document":
                    out = store.fetch_document(tenant_id, str(args.get("doc_id") or ""))
                elif tname == "list_sources":
                    st = store.get_tenant_status(tenant_id)
                    out = {"tenant_id": tenant_id, "connectors": st["connectors"], "documents": store.list_documents(tenant_id)}
                elif tname == "get_entity_context":
                    out = store.get_entity_context(tenant_id, str(args.get("entity") or ""))
                elif tname == "get_project_summary":
                    proj_q = str(args.get("project") or "")
                    g = store.get_graph(tenant_id)
                    projects = [n for n in g["nodes"] if n["kind"] == "project" and (not proj_q or proj_q.lower() in n["label"].lower())]
                    hits = store.search_knowledge(tenant_id, proj_q or "project", top_k=5)
                    out = {"tenant_id": tenant_id, "projects": projects, "supporting_passages": hits}
                elif tname == "get_company_procedures":
                    pq = str(args.get("query") or "")
                    docs = [d for d in store.list_documents(tenant_id) if d["doc_type"] in {"procedure", "sop", "runbook"}]
                    hits = store.search_knowledge(tenant_id, pq, top_k=5, doc_type="procedure") if pq else []
                    out = {"tenant_id": tenant_id, "procedures": docs, "matches": hits}
                elif tname == "get_memory_status":
                    out = store.get_tenant_status(tenant_id)
                else:
                    return {
                        "jsonrpc": "2.0",
                        "id": rpc_id,
                        "error": {"code": -32601, "message": f"Unknown or disallowed MCP tool: {tname}"},
                    }
                return {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "result": {"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}], "structuredContent": out},
                }
            except SaaSError as exc:
                return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": exc.status_code, "message": exc.detail}}

        return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32601, "message": f"Unsupported MCP method: {method}"}}

    # ------------------------------------------------------------------
    # Commercial Portal UI (One Spark V5 / CreatorCore Grade)
    # ------------------------------------------------------------------

    @app.get("/", response_class=HTMLResponse)
    def serve_portal():
        idx = UI_DIR / "index.html"
        if idx.is_file():
            return FileResponse(idx)
        return HTMLResponse("<h1>InnerChispa Second Brain SaaS UI unavailable</h1>", status_code=404)

    if UI_DIR.is_dir():
        app.mount("/assets", StaticFiles(directory=str(UI_DIR)), name="saas_assets")

    return app


import json  # noqa: E402

app = create_saas_app()
