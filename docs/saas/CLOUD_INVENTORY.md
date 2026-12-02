# CLOUD_INVENTORY.md — Real Vultr & Cloudflare Inventory

**Correlation ID:** `INNEROS-BRAIN-CLOUD-20261201`
**Audit Date (UTC):** `2026-12-02`
**Policy:** Zero paid provisioning, zero plan upgrades, zero modifications to existing live workloads.

---

## 1. Verified Live Findings

| Asset | Verified Value / State | Source & Evidence |
| :--- | :--- | :--- |
| **Public Endpoint (`vultr.innerchispa.us`)** | **LIVE** — resolves to **`45.77.164.161`** | `dig +short vultr.innerchispa.us` → `45.77.164.161` |
| **HTTP Stack on `45.77.164.161`** | **Caddy** (HTTP/2 + HTTP/3 `alt-svc: h3=":443"`, auto-TLS) fronting **Uvicorn** (`InnerOS \| Verified Operations`, strict CSP, `X-Frame-Options: DENY`) | `curl -sI https://vultr.innerchispa.us/` + `GET /` |
| **Cloudflare Zone (`innerchispa.us`)** | **ACTIVE & AUTHORIZED** — Zone ID `27b715347f77b17a2a5edd44db4a9477`, `permissions_ok: true`, `records_count: 26` | MCP `cloudflare_status(zone_name="innerchispa.us")` |
| **Proposed SaaS Hostname (`brain.innerchispa.us`)** | **AVAILABLE (Not Yet Created)** — `dig` returns empty; zero DNS conflict | `dig +short brain.innerchispa.us` |
| **Vultr Credits (Cached Fabric Report)** | `credit_available_usd: 250.0`, `pending_charges_usd: 0.0` (must be re-verified directly against live Vultr billing once IP allowlist is updated) | MCP `cloud_credits_status` |

---

## 2. Exact Verified Blockers (Escalated Honestly — Zero Assumptions)

1. **Vultr API IP Allowlist Blocker (`401 Unauthorized`):**
   - Calling `vultr_status` and `vultr_list_instances` returned:
     `Vultr API 401 on GET /account: Unauthorized IP address: 191.99.23.143`
   - **Impact:** Cannot verify live instance plan, exact monthly USD cost (~USD 6 reported by owner), credit expiration date, or snapshot list via Vultr API until `191.99.23.143` (or the current ISP range) is added in Vultr Portal → *Account → API → Access Control*.
   - **Action NOT taken:** Did not guess plan specs or confirm the USD 6 figure without live API proof.
2. **Direct SSH Access to `45.77.164.161`:**
   - Standard Intel SSH key (`~/.ssh/id_rsa`) is not authorized on `45.77.164.161` for `root/rlopez/ubuntu/admin` (`BatchMode=yes`).
   - **Impact:** Live `nproc`, `free -h`, `df -h`, `Caddyfile`, and container resource headroom on `45.77.164.161` require the Vultr SSH key or owner console inspection before any co-location decision.

---

## 3. Preliminary Capacity Evaluation (Conservative Engineering Assessment)

Assuming the existing `45.77.164.161` instance is a ~USD 6/mo Vultr Cloud Compute VPS (typically 1 vCPU / 1 GiB RAM / 25–32 GB SSD — **unverified pending API/SSH access**):

| Workload | Co-locate on ~USD 6 VPS? | Rationale |
| :--- | :---: | :--- |
| **Caddy Reverse Proxy + TLS (`brain.innerchispa.us`)** | **YES** | Negligible RAM (~30 MB), already running Caddy |
| **SaaS Portal + Lightweight FastAPI + Auth + Read-Only Commercial MCP** | **YES (MVP / Early Pilot)** | Python FastAPI + SQLite/WAL or remote MongoDB uses ~80–140 MB RAM |
| **Heavy Local LLM / Cognee Full Graph + Qdrant + Local MongoDB** | **NO** | Exceeds 1 GiB RAM and risks OOM-killing `vultr.innerchispa.us` |

**Recommendation:** Keep the commercial SaaS MVP lightweight (FastAPI + SQLite WAL / managed MongoDB Atlas or isolated cloud DB + durable object storage for raw documents) so it can run 100% independently of Intel 1.4 and AMD 1.5 even on a minimal cloud node without risking `vultr.innerchispa.us`.
