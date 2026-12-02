"""End-to-End Multi-Tenant Isolation, Knowledge Graph, Commercial MCP & Backup/Restore Tests for InnerChispa Second Brain SaaS."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from saas.app import create_saas_app


class SecondBrainSaaSMVPTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.app = create_saas_app(data_dir=Path(self.tmp.name) / "primary")
        self.store = self.app.state.store
        self.store.bootstrap_platform_admin("admin@innerchispa.us", "SuperSecret!2026")
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _login(self, email: str, password: str) -> str:
        r = self.client.post("/api/auth/login", json={"email": email, "password": password})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["access_token"]

    def test_full_12_step_commercial_onboarding_multitenant_isolation_mcp_and_restore(self) -> None:
        # 0. Liveness & fail-closed security gates
        self.assertEqual(self.client.get("/api/livez").status_code, 200)
        self.assertEqual(self.client.get("/api/tenant/overview").status_code, 401)
        self.assertEqual(self.client.get("/api/tenant/overview?token=leaked").status_code, 400)
        self.assertEqual(self.client.get("/.well-known/oauth-protected-resource").status_code, 200)

        # 1. Superadmin creates TWO fictional organizations (org-helios & org-meridian)
        sa_tok = self._login("admin@innerchispa.us", "SuperSecret!2026")
        sa_h = {"Authorization": f"Bearer {sa_tok}"}

        r_org_a = self.client.post(
            "/api/admin/orgs",
            headers=sa_h,
            json={
                "tenant_id": "org-helios",
                "name": "Helios Energy Latam",
                "plan": "cloud_professional",
                "admin_email": "elena@helios-energy.example",
                "admin_name": "Elena Vargas",
                "admin_password": "HeliosPassword!2026",
            },
        )
        self.assertEqual(r_org_a.status_code, 201, r_org_a.text)

        r_org_b = self.client.post(
            "/api/admin/orgs",
            headers=sa_h,
            json={
                "tenant_id": "org-meridian",
                "name": "Meridian Logistics Group",
                "plan": "cloud_essential",
                "admin_email": "marco@meridian-logistics.example",
                "admin_name": "Marco Silva",
                "admin_password": "MeridianPassword!2026",
            },
        )
        self.assertEqual(r_org_b.status_code, 201, r_org_b.text)

        # Superadmin privacy guard: superadmin CANNOT call private tenant knowledge endpoints indiscriminately
        self.assertEqual(self.client.get("/api/tenant/documents", headers=sa_h).status_code, 403)
        orgs_admin = self.client.get("/api/admin/orgs", headers=sa_h).json()["organizations"]
        self.assertEqual(len(orgs_admin), 2)

        # 2. Real login for both tenant admins + bad password rejected (401)
        self.assertEqual(
            self.client.post("/api/auth/login", json={"email": "elena@helios-energy.example", "password": "wrong"}).status_code,
            401,
        )
        tok_a = self._login("elena@helios-energy.example", "HeliosPassword!2026")
        tok_b = self._login("marco@meridian-logistics.example", "MeridianPassword!2026")
        ha = {"Authorization": f"Bearer {tok_a}"}
        hb = {"Authorization": f"Bearer {tok_b}"}

        # 3. Upload fictional documents to Org A (Helios) and Org B (Meridian)
        doc_a = self.client.post(
            "/api/tenant/documents",
            headers=ha,
            json={
                "title": "SolarCore Grid Outage Escalation SOP",
                "filename": "solarcore_outage_sop.md",
                "doc_type": "procedure",
                "content": (
                    "Project: SolarCore Telemetry\n"
                    "System: GridWatch Inverter Bus\n"
                    "Procedure: Escalate P1 inverter disconnect within 15 minutes to NOC Lead.\n\n"
                    "## Escalation Matrix\n"
                    "Verify battery bank reserve and trigger secondary relay check."
                ),
            },
        )
        self.assertEqual(doc_a.status_code, 201, doc_a.text)
        doc_a_id = doc_a.json()["doc_id"]
        self.assertGreaterEqual(doc_a.json()["graph_nodes_added"], 3)

        doc_b = self.client.post(
            "/api/tenant/documents",
            headers=hb,
            json={
                "title": "Meridian ColdChain Customs Secret Tariff",
                "filename": "meridian_tariff.md",
                "doc_type": "document",
                "content": (
                    "Project: ColdChain Express\n"
                    "System: ReeferTrack Sensors\n"
                    "Confidential tariff code ZX-9941 applies only to Meridian Logistics Group."
                ),
            },
        )
        self.assertEqual(doc_b.status_code, 201, doc_b.text)
        doc_b_id = doc_b.json()["doc_id"]

        # 4. Graph & Grounded Q&A for Org A
        graph_a = self.client.get("/api/tenant/graph", headers=ha).json()
        self.assertEqual(graph_a["tenant_id"], "org-helios")
        self.assertGreaterEqual(len(graph_a["nodes"]), 3)
        self.assertGreaterEqual(len(graph_a["edges"]), 2)
        node_labels_a = " ".join(n["label"] for n in graph_a["nodes"])
        self.assertIn("SolarCore Telemetry", node_labels_a)
        self.assertNotIn("ColdChain", node_labels_a)

        ask_a = self.client.post("/api/tenant/ask", headers=ha, json={"question": "How fast do we escalate SolarCore inverter disconnect?"})
        self.assertEqual(ask_a.status_code, 200)
        self.assertEqual(ask_a.json()["citations"][0]["doc_id"], doc_a_id)

        # 5. STRICT MULTI-TENANT ISOLATION PROOF (Org A cannot read/search/fetch Org B)
        self.assertEqual(self.client.get(f"/api/tenant/documents/{doc_b_id}", headers=ha).status_code, 404)
        cross_ask = self.client.post("/api/tenant/ask", headers=ha, json={"question": "ZX-9941 ColdChain tariff"})
        self.assertEqual(cross_ask.json()["citations"], [])

        # 6. COMMERCIAL READ-ONLY OAUTH MCP PROOF (7 tools + server-derived tenant_id + revocation)
        mcp_tok_res = self.client.post("/api/auth/mcp-token", headers=ha, json={"ttl_seconds": 600})
        self.assertEqual(mcp_tok_res.status_code, 200)
        mcp_tok = mcp_tok_res.json()["access_token"]
        hmcp = {"Authorization": f"Bearer {mcp_tok}"}

        # Unauthenticated MCP rejected (401)
        self.assertEqual(self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).status_code, 401)

        tools_res = self.client.post("/mcp", headers=hmcp, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).json()
        tool_names = [t["name"] for t in tools_res["result"]["tools"]]
        self.assertEqual(
            tool_names,
            [
                "search_knowledge",
                "fetch_document",
                "list_sources",
                "get_entity_context",
                "get_project_summary",
                "get_company_procedures",
                "get_memory_status",
            ],
        )

        # Even if LLM attempts to inject tenant_id="org-meridian", server strictly enforces token's org-helios!
        mcp_cross = self.client.post(
            "/mcp",
            headers=hmcp,
            json={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "search_knowledge", "arguments": {"query": "ZX-9941", "tenant_id": "org-meridian"}},
            },
        ).json()
        self.assertEqual(mcp_cross["result"]["structuredContent"]["tenant_id"], "org-helios")
        self.assertEqual(mcp_cross["result"]["structuredContent"]["results"], [])

        mcp_fetch_b = self.client.post(
            "/mcp",
            headers=hmcp,
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "fetch_document", "arguments": {"doc_id": doc_b_id}},
            },
        ).json()
        self.assertIn("error", mcp_fetch_b)

        mcp_status = self.client.post(
            "/mcp",
            headers=hmcp,
            json={"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "get_memory_status", "arguments": {}}},
        ).json()
        self.assertEqual(mcp_status["result"]["structuredContent"]["usage"]["documents"], 1)

        # Revoke MCP token -> immediately rejected with 401
        self.assertEqual(self.client.post("/oauth/revoke", headers=ha, json={"token": mcp_tok}).status_code, 200)
        self.assertEqual(
            self.client.post("/mcp", headers=hmcp, json={"jsonrpc": "2.0", "id": 5, "method": "tools/list"}).status_code,
            401,
        )

        # 7. Second user invitation & RBAC check (viewer cannot upload or invite!)
        inv = self.client.post(
            "/api/tenant/users",
            headers=ha,
            json={"email": "viewer@helios-energy.example", "full_name": "Ana Viewer", "role": "viewer", "password": "ViewerPass!2026"},
        )
        self.assertEqual(inv.status_code, 201)
        tok_v = self._login("viewer@helios-energy.example", "ViewerPass!2026")
        hv = {"Authorization": f"Bearer {tok_v}"}
        self.assertEqual(
            self.client.post("/api/tenant/documents", headers=hv, json={"title": "Blocked", "content": "nope"}).status_code,
            403,
        )
        self.assertEqual(self.client.get("/api/tenant/documents", headers=hv).status_code, 200)

        # 8. Export & Verified Disaster-Recovery Restore into a completely fresh cloud DB
        export_res = self.client.post("/api/tenant/export", headers=ha)
        self.assertEqual(export_res.status_code, 200)
        bundle = export_res.json()
        self.assertEqual(len(bundle["documents"]), 1)

        dr_app = create_saas_app(data_dir=Path(self.tmp.name) / "dr_restore")
        dr_store = dr_app.state.store
        restored = dr_store.restore_tenant_bundle(bundle=bundle, actor="dr-operator", actor_role="superadmin")
        self.assertEqual(restored["restored_documents"], 1)
        self.assertEqual(len(dr_store.list_documents("org-helios")), 1)
        self.assertGreaterEqual(len(dr_store.get_graph("org-helios")["nodes"]), 3)
        self.assertTrue(dr_store.verify_audit_chain("org-helios")["valid"])

        # 9. Org suspension blocks login & API immediately
        self.assertEqual(self.client.post("/api/admin/orgs/org-meridian/status", headers=sa_h, json={"status": "suspended"}).status_code, 200)
        self.assertEqual(self.client.get("/api/tenant/overview", headers=hb).status_code, 403)

    def test_ui_assets_safe_no_innerhtml_no_storage(self) -> None:
        html = self.client.get("/")
        self.assertEqual(html.status_code, 200)
        self.assertIn("InnerChispa Cloud", html.text)
        self.assertNotIn("innerHTML", html.text)

        js = self.client.get("/assets/app.js")
        self.assertEqual(js.status_code, 200)
        self.assertNotIn("innerHTML", js.text)
        self.assertNotIn("localStorage", js.text)
        self.assertNotIn("sessionStorage", js.text)


if __name__ == "__main__":
    unittest.main()
