# COST_MODEL.md — Unit Economics & Commercial Pricing Guardrails

**Correlation ID:** `INNEROS-BRAIN-CLOUD-20261201`
**Status:** Draft engineering cost model — **NO public customer pricing published until live Vultr billing & inference costs are measured.**

---

## 1. Current Baseline Infrastructure Cost (Pending Live Vultr API Confirmation)

| Resource | Owner-Reported / Observed Status | Verification Status |
| :--- | :--- | :--- |
| Existing Vultr VPS (`45.77.164.161`, `vultr.innerchispa.us`) | ~USD 6.00 / month (reported by owner) | **UNVERIFIED via API** — blocked by `Vultr API 401: Unauthorized IP address 191.99.23.143` |
| Vultr Credits | `USD 250.00` (cached fabric report) | Expiration date pending live API check |
| Cloudflare DNS (`innerchispa.us`) | Free / existing account (`26` DNS records) | **VERIFIED** (`permissions_ok: true`) |
| Local AMD 1.5 / Intel 1.4 | `$0.00` cloud spend (development & optional local-inference mode ONLY — NOT a cloud runtime dependency) | **VERIFIED** |

---

## 2. Unit Cost Drivers to Measure Before Publishing Prices

1. **Compute (Cloud API + Portal + Commercial MCP):** Lightweight FastAPI + SQLite/WAL fits on USD 6–12/mo VPS for initial pilot (5–15 small orgs); dedicated Enterprise Private VPS starts at USD 12–24/mo per isolated tenant.
2. **Durable Object Storage & Backups:** Raw documents + encrypted off-site backups (~USD 0.015–0.025 / GB-month on S3-compatible / Vultr Object Storage / Cloudflare R2).
3. **LLM / Embedding Inference (Cloud Mode):**
   - Grounded BM25/TF-IDF + deterministic entity-graph extraction = **$0.00 marginal token cost**!
   - Optional cloud LLM synthesis (e.g., Gemini Flash / OpenAI mini / Vultr Serverless Inference) must be metered per tenant with hard monthly token caps before offering unlimited Q&A.
4. **Support & Onboarding Margin:** Factor guided onboarding hours into **Cloud Professional** and **Enterprise Private** setup fees.

> **Policy:** Do NOT publish list prices on `brain.innerchispa.us` or sales sheets until Vultr live invoice + 30-day pilot telemetry confirm gross margin >= 70%.
