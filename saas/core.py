"""InnerChispa Cloud — Multi-Tenant Second Brain SaaS Core Engine (P1 MVP).

Zero dependency on local Intel (192.168.1.4) or AMD (192.168.1.5) servers.
Provides:
- Multi-tenant organizations, users, salted PBKDF2-SHA256 passwords, RBAC, quotas & suspension.
- Session auth + OAuth 2.0 token issuance/refresh/revocation with server-derived tenant_id.
- Durable verbatim document storage (SHA-256 per tenant) + chunking + ingestion job states.
- Real entity-relation knowledge graph derived strictly from processed tenant documents.
- Grounded BM25/TF-IDF retrieval with exact document/chunk citations.
- Per-tenant SHA-256 hash-chained tamper-evident audit ledger.
- Full tenant export & verified disaster-recovery restore.
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import sqlite3
import threading
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROLE_RANK: Dict[str, int] = {
    "viewer": 1,
    "member": 2,
    "org_admin": 3,
    "superadmin": 4,
}

PLAN_DEFAULTS: Dict[str, Dict[str, int]] = {
    "cloud_essential": {"max_users": 5, "max_docs": 100, "max_storage_mb": 250},
    "cloud_professional": {"max_users": 25, "max_docs": 1000, "max_storage_mb": 2048},
    "enterprise_private": {"max_users": 500, "max_docs": 50000, "max_storage_mb": 51200},
}

STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "have", "has",
        "had", "not", "but", "you", "your", "our", "all", "can", "will", "into", "when", "where",
        "what", "which", "who", "how", "why", "also", "must", "should", "using", "used", "use",
        "para", "con", "por", "los", "las", "del", "una", "uno", "que", "como", "desde", "sobre",
        "entre", "todo", "toda", "todos", "cada", "sin", "sus", "este", "esta", "son", "ser",
        "file", "document", "section", "summary", "notes", "update", "status", "true", "false",
    }
)


def now_dt() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def now_iso() -> str:
    return now_dt().isoformat()


def hash_password(password: str, salt_hex: Optional[str] = None) -> str:
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long")
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return f"pbkdf2_sha256$120000${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iters_s, salt_hex, dk_hex = stored.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        calc = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iters_s),
        ).hex()
        return hmac.compare_digest(calc, dk_hex)
    except Exception:
        return False


def tokenize(text: str) -> List[str]:
    return [
        t
        for t in re.findall(r"[a-zA-Z0-9áéíóúñÁÉÍÓÚÑ_-]{2,}", (text or "").lower())
        if t not in STOPWORDS and not t.isdigit()
    ]


def chunk_text(text: str, max_chars: int = 700, overlap: int = 100) -> List[str]:
    clean = (text or "").strip()
    if not clean:
        return []
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", clean) if p.strip()]
    chunks: List[str] = []
    buf = ""
    for para in paragraphs:
        if len(buf) + len(para) + 2 <= max_chars:
            buf = f"{buf}\n\n{para}".strip() if buf else para
        else:
            if buf:
                chunks.append(buf)
            if len(para) <= max_chars:
                buf = para
            else:
                start = 0
                while start < len(para):
                    end = min(len(para), start + max_chars)
                    chunks.append(para[start:end].strip())
                    if end >= len(para):
                        break
                    start = max(0, end - overlap)
                buf = ""
    if buf:
        chunks.append(buf)
    return chunks


def extract_entities_and_relations(doc_id: str, title: str, doc_type: str, text: str) -> Tuple[List[Dict[str, str]], List[Dict[str, str]]]:
    """Deterministic entity & relation extraction grounded in real document text."""
    nodes: Dict[str, Dict[str, str]] = {}
    edges: List[Dict[str, str]] = []

    doc_node_key = f"doc:{doc_id}"
    nodes[doc_node_key] = {"node_key": doc_node_key, "label": title[:80], "kind": "document"}

    # 1. Explicit structured headers / tags (Project:, System:, Owner:, Procedure:, Client:, Policy:)
    tagged_patterns = [
        (r"(?im)^(?:#+\s*)?(?:project|proyecto)\s*[:\-]\s*([^\n]{2,60})", "project"),
        (r"(?im)^(?:#+\s*)?(?:system|sistema|platform|plataforma|service|servicio)\s*[:\-]\s*([^\n]{2,60})", "system"),
        (r"(?im)^(?:#+\s*)?(?:procedure|procedimiento|sop|runbook|policy|pol[íi]tica)\s*[:\-]\s*([^\n]{2,60})", "procedure"),
        (r"(?im)^(?:#+\s*)?(?:owner|lead|responsable|team|equipo|department|departamento)\s*[:\-]\s*([^\n]{2,60})", "person_or_team"),
        (r"(?im)^(?:#+\s*)?(?:client|cliente|vendor|proveedor|partner)\s*[:\-]\s*([^\n]{2,60})", "organization"),
    ]
    extracted_keys: List[str] = []
    for pat, kind in tagged_patterns:
        for m in re.finditer(pat, text or ""):
            raw = m.group(1).strip().strip("*-•`[]().,;")
            if len(raw) < 2:
                continue
            slug = re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")[:48]
            if not slug:
                continue
            nk = f"{kind}:{slug}"
            if nk not in nodes:
                nodes[nk] = {"node_key": nk, "label": raw[:64], "kind": kind}
                extracted_keys.append(nk)
            edges.append({"source": doc_node_key, "target": nk, "relation": f"defines_{kind}"})

    # 2. Markdown headings (## ...) as concept/procedure nodes
    for m in re.finditer(r"(?m)^##\s+([^\n]{3,60})$", text or ""):
        raw = m.group(1).strip().strip("#*` ")
        slug = re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")[:48]
        if not slug or slug in {"summary", "overview", "notes", "introduction"}:
            continue
        kind = "procedure" if doc_type in {"procedure", "sop", "runbook"} else "concept"
        nk = f"{kind}:{slug}"
        if nk not in nodes:
            nodes[nk] = {"node_key": nk, "label": raw[:64], "kind": kind}
            extracted_keys.append(nk)
        edges.append({"source": doc_node_key, "target": nk, "relation": "contains_section"})

    # 3. Capitalized multi-word proper entities (e.g. "GridWatch Telemetry", "SolarCore API")
    for m in re.finditer(r"\b([A-Z][a-zA-Z0-9]+(?:\s+[A-Z][a-zA-Z0-9]+){1,2})\b", text or ""):
        raw = m.group(1).strip()
        if raw.lower() in {"executive summary", "table of contents", "best practices"}:
            continue
        slug = re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")[:48]
        if not slug or len(raw) < 4:
            continue
        nk = f"entity:{slug}"
        if nk not in nodes and len(extracted_keys) < 18:
            nodes[nk] = {"node_key": nk, "label": raw[:64], "kind": "entity"}
            extracted_keys.append(nk)
            edges.append({"source": doc_node_key, "target": nk, "relation": "mentions"})

    # 4. Co-occurrence relations between top entities in the same document
    uniq = extracted_keys[:8]
    for i in range(len(uniq)):
        for j in range(i + 1, min(len(uniq), i + 3)):
            edges.append({"source": uniq[i], "target": uniq[j], "relation": "co_occurs_in_doc"})

    return list(nodes.values()), edges


class SaaSError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class SecondBrainSaaSStore:
    """Tenant-isolated SQLite WAL + durable file store for InnerChispa Second Brain SaaS."""

    def __init__(self, data_dir: str | Path):
        self.data_dir = Path(data_dir).resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "second_brain_saas.sqlite3"
        self.storage_root = self.data_dir / "storage"
        self.storage_root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    def _init_db(self) -> None:
        with self._lock:
            conn = self._conn()
            try:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS organizations (
                        tenant_id TEXT PRIMARY KEY,
                        name TEXT NOT NULL,
                        plan TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'active',
                        max_users INTEGER NOT NULL,
                        max_docs INTEGER NOT NULL,
                        max_storage_mb INTEGER NOT NULL,
                        retention_days INTEGER NOT NULL DEFAULT 365,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS users (
                        user_id TEXT PRIMARY KEY,
                        tenant_id TEXT NOT NULL,
                        email TEXT UNIQUE NOT NULL,
                        full_name TEXT NOT NULL,
                        role TEXT NOT NULL,
                        password_hash TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'active',
                        reset_token_hash TEXT,
                        reset_expires_at TEXT,
                        created_at TEXT NOT NULL,
                        FOREIGN KEY (tenant_id) REFERENCES organizations(tenant_id)
                    );

                    CREATE TABLE IF NOT EXISTS sessions (
                        token_hash TEXT PRIMARY KEY,
                        user_id TEXT NOT NULL,
                        tenant_id TEXT NOT NULL,
                        role TEXT NOT NULL,
                        token_kind TEXT NOT NULL,
                        scopes TEXT NOT NULL,
                        audience TEXT NOT NULL,
                        expires_at TEXT NOT NULL,
                        revoked_at TEXT,
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS documents (
                        doc_id TEXT PRIMARY KEY,
                        tenant_id TEXT NOT NULL,
                        title TEXT NOT NULL,
                        filename TEXT NOT NULL,
                        source_type TEXT NOT NULL,
                        doc_type TEXT NOT NULL,
                        content_type TEXT NOT NULL,
                        size_bytes INTEGER NOT NULL,
                        sha256 TEXT NOT NULL,
                        storage_relpath TEXT NOT NULL,
                        status TEXT NOT NULL,
                        chunk_count INTEGER NOT NULL DEFAULT 0,
                        uploaded_by TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        FOREIGN KEY (tenant_id) REFERENCES organizations(tenant_id)
                    );

                    CREATE TABLE IF NOT EXISTS chunks (
                        chunk_id TEXT PRIMARY KEY,
                        tenant_id TEXT NOT NULL,
                        doc_id TEXT NOT NULL,
                        chunk_index INTEGER NOT NULL,
                        content TEXT NOT NULL,
                        tokens_json TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        FOREIGN KEY (doc_id) REFERENCES documents(doc_id) ON DELETE CASCADE
                    );

                    CREATE TABLE IF NOT EXISTS graph_nodes (
                        tenant_id TEXT NOT NULL,
                        node_key TEXT NOT NULL,
                        label TEXT NOT NULL,
                        kind TEXT NOT NULL,
                        doc_ids_json TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        PRIMARY KEY (tenant_id, node_key)
                    );

                    CREATE TABLE IF NOT EXISTS graph_edges (
                        edge_id TEXT PRIMARY KEY,
                        tenant_id TEXT NOT NULL,
                        source_key TEXT NOT NULL,
                        target_key TEXT NOT NULL,
                        relation TEXT NOT NULL,
                        doc_id TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS connectors (
                        connector_id TEXT PRIMARY KEY,
                        tenant_id TEXT NOT NULL,
                        provider TEXT NOT NULL,
                        display_name TEXT NOT NULL,
                        status TEXT NOT NULL,
                        last_sync_at TEXT,
                        items_synced INTEGER NOT NULL DEFAULT 0,
                        config_json TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS conversations (
                        conv_id TEXT PRIMARY KEY,
                        tenant_id TEXT NOT NULL,
                        user_id TEXT NOT NULL,
                        question TEXT NOT NULL,
                        answer TEXT NOT NULL,
                        citations_json TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS audit_trail (
                        seq INTEGER PRIMARY KEY AUTOINCREMENT,
                        event_id TEXT UNIQUE NOT NULL,
                        tenant_id TEXT NOT NULL,
                        at TEXT NOT NULL,
                        actor TEXT NOT NULL,
                        role TEXT NOT NULL,
                        event_type TEXT NOT NULL,
                        target TEXT NOT NULL,
                        outcome TEXT NOT NULL,
                        details_json TEXT NOT NULL,
                        prev_hash TEXT NOT NULL,
                        hash TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS oauth_clients (
                        client_id TEXT PRIMARY KEY,
                        client_name TEXT NOT NULL,
                        redirect_uris_json TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS oauth_auth_codes (
                        code_hash TEXT PRIMARY KEY,
                        client_id TEXT NOT NULL,
                        user_id TEXT NOT NULL,
                        tenant_id TEXT NOT NULL,
                        role TEXT NOT NULL,
                        redirect_uri TEXT NOT NULL,
                        scope TEXT NOT NULL,
                        code_challenge TEXT NOT NULL,
                        code_challenge_method TEXT NOT NULL,
                        expires_at TEXT NOT NULL,
                        used_at TEXT,
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS oauth_refresh_tokens (
                        refresh_hash TEXT PRIMARY KEY,
                        client_id TEXT NOT NULL,
                        user_id TEXT NOT NULL,
                        tenant_id TEXT NOT NULL,
                        role TEXT NOT NULL,
                        scope TEXT NOT NULL,
                        expires_at TEXT NOT NULL,
                        revoked_at TEXT,
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS support_tickets (
                        ticket_id TEXT PRIMARY KEY,
                        tenant_id TEXT NOT NULL,
                        subject TEXT NOT NULL,
                        message TEXT NOT NULL,
                        severity TEXT NOT NULL,
                        status TEXT NOT NULL,
                        created_by TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );
                    """
                )
                conn.commit()
            finally:
                conn.close()

    def _append_audit_locked(
        self,
        conn: sqlite3.Connection,
        *,
        tenant_id: str,
        actor: str,
        role: str,
        event_type: str,
        target: str,
        outcome: str,
        details: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        last = conn.execute(
            "SELECT hash FROM audit_trail WHERE tenant_id = ? ORDER BY seq DESC LIMIT 1",
            (tenant_id,),
        ).fetchone()
        prev_hash = str(last["hash"]) if last else "0" * 64
        event_id = f"aud_{secrets.token_hex(8)}"
        at = now_iso()
        safe_details = details or {}
        details_json = json.dumps(safe_details, sort_keys=True, separators=(",", ":"))
        payload = json.dumps(
            {
                "event_id": event_id,
                "tenant_id": tenant_id,
                "at": at,
                "actor": actor,
                "role": role,
                "event_type": event_type,
                "target": target,
                "outcome": outcome,
                "details": safe_details,
                "prev_hash": prev_hash,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        conn.execute(
            """
            INSERT INTO audit_trail (
                event_id, tenant_id, at, actor, role, event_type, target,
                outcome, details_json, prev_hash, hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (event_id, tenant_id, at, actor, role, event_type, target, outcome, details_json, prev_hash, digest),
        )
        return {"event_id": event_id, "at": at, "hash": digest, "prev_hash": prev_hash}

    def bootstrap_platform_admin(self, email: str, password: str, full_name: str = "InnerChispa Admin") -> Dict[str, Any]:
        """Idempotently bootstraps platform system org + superadmin."""
        with self._lock:
            conn = self._conn()
            try:
                at = now_iso()
                conn.execute(
                    """
                    INSERT OR IGNORE INTO organizations (
                        tenant_id, name, plan, status, max_users, max_docs, max_storage_mb, retention_days, created_at, updated_at
                    ) VALUES (?, ?, ?, 'active', 50, 500, 1024, 365, ?, ?)
                    """,
                    ("innerchispa-system", "InnerChispa Cloud Platform", "enterprise_private", at, at),
                )
                existing = conn.execute("SELECT user_id, email, role FROM users WHERE email = ?", (email.lower(),)).fetchone()
                if existing:
                    return dict(existing)
                uid = f"usr_{secrets.token_hex(8)}"
                conn.execute(
                    """
                    INSERT INTO users (user_id, tenant_id, email, full_name, role, password_hash, status, created_at)
                    VALUES (?, 'innerchispa-system', ?, ?, 'superadmin', ?, 'active', ?)
                    """,
                    (uid, email.lower(), full_name, hash_password(password), at),
                )
                self._append_audit_locked(
                    conn,
                    tenant_id="innerchispa-system",
                    actor="bootstrap",
                    role="superadmin",
                    event_type="platform.superadmin_created",
                    target=email.lower(),
                    outcome="OK",
                )
                conn.commit()
                return {"user_id": uid, "email": email.lower(), "role": "superadmin"}
            finally:
                conn.close()

    def create_organization(
        self,
        *,
        tenant_id: str,
        name: str,
        plan: str = "cloud_essential",
        actor: str = "superadmin",
        actor_role: str = "superadmin",
    ) -> Dict[str, Any]:
        tid = re.sub(r"[^a-z0-9_-]", "", (tenant_id or "").strip().lower())
        if not tid or len(tid) < 3 or tid == "innerchispa-system":
            raise SaaSError(400, "Invalid tenant_id (min 3 lowercase alphanumeric chars)")
        if plan not in PLAN_DEFAULTS:
            raise SaaSError(400, f"Invalid plan {plan!r}. Choose from {sorted(PLAN_DEFAULTS)}")
        limits = PLAN_DEFAULTS[plan]
        at = now_iso()
        with self._lock:
            conn = self._conn()
            try:
                if conn.execute("SELECT 1 FROM organizations WHERE tenant_id = ?", (tid,)).fetchone():
                    raise SaaSError(409, f"Organization {tid!r} already exists")
                conn.execute(
                    """
                    INSERT INTO organizations (
                        tenant_id, name, plan, status, max_users, max_docs, max_storage_mb, retention_days, created_at, updated_at
                    ) VALUES (?, ?, ?, 'active', ?, ?, ?, 365, ?, ?)
                    """,
                    (tid, name.strip(), plan, limits["max_users"], limits["max_docs"], limits["max_storage_mb"], at, at),
                )
                # Default connectors catalog for tenant
                for prov, label, st in (
                    ("direct_upload", "Direct Document Upload (PDF/MD/TXT)", "connected"),
                    ("notion", "Notion Workspace (OAuth)", "not_configured"),
                    ("google_drive", "Google Drive (OAuth)", "not_configured"),
                ):
                    conn.execute(
                        """
                        INSERT INTO connectors (connector_id, tenant_id, provider, display_name, status, last_sync_at, items_synced, config_json, updated_at)
                        VALUES (?, ?, ?, ?, ?, NULL, 0, '{}', ?)
                        """,
                        (f"conn_{secrets.token_hex(6)}", tid, prov, label, st, at),
                    )
                self._append_audit_locked(
                    conn,
                    tenant_id=tid,
                    actor=actor,
                    role=actor_role,
                    event_type="org.created",
                    target=tid,
                    outcome="OK",
                    details={"plan": plan},
                )
                conn.commit()
                return {
                    "tenant_id": tid,
                    "name": name.strip(),
                    "plan": plan,
                    "status": "active",
                    **limits,
                    "created_at": at,
                }
            finally:
                conn.close()

    def set_org_status(self, *, tenant_id: str, new_status: str, actor: str, actor_role: str) -> Dict[str, Any]:
        if new_status not in {"active", "suspended"}:
            raise SaaSError(400, "Status must be 'active' or 'suspended'")
        with self._lock:
            conn = self._conn()
            try:
                cur = conn.execute(
                    "UPDATE organizations SET status = ?, updated_at = ? WHERE tenant_id = ?",
                    (new_status, now_iso(), tenant_id),
                )
                if cur.rowcount == 0:
                    raise SaaSError(404, "Organization not found")
                self._append_audit_locked(
                    conn,
                    tenant_id=tenant_id,
                    actor=actor,
                    role=actor_role,
                    event_type="org.status_changed",
                    target=tenant_id,
                    outcome=new_status.upper(),
                )
                conn.commit()
                return {"tenant_id": tenant_id, "status": new_status}
            finally:
                conn.close()

    def invite_user(
        self,
        *,
        tenant_id: str,
        email: str,
        full_name: str,
        role: str,
        password: str,
        actor: str,
        actor_role: str,
    ) -> Dict[str, Any]:
        if role not in {"viewer", "member", "org_admin"}:
            raise SaaSError(400, "Role must be viewer, member, or org_admin")
        clean_email = (email or "").strip().lower()
        if "@" not in clean_email:
            raise SaaSError(400, "Valid email required")
        pw_hash = hash_password(password)
        at = now_iso()
        with self._lock:
            conn = self._conn()
            try:
                org = conn.execute("SELECT * FROM organizations WHERE tenant_id = ?", (tenant_id,)).fetchone()
                if not org:
                    raise SaaSError(404, "Organization not found")
                cnt = conn.execute("SELECT COUNT(*) FROM users WHERE tenant_id = ?", (tenant_id,)).fetchone()[0]
                if cnt >= int(org["max_users"]):
                    raise SaaSError(403, f"Plan limit reached: max_users={org['max_users']}")
                if conn.execute("SELECT 1 FROM users WHERE email = ?", (clean_email,)).fetchone():
                    raise SaaSError(409, "Email already registered")
                uid = f"usr_{secrets.token_hex(8)}"
                conn.execute(
                    """
                    INSERT INTO users (user_id, tenant_id, email, full_name, role, password_hash, status, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, 'active', ?)
                    """,
                    (uid, tenant_id, clean_email, full_name.strip() or clean_email.split("@")[0], role, pw_hash, at),
                )
                self._append_audit_locked(
                    conn,
                    tenant_id=tenant_id,
                    actor=actor,
                    role=actor_role,
                    event_type="user.invited",
                    target=clean_email,
                    outcome="OK",
                    details={"role": role, "user_id": uid},
                )
                conn.commit()
                return {"user_id": uid, "tenant_id": tenant_id, "email": clean_email, "full_name": full_name, "role": role, "status": "active"}
            finally:
                conn.close()

    def login(self, email: str, password: str, *, ttl_seconds: int = 3600) -> Dict[str, Any]:
        clean_email = (email or "").strip().lower()
        with self._lock:
            conn = self._conn()
            try:
                row = conn.execute(
                    """
                    SELECT u.*, o.status AS org_status, o.name AS org_name, o.plan AS org_plan
                    FROM users u JOIN organizations o ON u.tenant_id = o.tenant_id
                    WHERE u.email = ?
                    """,
                    (clean_email,),
                ).fetchone()
                if not row or not verify_password(password, row["password_hash"]):
                    raise SaaSError(401, "Invalid email or password")
                if row["status"] != "active":
                    raise SaaSError(403, "User account is disabled")
                if row["org_status"] != "active":
                    raise SaaSError(403, "Organization is suspended")

                raw_token = f"ics_{secrets.token_urlsafe(32)}"
                tok_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
                at = now_dt()
                exp = (at + datetime.timedelta(seconds=ttl_seconds)).isoformat()
                conn.execute(
                    """
                    INSERT INTO sessions (token_hash, user_id, tenant_id, role, token_kind, scopes, audience, expires_at, revoked_at, created_at)
                    VALUES (?, ?, ?, ?, 'session', 'portal:full brain:read', 'innerchispa-portal', ?, NULL, ?)
                    """,
                    (tok_hash, row["user_id"], row["tenant_id"], row["role"], exp, at.isoformat()),
                )
                self._append_audit_locked(
                    conn,
                    tenant_id=row["tenant_id"],
                    actor=row["email"],
                    role=row["role"],
                    event_type="auth.login",
                    target=row["user_id"],
                    outcome="OK",
                )
                conn.commit()
                return {
                    "access_token": raw_token,
                    "token_type": "Bearer",
                    "expires_in": ttl_seconds,
                    "user": {
                        "user_id": row["user_id"],
                        "email": row["email"],
                        "full_name": row["full_name"],
                        "role": row["role"],
                        "tenant_id": row["tenant_id"],
                        "org_name": row["org_name"],
                        "plan": row["org_plan"],
                    },
                }
            finally:
                conn.close()

    def issue_oauth_mcp_token(
        self,
        *,
        principal: Dict[str, Any],
        audience: str = "https://brain.innerchispa.us/mcp",
        scope: str = "brain:read",
        ttl_seconds: int = 3600,
    ) -> Dict[str, Any]:
        if principal["role"] == "superadmin" and principal["tenant_id"] == "innerchispa-system":
            raise SaaSError(403, "Platform superadmin cannot mint tenant MCP tokens; sign in as an organization user")
        raw_token = f"icm_{secrets.token_urlsafe(32)}"
        tok_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        at = now_dt()
        exp = (at + datetime.timedelta(seconds=max(60, min(86400, ttl_seconds)))).isoformat()
        with self._lock:
            conn = self._conn()
            try:
                conn.execute(
                    """
                    INSERT INTO sessions (token_hash, user_id, tenant_id, role, token_kind, scopes, audience, expires_at, revoked_at, created_at)
                    VALUES (?, ?, ?, ?, 'mcp_oauth', ?, ?, ?, NULL, ?)
                    """,
                    (tok_hash, principal["user_id"], principal["tenant_id"], principal["role"], scope, audience, exp, at.isoformat()),
                )
                self._append_audit_locked(
                    conn,
                    tenant_id=principal["tenant_id"],
                    actor=principal["email"],
                    role=principal["role"],
                    event_type="oauth.mcp_token_issued",
                    target=audience,
                    outcome="OK",
                    details={"scope": scope, "token_prefix": tok_hash[:10]},
                )
                conn.commit()
                return {
                    "access_token": raw_token,
                    "token_type": "Bearer",
                    "scope": scope,
                    "audience": audience,
                    "expires_at": exp,
                    "tenant_id": principal["tenant_id"],
                }
            finally:
                conn.close()

    def revoke_token(self, raw_token: str, *, actor: str, actor_role: str) -> Dict[str, Any]:
        tok_hash = hashlib.sha256((raw_token or "").encode("utf-8")).hexdigest()
        with self._lock:
            conn = self._conn()
            try:
                row = conn.execute("SELECT tenant_id, token_kind FROM sessions WHERE token_hash = ?", (tok_hash,)).fetchone()
                if not row:
                    return {"revoked": False}
                conn.execute("UPDATE sessions SET revoked_at = ? WHERE token_hash = ?", (now_iso(), tok_hash))
                self._append_audit_locked(
                    conn,
                    tenant_id=row["tenant_id"],
                    actor=actor,
                    role=actor_role,
                    event_type="auth.token_revoked",
                    target=row["token_kind"],
                    outcome="OK",
                )
                conn.commit()
                return {"revoked": True}
            finally:
                conn.close()

    def authenticate_token(
        self,
        raw_token: str,
        *,
        required_scope: Optional[str] = None,
        expected_audience: Optional[str] = None,
    ) -> Dict[str, Any]:
        tok_hash = hashlib.sha256((raw_token or "").encode("utf-8")).hexdigest()
        now_s = now_iso()
        with self._lock:
            conn = self._conn()
            try:
                row = conn.execute(
                    """
                    SELECT s.*, u.email, u.full_name, u.status AS user_status,
                           o.name AS org_name, o.plan AS org_plan, o.status AS org_status
                    FROM sessions s
                    JOIN users u ON s.user_id = u.user_id
                    JOIN organizations o ON s.tenant_id = o.tenant_id
                    WHERE s.token_hash = ?
                    """,
                    (tok_hash,),
                ).fetchone()
                if not row:
                    raise SaaSError(401, "Invalid authentication token")
                if row["revoked_at"] is not None:
                    raise SaaSError(401, "Token has been revoked")
                if row["expires_at"] < now_s:
                    raise SaaSError(401, "Token has expired")
                if row["user_status"] != "active" or row["org_status"] != "active":
                    raise SaaSError(403, "Account or organization is suspended")
                scopes = set(str(row["scopes"]).split())
                if required_scope and required_scope not in scopes:
                    raise SaaSError(403, f"Missing required scope {required_scope!r}")
                if expected_audience and row["audience"] != expected_audience:
                    raise SaaSError(403, "Token audience mismatch")
                return {
                    "user_id": row["user_id"],
                    "email": row["email"],
                    "full_name": row["full_name"],
                    "tenant_id": row["tenant_id"],
                    "role": row["role"],
                    "token_kind": row["token_kind"],
                    "scopes": sorted(scopes),
                    "org_name": row["org_name"],
                    "plan": row["org_plan"],
                }
            finally:
                conn.close()

    def upload_document(
        self,
        *,
        tenant_id: str,
        title: str,
        filename: str,
        content_bytes: bytes,
        doc_type: str = "document",
        source_type: str = "direct_upload",
        content_type: str = "text/plain",
        actor: str,
        actor_role: str,
    ) -> Dict[str, Any]:
        if not content_bytes:
            raise SaaSError(400, "Empty document content")
        if len(content_bytes) > 5 * 1024 * 1024:
            raise SaaSError(413, "Document exceeds 5 MB MVP per-file limit")

        text = content_bytes.decode("utf-8", errors="replace")
        sha = hashlib.sha256(content_bytes).hexdigest()
        doc_id = f"doc_{secrets.token_hex(8)}"
        safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", (filename or "document.txt").strip())[:80] or "document.txt"

        with self._lock:
            conn = self._conn()
            try:
                org = conn.execute("SELECT * FROM organizations WHERE tenant_id = ?", (tenant_id,)).fetchone()
                if not org:
                    raise SaaSError(404, "Organization not found")
                if org["status"] != "active":
                    raise SaaSError(403, "Organization is suspended")

                # Deduplication check per tenant by SHA-256
                dup = conn.execute(
                    "SELECT doc_id, title, sha256, chunk_count FROM documents WHERE tenant_id = ? AND sha256 = ?",
                    (tenant_id, sha),
                ).fetchone()
                if dup:
                    return {**dict(dup), "deduplicated": True, "status": "INDEXED"}

                doc_cnt, used_bytes = conn.execute(
                    "SELECT COUNT(*), COALESCE(SUM(size_bytes), 0) FROM documents WHERE tenant_id = ?",
                    (tenant_id,),
                ).fetchone()
                if doc_cnt >= int(org["max_docs"]):
                    raise SaaSError(403, f"Plan limit reached: max_docs={org['max_docs']}")
                if (used_bytes + len(content_bytes)) > int(org["max_storage_mb"]) * 1024 * 1024:
                    raise SaaSError(403, f"Plan storage quota exceeded ({org['max_storage_mb']} MB)")

                # Persist original bytes durably in tenant-isolated directory
                tenant_dir = self.storage_root / tenant_id
                tenant_dir.mkdir(parents=True, exist_ok=True)
                relpath = f"{tenant_id}/{doc_id}_{sha[:12]}_{safe_name}"
                (self.storage_root / relpath).write_bytes(content_bytes)

                parts = chunk_text(text)
                at = now_iso()
                conn.execute(
                    """
                    INSERT INTO documents (
                        doc_id, tenant_id, title, filename, source_type, doc_type, content_type,
                        size_bytes, sha256, storage_relpath, status, chunk_count, uploaded_by, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'INDEXED', ?, ?, ?)
                    """,
                    (
                        doc_id, tenant_id, title.strip() or safe_name, safe_name, source_type,
                        doc_type, content_type, len(content_bytes), sha, relpath, len(parts), actor, at,
                    ),
                )
                for idx, chunk in enumerate(parts):
                    cid = f"chk_{secrets.token_hex(8)}"
                    toks = tokenize(chunk)
                    conn.execute(
                        """
                        INSERT INTO chunks (chunk_id, tenant_id, doc_id, chunk_index, content, tokens_json, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (cid, tenant_id, doc_id, idx, chunk, json.dumps(toks), at),
                    )

                nodes, edges = extract_entities_and_relations(doc_id, title.strip() or safe_name, doc_type, text)
                for n in nodes:
                    existing_n = conn.execute(
                        "SELECT doc_ids_json FROM graph_nodes WHERE tenant_id = ? AND node_key = ?",
                        (tenant_id, n["node_key"]),
                    ).fetchone()
                    if existing_n:
                        dids = sorted(set(json.loads(existing_n["doc_ids_json"]) + [doc_id]))
                        conn.execute(
                            "UPDATE graph_nodes SET doc_ids_json = ?, updated_at = ? WHERE tenant_id = ? AND node_key = ?",
                            (json.dumps(dids), at, tenant_id, n["node_key"]),
                        )
                    else:
                        conn.execute(
                            """
                            INSERT INTO graph_nodes (tenant_id, node_key, label, kind, doc_ids_json, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?)
                            """,
                            (tenant_id, n["node_key"], n["label"], n["kind"], json.dumps([doc_id]), at),
                        )
                for e in edges:
                    conn.execute(
                        """
                        INSERT INTO graph_edges (edge_id, tenant_id, source_key, target_key, relation, doc_id, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (f"edg_{secrets.token_hex(6)}", tenant_id, e["source"], e["target"], e["relation"], doc_id, at),
                    )

                conn.execute(
                    """
                    UPDATE connectors SET last_sync_at = ?, items_synced = items_synced + 1, updated_at = ?
                    WHERE tenant_id = ? AND provider = ?
                    """,
                    (at, at, tenant_id, source_type),
                )
                self._append_audit_locked(
                    conn,
                    tenant_id=tenant_id,
                    actor=actor,
                    role=actor_role,
                    event_type="document.indexed",
                    target=doc_id,
                    outcome="OK",
                    details={"sha256": sha, "chunks": len(parts), "nodes": len(nodes), "edges": len(edges)},
                )
                conn.commit()
                return {
                    "doc_id": doc_id,
                    "tenant_id": tenant_id,
                    "title": title.strip() or safe_name,
                    "filename": safe_name,
                    "doc_type": doc_type,
                    "sha256": sha,
                    "size_bytes": len(content_bytes),
                    "chunk_count": len(parts),
                    "graph_nodes_added": len(nodes),
                    "graph_edges_added": len(edges),
                    "status": "INDEXED",
                    "deduplicated": False,
                    "created_at": at,
                }
            finally:
                conn.close()

    def list_documents(self, tenant_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            conn = self._conn()
            try:
                rows = conn.execute(
                    """
                    SELECT doc_id, title, filename, source_type, doc_type, size_bytes, sha256, status, chunk_count, uploaded_by, created_at
                    FROM documents WHERE tenant_id = ? ORDER BY created_at DESC
                    """,
                    (tenant_id,),
                ).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()

    def fetch_document(self, tenant_id: str, doc_id: str) -> Dict[str, Any]:
        with self._lock:
            conn = self._conn()
            try:
                row = conn.execute(
                    "SELECT * FROM documents WHERE tenant_id = ? AND doc_id = ?",
                    (tenant_id, doc_id),
                ).fetchone()
                if not row:
                    raise SaaSError(404, "Document not found in this organization")
                raw_path = (self.storage_root / row["storage_relpath"]).resolve()
                raw_path.relative_to(self.storage_root / tenant_id)
                raw_bytes = raw_path.read_bytes()
                calc_sha = hashlib.sha256(raw_bytes).hexdigest()
                return {
                    "doc_id": row["doc_id"],
                    "tenant_id": row["tenant_id"],
                    "title": row["title"],
                    "filename": row["filename"],
                    "doc_type": row["doc_type"],
                    "source_type": row["source_type"],
                    "sha256": row["sha256"],
                    "integrity_verified": hmac.compare_digest(calc_sha, row["sha256"]),
                    "size_bytes": row["size_bytes"],
                    "content": raw_bytes.decode("utf-8", errors="replace"),
                    "created_at": row["created_at"],
                }
            finally:
                conn.close()

    def search_knowledge(self, tenant_id: str, query: str, *, top_k: int = 5, doc_type: Optional[str] = None) -> List[Dict[str, Any]]:
        q_toks = tokenize(query)
        if not q_toks:
            return []
        with self._lock:
            conn = self._conn()
            try:
                if doc_type:
                    rows = conn.execute(
                        """
                        SELECT c.chunk_id, c.doc_id, c.chunk_index, c.content, c.tokens_json,
                               d.title, d.filename, d.doc_type, d.sha256, d.source_type
                        FROM chunks c JOIN documents d ON c.doc_id = d.doc_id
                        WHERE c.tenant_id = ? AND d.tenant_id = ? AND d.doc_type = ?
                        """,
                        (tenant_id, tenant_id, doc_type),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT c.chunk_id, c.doc_id, c.chunk_index, c.content, c.tokens_json,
                               d.title, d.filename, d.doc_type, d.sha256, d.source_type
                        FROM chunks c JOIN documents d ON c.doc_id = d.doc_id
                        WHERE c.tenant_id = ? AND d.tenant_id = ?
                        """,
                        (tenant_id, tenant_id),
                    ).fetchall()
            finally:
                conn.close()

        if not rows:
            return []
        df: Counter[str] = Counter()
        parsed = []
        for r in rows:
            toks = json.loads(r["tokens_json"])
            title_toks = tokenize(r["title"])
            all_toks = toks + title_toks * 2
            tf = Counter(all_toks)
            for t in set(all_toks):
                df[t] += 1
            parsed.append((r, tf, len(all_toks) or 1))

        n_docs = len(parsed)
        scored = []
        q_set = set(q_toks)
        for r, tf, length in parsed:
            score = 0.0
            matched = []
            for qt in q_set:
                if tf[qt] > 0:
                    idf = math.log(1.0 + (n_docs - df[qt] + 0.5) / (df[qt] + 0.5))
                    score += idf * (tf[qt] * 2.2) / (tf[qt] + 1.2 * (0.25 + 0.75 * (length / 80.0)))
                    matched.append(qt)
            if score > 0:
                scored.append(
                    {
                        "score": round(score, 4),
                        "matched_terms": sorted(matched),
                        "doc_id": r["doc_id"],
                        "chunk_id": r["chunk_id"],
                        "chunk_index": r["chunk_index"],
                        "title": r["title"],
                        "filename": r["filename"],
                        "doc_type": r["doc_type"],
                        "source_type": r["source_type"],
                        "source_sha256": r["sha256"],
                        "excerpt": r["content"][:420],
                    }
                )
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[: max(1, min(20, top_k))]

    def ask_brain(self, *, tenant_id: str, user_id: str, actor: str, actor_role: str, question: str, top_k: int = 4) -> Dict[str, Any]:
        hits = self.search_knowledge(tenant_id, question, top_k=top_k)
        if not hits:
            answer = "No grounded documents in this organization's memory matched that question. Upload relevant sources first."
        else:
            lines = [f"Grounded answer synthesized from {len(hits)} verified source passage(s) in your organization's memory:"]
            for idx, h in enumerate(hits, 1):
                snippet = " ".join(h["excerpt"].split())[:220]
                lines.append(f"[{idx}] {h['title']} ({h['doc_id']}, sha256:{h['source_sha256'][:10]}): {snippet}")
            answer = "\n".join(lines)
        conv_id = f"conv_{secrets.token_hex(8)}"
        at = now_iso()
        with self._lock:
            conn = self._conn()
            try:
                conn.execute(
                    """
                    INSERT INTO conversations (conv_id, tenant_id, user_id, question, answer, citations_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (conv_id, tenant_id, user_id, question, answer, json.dumps(hits), at),
                )
                self._append_audit_locked(
                    conn,
                    tenant_id=tenant_id,
                    actor=actor,
                    role=actor_role,
                    event_type="brain.query",
                    target=conv_id,
                    outcome="GROUNDED" if hits else "NO_MATCH",
                    details={"citations": len(hits)},
                )
                conn.commit()
            finally:
                conn.close()
        return {"conv_id": conv_id, "question": question, "answer": answer, "citations": hits, "created_at": at}

    def get_graph(self, tenant_id: str) -> Dict[str, Any]:
        with self._lock:
            conn = self._conn()
            try:
                nodes = [
                    {
                        "id": r["node_key"],
                        "label": r["label"],
                        "kind": r["kind"],
                        "doc_ids": json.loads(r["doc_ids_json"]),
                        "updated_at": r["updated_at"],
                    }
                    for r in conn.execute(
                        "SELECT node_key, label, kind, doc_ids_json, updated_at FROM graph_nodes WHERE tenant_id = ? ORDER BY kind, label",
                        (tenant_id,),
                    ).fetchall()
                ]
                edges = [
                    {
                        "id": r["edge_id"],
                        "source": r["source_key"],
                        "target": r["target_key"],
                        "relation": r["relation"],
                        "doc_id": r["doc_id"],
                    }
                    for r in conn.execute(
                        "SELECT edge_id, source_key, target_key, relation, doc_id FROM graph_edges WHERE tenant_id = ?",
                        (tenant_id,),
                    ).fetchall()
                ]
                return {"tenant_id": tenant_id, "provenance": "LIVE_PROCESSED", "nodes": nodes, "edges": edges}
            finally:
                conn.close()

    def get_entity_context(self, tenant_id: str, query: str) -> Dict[str, Any]:
        graph = self.get_graph(tenant_id)
        ql = (query or "").strip().lower()
        matched_nodes = [n for n in graph["nodes"] if ql in n["label"].lower() or ql in n["id"].lower()]
        matched_ids = {n["id"] for n in matched_nodes}
        rel_edges = [e for e in graph["edges"] if e["source"] in matched_ids or e["target"] in matched_ids]
        neighbor_ids = set()
        for e in rel_edges:
            neighbor_ids.add(e["source"])
            neighbor_ids.add(e["target"])
        neighbors = [n for n in graph["nodes"] if n["id"] in neighbor_ids and n["id"] not in matched_ids]
        doc_ids = sorted({d for n in matched_nodes for d in n["doc_ids"]})
        return {
            "tenant_id": tenant_id,
            "query": query,
            "matched_entities": matched_nodes,
            "connected_entities": neighbors,
            "relations": rel_edges,
            "supporting_doc_ids": doc_ids,
        }

    def get_tenant_status(self, tenant_id: str) -> Dict[str, Any]:
        with self._lock:
            conn = self._conn()
            try:
                org = conn.execute("SELECT * FROM organizations WHERE tenant_id = ?", (tenant_id,)).fetchone()
                if not org:
                    raise SaaSError(404, "Organization not found")
                docs_cnt, used_bytes = conn.execute(
                    "SELECT COUNT(*), COALESCE(SUM(size_bytes), 0) FROM documents WHERE tenant_id = ?",
                    (tenant_id,),
                ).fetchone()
                chunks_cnt = conn.execute("SELECT COUNT(*) FROM chunks WHERE tenant_id = ?", (tenant_id,)).fetchone()[0]
                users_cnt = conn.execute("SELECT COUNT(*) FROM users WHERE tenant_id = ?", (tenant_id,)).fetchone()[0]
                nodes_cnt = conn.execute("SELECT COUNT(*) FROM graph_nodes WHERE tenant_id = ?", (tenant_id,)).fetchone()[0]
                edges_cnt = conn.execute("SELECT COUNT(*) FROM graph_edges WHERE tenant_id = ?", (tenant_id,)).fetchone()[0]
                connectors = [dict(r) for r in conn.execute("SELECT connector_id, provider, display_name, status, last_sync_at, items_synced FROM connectors WHERE tenant_id = ?", (tenant_id,)).fetchall()]
                convs = [dict(r) for r in conn.execute("SELECT conv_id, question, answer, created_at FROM conversations WHERE tenant_id = ? ORDER BY created_at DESC LIMIT 20", (tenant_id,)).fetchall()]
            finally:
                conn.close()
        chain = self.verify_audit_chain(tenant_id)
        return {
            "tenant_id": tenant_id,
            "organization": {
                "name": org["name"],
                "plan": org["plan"],
                "status": org["status"],
                "retention_days": org["retention_days"],
            },
            "usage": {
                "users": users_cnt,
                "max_users": org["max_users"],
                "documents": docs_cnt,
                "max_docs": org["max_docs"],
                "chunks": chunks_cnt,
                "storage_bytes": used_bytes,
                "max_storage_mb": org["max_storage_mb"],
                "graph_nodes": nodes_cnt,
                "graph_edges": edges_cnt,
            },
            "connectors": connectors,
            "recent_conversations": convs,
            "audit_chain": chain,
            "cloud_independent": True,
        }

    def list_users(self, tenant_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            conn = self._conn()
            try:
                rows = conn.execute(
                    "SELECT user_id, email, full_name, role, status, created_at FROM users WHERE tenant_id = ? ORDER BY created_at",
                    (tenant_id,),
                ).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()

    def verify_audit_chain(self, tenant_id: str) -> Dict[str, Any]:
        with self._lock:
            conn = self._conn()
            try:
                rows = conn.execute(
                    "SELECT * FROM audit_trail WHERE tenant_id = ? ORDER BY seq ASC",
                    (tenant_id,),
                ).fetchall()
            finally:
                conn.close()
        expected_prev = "0" * 64
        head = expected_prev
        for row in rows:
            r = dict(row)
            if r["prev_hash"] != expected_prev:
                return {"valid": False, "checked": r["seq"], "head": head}
            payload = json.dumps(
                {
                    "event_id": r["event_id"],
                    "tenant_id": r["tenant_id"],
                    "at": r["at"],
                    "actor": r["actor"],
                    "role": r["role"],
                    "event_type": r["event_type"],
                    "target": r["target"],
                    "outcome": r["outcome"],
                    "details": json.loads(r["details_json"]),
                    "prev_hash": r["prev_hash"],
                },
                sort_keys=True,
                separators=(",", ":"),
            )
            calc = hashlib.sha256(payload.encode("utf-8")).hexdigest()
            if not hmac.compare_digest(calc, r["hash"]):
                return {"valid": False, "checked": r["seq"], "head": head}
            expected_prev = calc
            head = calc
        return {"valid": True, "checked": len(rows), "head": head}

    def list_audit(self, tenant_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        with self._lock:
            conn = self._conn()
            try:
                rows = conn.execute(
                    "SELECT event_id, at, actor, role, event_type, target, outcome, details_json, hash FROM audit_trail WHERE tenant_id = ? ORDER BY seq DESC LIMIT ?",
                    (tenant_id, limit),
                ).fetchall()
            finally:
                conn.close()
        out = []
        for r in rows:
            d = dict(r)
            d["details"] = json.loads(d.pop("details_json"))
            out.append(d)
        return out

    def list_organizations_admin(self) -> List[Dict[str, Any]]:
        """Metadata-only admin view (zero raw customer document content exposed)."""
        with self._lock:
            conn = self._conn()
            try:
                orgs = conn.execute(
                    "SELECT tenant_id, name, plan, status, max_users, max_docs, max_storage_mb, created_at FROM organizations WHERE tenant_id != 'innerchispa-system' ORDER BY created_at DESC"
                ).fetchall()
                result = []
                for o in orgs:
                    tid = o["tenant_id"]
                    u_cnt = conn.execute("SELECT COUNT(*) FROM users WHERE tenant_id = ?", (tid,)).fetchone()[0]
                    d_cnt, b_sum = conn.execute("SELECT COUNT(*), COALESCE(SUM(size_bytes), 0) FROM documents WHERE tenant_id = ?", (tid,)).fetchone()
                    result.append({**dict(o), "users_count": u_cnt, "docs_count": d_cnt, "storage_bytes": b_sum})
                return result
            finally:
                conn.close()

    def export_tenant_bundle(self, *, tenant_id: str, actor: str, actor_role: str) -> Dict[str, Any]:
        """Exports a complete, verifiable tenant backup bundle (metadata + base64 raw docs + audit)."""
        docs = self.list_documents(tenant_id)
        doc_payloads = []
        for d in docs:
            full = self.fetch_document(tenant_id, d["doc_id"])
            raw = full["content"].encode("utf-8")
            doc_payloads.append(
                {
                    "doc_id": full["doc_id"],
                    "title": full["title"],
                    "filename": full["filename"],
                    "doc_type": full["doc_type"],
                    "source_type": full["source_type"],
                    "sha256": full["sha256"],
                    "content_b64": base64.b64encode(raw).decode("ascii"),
                }
            )
        status_obj = self.get_tenant_status(tenant_id)
        bundle = {
            "schema_version": "1.0",
            "exported_at": now_iso(),
            "tenant_id": tenant_id,
            "organization": status_obj["organization"],
            "documents": doc_payloads,
            "audit_chain": status_obj["audit_chain"],
        }
        bundle["bundle_sha256"] = hashlib.sha256(
            json.dumps(bundle, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        with self._lock:
            conn = self._conn()
            try:
                self._append_audit_locked(
                    conn,
                    tenant_id=tenant_id,
                    actor=actor,
                    role=actor_role,
                    event_type="tenant.exported",
                    target=tenant_id,
                    outcome="OK",
                    details={"docs": len(doc_payloads), "bundle_sha256": bundle["bundle_sha256"]},
                )
                conn.commit()
            finally:
                conn.close()
        return bundle

    def restore_tenant_bundle(self, *, bundle: Dict[str, Any], actor: str, actor_role: str) -> Dict[str, Any]:
        """Restores a tenant backup bundle into this store and verifies every document SHA-256."""
        tid = bundle["tenant_id"]
        org = bundle["organization"]
        try:
            self.create_organization(tenant_id=tid, name=org["name"], plan=org.get("plan", "cloud_essential"), actor=actor, actor_role=actor_role)
        except SaaSError as exc:
            if exc.status_code != 409:
                raise
        restored = 0
        for d in bundle.get("documents", []):
            raw = base64.b64decode(d["content_b64"].encode("ascii"))
            calc = hashlib.sha256(raw).hexdigest()
            if not hmac.compare_digest(calc, d["sha256"]):
                raise SaaSError(400, f"Backup integrity mismatch on {d['filename']}")
            self.upload_document(
                tenant_id=tid,
                title=d["title"],
                filename=d["filename"],
                content_bytes=raw,
                doc_type=d.get("doc_type", "document"),
                source_type=d.get("source_type", "direct_upload"),
                actor=actor,
                actor_role=actor_role,
            )
            restored += 1
        return {"tenant_id": tid, "restored_documents": restored, "status": "RESTORED_VERIFIED"}

    # ------------------------------------------------------------------
    # Access Recovery (Time-Limited Single-Use Hashed Reset Token)
    # ------------------------------------------------------------------

    def request_password_recovery(self, email: str) -> Dict[str, Any]:
        clean = (email or "").strip().lower()
        with self._lock:
            conn = self._conn()
            try:
                row = conn.execute("SELECT user_id, tenant_id, email, role FROM users WHERE email = ?", (clean,)).fetchone()
                if not row:
                    # Do not leak user existence in production UI; return generic response
                    return {"accepted": True, "expires_in_seconds": 900}
                raw = f"icr_{secrets.token_urlsafe(24)}"
                h = hashlib.sha256(raw.encode("utf-8")).hexdigest()
                exp = (now_dt() + datetime.timedelta(seconds=900)).isoformat()
                conn.execute(
                    "UPDATE users SET reset_token_hash = ?, reset_expires_at = ? WHERE user_id = ?",
                    (h, exp, row["user_id"]),
                )
                self._append_audit_locked(
                    conn,
                    tenant_id=row["tenant_id"],
                    actor=clean,
                    role=row["role"],
                    event_type="auth.recovery_requested",
                    target=row["user_id"],
                    outcome="OK",
                )
                conn.commit()
                return {"accepted": True, "expires_in_seconds": 900, "delivery_preview_token": raw}
            finally:
                conn.close()

    def confirm_password_recovery(self, email: str, recovery_token: str, new_password: str) -> Dict[str, Any]:
        clean = (email or "").strip().lower()
        pw_hash = hash_password(new_password)
        tok_hash = hashlib.sha256((recovery_token or "").encode("utf-8")).hexdigest()
        now_s = now_iso()
        with self._lock:
            conn = self._conn()
            try:
                row = conn.execute(
                    "SELECT user_id, tenant_id, role, reset_token_hash, reset_expires_at FROM users WHERE email = ?",
                    (clean,),
                ).fetchone()
                if not row or not row["reset_token_hash"] or not hmac.compare_digest(row["reset_token_hash"], tok_hash):
                    raise SaaSError(400, "Invalid or expired recovery token")
                if not row["reset_expires_at"] or row["reset_expires_at"] < now_s:
                    raise SaaSError(400, "Recovery token has expired")
                conn.execute(
                    "UPDATE users SET password_hash = ?, reset_token_hash = NULL, reset_expires_at = NULL WHERE user_id = ?",
                    (pw_hash, row["user_id"]),
                )
                # Revoke existing sessions on password reset
                conn.execute("UPDATE sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL", (now_s, row["user_id"]))
                self._append_audit_locked(
                    conn,
                    tenant_id=row["tenant_id"],
                    actor=clean,
                    role=row["role"],
                    event_type="auth.password_reset",
                    target=row["user_id"],
                    outcome="OK",
                )
                conn.commit()
                return {"reset": True, "email": clean}
            finally:
                conn.close()

    # ------------------------------------------------------------------
    # OAuth 2.0 Dynamic Registration + Authorization Code PKCE (S256)
    # ------------------------------------------------------------------

    def register_oauth_client(self, client_name: str, redirect_uris: List[str]) -> Dict[str, Any]:
        clean_uris = [u.strip() for u in (redirect_uris or []) if u and u.strip().startswith(("https://", "http://127.0.0.1", "http://localhost"))]
        if not clean_uris:
            raise SaaSError(400, "At least one valid https:// or loopback redirect_uri is required")
        cid = f"ic_cli_{secrets.token_hex(8)}"
        at = now_iso()
        with self._lock:
            conn = self._conn()
            try:
                conn.execute(
                    "INSERT INTO oauth_clients (client_id, client_name, redirect_uris_json, created_at) VALUES (?, ?, ?, ?)",
                    (cid, (client_name or "ChatGPT MCP Client").strip()[:80], json.dumps(clean_uris), at),
                )
                conn.commit()
            finally:
                conn.close()
        return {
            "client_id": cid,
            "client_name": (client_name or "ChatGPT MCP Client").strip()[:80],
            "redirect_uris": clean_uris,
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        }

    def get_oauth_client(self, client_id: str) -> Dict[str, Any]:
        with self._lock:
            conn = self._conn()
            try:
                row = conn.execute("SELECT * FROM oauth_clients WHERE client_id = ?", (client_id,)).fetchone()
                if not row:
                    raise SaaSError(400, "Unknown OAuth client_id")
                return {
                    "client_id": row["client_id"],
                    "client_name": row["client_name"],
                    "redirect_uris": json.loads(row["redirect_uris_json"]),
                }
            finally:
                conn.close()

    def create_oauth_auth_code(
        self,
        *,
        client_id: str,
        redirect_uri: str,
        scope: str,
        code_challenge: str,
        code_challenge_method: str,
        principal: Dict[str, Any],
    ) -> str:
        cli = self.get_oauth_client(client_id)
        if redirect_uri not in cli["redirect_uris"]:
            raise SaaSError(400, "redirect_uri does not match registered client")
        if code_challenge_method != "S256" or not code_challenge or len(code_challenge) < 32:
            raise SaaSError(400, "PKCE S256 code_challenge is mandatory")
        if principal["role"] == "superadmin" and principal["tenant_id"] == "innerchispa-system":
            raise SaaSError(403, "Sign in as a tenant user (not platform superadmin) to authorize organization MCP access")
        req_scopes = [s for s in (scope or "brain:read").split() if s == "brain:read"]
        if not req_scopes:
            raise SaaSError(400, "Only scope 'brain:read' is permitted in read-only commercial MCP v1")

        raw_code = f"icc_{secrets.token_urlsafe(32)}"
        code_hash = hashlib.sha256(raw_code.encode("utf-8")).hexdigest()
        at = now_dt()
        exp = (at + datetime.timedelta(seconds=300)).isoformat()
        with self._lock:
            conn = self._conn()
            try:
                conn.execute(
                    """
                    INSERT INTO oauth_auth_codes (
                        code_hash, client_id, user_id, tenant_id, role, redirect_uri, scope,
                        code_challenge, code_challenge_method, expires_at, used_at, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'S256', ?, NULL, ?)
                    """,
                    (code_hash, client_id, principal["user_id"], principal["tenant_id"], principal["role"], redirect_uri, "brain:read", code_challenge, exp, at.isoformat()),
                )
                self._append_audit_locked(
                    conn,
                    tenant_id=principal["tenant_id"],
                    actor=principal["email"],
                    role=principal["role"],
                    event_type="oauth.code_issued",
                    target=client_id,
                    outcome="OK",
                    details={"scope": "brain:read"},
                )
                conn.commit()
            finally:
                conn.close()
        return raw_code

    def exchange_oauth_code(
        self,
        *,
        client_id: str,
        code: str,
        redirect_uri: str,
        code_verifier: str,
        audience: str,
    ) -> Dict[str, Any]:
        code_hash = hashlib.sha256((code or "").encode("utf-8")).hexdigest()
        now_s = now_iso()
        with self._lock:
            conn = self._conn()
            try:
                row = conn.execute("SELECT * FROM oauth_auth_codes WHERE code_hash = ?", (code_hash,)).fetchone()
                if not row or row["client_id"] != client_id or row["redirect_uri"] != redirect_uri:
                    raise SaaSError(400, "Invalid authorization code or client binding")
                if row["used_at"] is not None:
                    raise SaaSError(400, "Authorization code already consumed (replay blocked)")
                if row["expires_at"] < now_s:
                    raise SaaSError(400, "Authorization code expired")

                # Verify PKCE S256
                calc_chal = base64.urlsafe_b64encode(hashlib.sha256((code_verifier or "").encode("ascii")).digest()).rstrip(b"=").decode("ascii")
                if not hmac.compare_digest(calc_chal, row["code_challenge"]):
                    raise SaaSError(400, "PKCE S256 code_verifier mismatch")

                # Consume code atomically
                cur = conn.execute(
                    "UPDATE oauth_auth_codes SET used_at = ? WHERE code_hash = ? AND used_at IS NULL",
                    (now_s, code_hash),
                )
                if cur.rowcount == 0:
                    raise SaaSError(400, "Authorization code already consumed")

                access_tok = f"icm_{secrets.token_urlsafe(32)}"
                access_hash = hashlib.sha256(access_tok.encode("utf-8")).hexdigest()
                refresh_tok = f"icrf_{secrets.token_urlsafe(32)}"
                refresh_hash = hashlib.sha256(refresh_tok.encode("utf-8")).hexdigest()
                at = now_dt()
                acc_exp = (at + datetime.timedelta(seconds=3600)).isoformat()
                ref_exp = (at + datetime.timedelta(days=30)).isoformat()

                conn.execute(
                    """
                    INSERT INTO sessions (token_hash, user_id, tenant_id, role, token_kind, scopes, audience, expires_at, revoked_at, created_at)
                    VALUES (?, ?, ?, ?, 'mcp_oauth', ?, ?, ?, NULL, ?)
                    """,
                    (access_hash, row["user_id"], row["tenant_id"], row["role"], row["scope"], audience, acc_exp, at.isoformat()),
                )
                conn.execute(
                    """
                    INSERT INTO oauth_refresh_tokens (refresh_hash, client_id, user_id, tenant_id, role, scope, expires_at, revoked_at, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?)
                    """,
                    (refresh_hash, client_id, row["user_id"], row["tenant_id"], row["role"], row["scope"], ref_exp, at.isoformat()),
                )
                self._append_audit_locked(
                    conn,
                    tenant_id=row["tenant_id"],
                    actor=row["user_id"],
                    role=row["role"],
                    event_type="oauth.token_exchanged",
                    target=client_id,
                    outcome="OK",
                    details={"scope": row["scope"], "audience": audience},
                )
                conn.commit()
                return {
                    "access_token": access_tok,
                    "token_type": "Bearer",
                    "expires_in": 3600,
                    "refresh_token": refresh_tok,
                    "scope": row["scope"],
                }
            finally:
                conn.close()

    def refresh_oauth_token(self, *, client_id: str, refresh_token: str, audience: str) -> Dict[str, Any]:
        ref_hash = hashlib.sha256((refresh_token or "").encode("utf-8")).hexdigest()
        now_s = now_iso()
        with self._lock:
            conn = self._conn()
            try:
                row = conn.execute("SELECT * FROM oauth_refresh_tokens WHERE refresh_hash = ?", (ref_hash,)).fetchone()
                if not row or row["client_id"] != client_id or row["revoked_at"] is not None or row["expires_at"] < now_s:
                    raise SaaSError(401, "Invalid, revoked, or expired refresh_token")
                # Rotate refresh token (revoke old, issue new)
                conn.execute("UPDATE oauth_refresh_tokens SET revoked_at = ? WHERE refresh_hash = ?", (now_s, ref_hash))

                access_tok = f"icm_{secrets.token_urlsafe(32)}"
                access_hash = hashlib.sha256(access_tok.encode("utf-8")).hexdigest()
                new_refresh = f"icrf_{secrets.token_urlsafe(32)}"
                new_ref_hash = hashlib.sha256(new_refresh.encode("utf-8")).hexdigest()
                at = now_dt()
                acc_exp = (at + datetime.timedelta(seconds=3600)).isoformat()
                ref_exp = (at + datetime.timedelta(days=30)).isoformat()

                conn.execute(
                    """
                    INSERT INTO sessions (token_hash, user_id, tenant_id, role, token_kind, scopes, audience, expires_at, revoked_at, created_at)
                    VALUES (?, ?, ?, ?, 'mcp_oauth', ?, ?, ?, NULL, ?)
                    """,
                    (access_hash, row["user_id"], row["tenant_id"], row["role"], row["scope"], audience, acc_exp, at.isoformat()),
                )
                conn.execute(
                    """
                    INSERT INTO oauth_refresh_tokens (refresh_hash, client_id, user_id, tenant_id, role, scope, expires_at, revoked_at, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?)
                    """,
                    (new_ref_hash, client_id, row["user_id"], row["tenant_id"], row["role"], row["scope"], ref_exp, at.isoformat()),
                )
                self._append_audit_locked(
                    conn,
                    tenant_id=row["tenant_id"],
                    actor=row["user_id"],
                    role=row["role"],
                    event_type="oauth.token_refreshed",
                    target=client_id,
                    outcome="OK",
                )
                conn.commit()
                return {
                    "access_token": access_tok,
                    "token_type": "Bearer",
                    "expires_in": 3600,
                    "refresh_token": new_refresh,
                    "scope": row["scope"],
                }
            finally:
                conn.close()

    # ------------------------------------------------------------------
    # Connectors (Notion / Google Drive Incremental Sync), Onboarding & Support
    # ------------------------------------------------------------------

    def configure_connector(
        self,
        *,
        tenant_id: str,
        provider: str,
        authorized_scope: str,
        source_refs: List[str],
        actor: str,
        actor_role: str,
    ) -> Dict[str, Any]:
        if provider not in {"direct_upload", "notion", "google_drive"}:
            raise SaaSError(400, f"MVP supports connectors: direct_upload, notion, google_drive (got {provider!r})")
        at = now_iso()
        cfg = {"authorized_scope": authorized_scope.strip(), "source_refs": [s.strip() for s in source_refs if s.strip()][:50]}
        with self._lock:
            conn = self._conn()
            try:
                cur = conn.execute(
                    "UPDATE connectors SET status = 'connected', config_json = ?, updated_at = ? WHERE tenant_id = ? AND provider = ?",
                    (json.dumps(cfg), at, tenant_id, provider),
                )
                if cur.rowcount == 0:
                    raise SaaSError(404, "Connector not found for tenant")
                self._append_audit_locked(
                    conn,
                    tenant_id=tenant_id,
                    actor=actor,
                    role=actor_role,
                    event_type="connector.configured",
                    target=provider,
                    outcome="CONNECTED",
                    details={"sources_count": len(cfg["source_refs"])},
                )
                conn.commit()
                return {"tenant_id": tenant_id, "provider": provider, "status": "connected", "config": cfg, "updated_at": at}
            finally:
                conn.close()

    def sync_connector_items(
        self,
        *,
        tenant_id: str,
        provider: str,
        items: List[Dict[str, Any]],
        actor: str,
        actor_role: str,
    ) -> Dict[str, Any]:
        """Incremental, deduplicated ingestion for authorized connector items (Notion pages / Drive docs)."""
        if provider not in {"notion", "google_drive", "direct_upload"}:
            raise SaaSError(400, f"Unsupported provider {provider!r}")
        indexed = 0
        deduped = 0
        doc_ids: List[str] = []
        for item in items[:50]:
            title = str(item.get("title") or "Synced Item").strip()
            body = str(item.get("content") or "").strip()
            if not body:
                continue
            ext_id = re.sub(r"[^a-zA-Z0-9._-]", "_", str(item.get("external_id") or title))[:48]
            res = self.upload_document(
                tenant_id=tenant_id,
                title=title,
                filename=f"{provider}_{ext_id}.md",
                content_bytes=body.encode("utf-8"),
                doc_type=str(item.get("doc_type") or "document"),
                source_type=provider,
                actor=actor,
                actor_role=actor_role,
            )
            doc_ids.append(res["doc_id"])
            if res.get("deduplicated"):
                deduped += 1
            else:
                indexed += 1
        return {
            "tenant_id": tenant_id,
            "provider": provider,
            "synced_at": now_iso(),
            "indexed": indexed,
            "deduplicated": deduped,
            "doc_ids": doc_ids,
        }

    def get_onboarding_checklist(self, tenant_id: str) -> Dict[str, Any]:
        st = self.get_tenant_status(tenant_id)
        u = st["usage"]
        with self._lock:
            conn = self._conn()
            try:
                has_mcp = conn.execute("SELECT 1 FROM sessions WHERE tenant_id = ? AND token_kind = 'mcp_oauth' LIMIT 1", (tenant_id,)).fetchone() is not None
                has_export = conn.execute("SELECT 1 FROM audit_trail WHERE tenant_id = ? AND event_type = 'tenant.exported' LIMIT 1", (tenant_id,)).fetchone() is not None
            finally:
                conn.close()
        steps = [
            {"id": "org_active", "title": "Organization provisioned & admin signed in", "done": st["organization"]["status"] == "active"},
            {"id": "first_doc", "title": "First document uploaded & SHA-256 verified", "done": u["documents"] >= 1},
            {"id": "graph_built", "title": "Knowledge graph generated from real documents", "done": u["graph_nodes"] >= 2},
            {"id": "first_query", "title": "Grounded question answered with source citations", "done": len(st["recent_conversations"]) >= 1},
            {"id": "team_invited", "title": "Second team member invited with RBAC role", "done": u["users"] >= 2},
            {"id": "mcp_connected", "title": "Read-only ChatGPT OAuth MCP token issued", "done": has_mcp},
            {"id": "backup_verified", "title": "First verifiable tenant backup exported", "done": has_export},
        ]
        done_cnt = sum(1 for x in steps if x["done"])
        return {"tenant_id": tenant_id, "completed": done_cnt, "total": len(steps), "percent": round((done_cnt / len(steps)) * 100), "steps": steps}

    def create_support_ticket(self, *, tenant_id: str, subject: str, message: str, severity: str, actor: str, actor_role: str) -> Dict[str, Any]:
        sev = severity.upper() if severity.upper() in {"P1", "P2", "P3"} else "P3"
        tid = f"sup_{secrets.token_hex(6)}"
        at = now_iso()
        with self._lock:
            conn = self._conn()
            try:
                conn.execute(
                    "INSERT INTO support_tickets (ticket_id, tenant_id, subject, message, severity, status, created_by, created_at) VALUES (?, ?, ?, ?, ?, 'open', ?, ?)",
                    (tid, tenant_id, subject.strip()[:120], message.strip()[:2000], sev, actor, at),
                )
                self._append_audit_locked(
                    conn,
                    tenant_id=tenant_id,
                    actor=actor,
                    role=actor_role,
                    event_type="support.ticket_created",
                    target=tid,
                    outcome="OPEN",
                    details={"severity": sev},
                )
                conn.commit()
            finally:
                conn.close()
        return {"ticket_id": tid, "tenant_id": tenant_id, "subject": subject.strip()[:120], "severity": sev, "status": "open", "created_at": at}

    def list_support_tickets(self, tenant_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock:
            conn = self._conn()
            try:
                if tenant_id:
                    rows = conn.execute("SELECT * FROM support_tickets WHERE tenant_id = ? ORDER BY created_at DESC LIMIT 50", (tenant_id,)).fetchall()
                else:
                    rows = conn.execute("SELECT * FROM support_tickets ORDER BY created_at DESC LIMIT 50").fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()

    def update_org_plan(self, *, tenant_id: str, plan: str, actor: str, actor_role: str) -> Dict[str, Any]:
        if plan not in PLAN_DEFAULTS:
            raise SaaSError(400, f"Invalid plan {plan!r}")
        lim = PLAN_DEFAULTS[plan]
        at = now_iso()
        with self._lock:
            conn = self._conn()
            try:
                cur = conn.execute(
                    "UPDATE organizations SET plan = ?, max_users = ?, max_docs = ?, max_storage_mb = ?, updated_at = ? WHERE tenant_id = ?",
                    (plan, lim["max_users"], lim["max_docs"], lim["max_storage_mb"], at, tenant_id),
                )
                if cur.rowcount == 0:
                    raise SaaSError(404, "Organization not found")
                self._append_audit_locked(
                    conn,
                    tenant_id=tenant_id,
                    actor=actor,
                    role=actor_role,
                    event_type="org.plan_updated",
                    target=tenant_id,
                    outcome="OK",
                    details={"plan": plan, **lim},
                )
                conn.commit()
                return {"tenant_id": tenant_id, "plan": plan, **lim}
            finally:
                conn.close()

    def create_platform_backup_snapshot(self, *, actor: str, actor_role: str) -> Dict[str, Any]:
        """Creates a verified SHA-256 ZIP snapshot of SQLite DB + tenant raw storage."""
        bdir = self.data_dir / "backups"
        bdir.mkdir(parents=True, exist_ok=True)
        ts = now_dt().strftime("%Y%m%dT%H%M%SZ")
        snap_path = bdir / f"innerchispa_saas_backup_{ts}.zip"
        with self._lock:
            with zipfile.ZipFile(snap_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                if self.db_path.is_file():
                    zf.write(self.db_path, arcname="second_brain_saas.sqlite3")
                for p in sorted(self.storage_root.rglob("*")):
                    if p.is_file():
                        zf.write(p, arcname=f"storage/{p.relative_to(self.storage_root).as_posix()}")
            raw = snap_path.read_bytes()
            sha = hashlib.sha256(raw).hexdigest()
            conn = self._conn()
            try:
                self._append_audit_locked(
                    conn,
                    tenant_id="innerchispa-system",
                    actor=actor,
                    role=actor_role,
                    event_type="platform.backup_snapshot",
                    target=snap_path.name,
                    outcome="VERIFIED",
                    details={"size_bytes": len(raw), "sha256": sha},
                )
                conn.commit()
            finally:
                conn.close()
        return {"backup_file": snap_path.name, "size_bytes": len(raw), "sha256": sha, "created_at": now_iso()}
