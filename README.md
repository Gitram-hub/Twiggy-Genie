# Twiggy Genie

Twiggy is a food ordering app for the India AI Open challenge. The React chat sends natural-language turns to Genie, which uses Groq and the official Python MCP client. External MCP clients and Genie share the FastMCP tools and FastAPI's MongoDB-backed commerce service.

## Run locally

Use Python 3.12, Node.js 20 or later, and a MongoDB replica set that supports transactions. Use a dedicated database for synthetic tests. Copy `.env.example` to `backend/.env` for a local Python run and configure the connection and Groq key. Keep both the JWT secret and Groq key private.

```powershell
cd backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe scripts/seed_database.py
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Run the simulator and frontend in separate terminals.

```powershell
cd backend
.\venv\Scripts\python.exe -m app.workers.order_simulator
```

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

The browser app is available at `http://localhost:5173`. Use Sign Up to create an account, then Sign In to restore it. The dashboard, orders and profile require authentication. The browser stores the JWT in local storage and discards cached chat messages on logout. A second local Vite port proxies /api to port 8000 unless VITE_API_URL is set. Use `POST /api/auth/signup` and `POST /api/auth/login` for regular user JWTs and `PATCH /api/profile` for profile edits, including latitude and longitude.

Alternatively, copy `.env.example` to the repository-root `.env`, set `JWT_SECRET`, `PRODUCTION`, and `CORS_ORIGINS`, then run `docker compose up --build`. Compose initializes the replica set, seeds the bundled dataset and starts the API, worker and an Nginx-served production frontend. The frontend proxies `/api` and `/mcp` to the backend and disables proxy buffering for streaming. The API port is bound to loopback; use the frontend/reverse proxy for external traffic. For deployment, set `PRODUCTION=true`, a generated JWT secret of at least 32 characters, and explicit HTTPS `CORS_ORIGINS`. `VITE_API_URL` is optional when using the same-origin proxy. Use HTTPS at the public reverse proxy. `/health` reports process liveness and `/ready` checks MongoDB.

When using a production reverse proxy, configure it to forward the original client address and bearer header. The Compose Nginx proxy forwards client-address headers to Uvicorn, which trusts only the configured frontend container IP and loopback. The MongoDB network is internal. If the default Docker subnet conflicts with a host network, change `APP_SUBNET`, `FRONTEND_PROXY_IP`, and `FORWARDED_ALLOW_IPS` together. Do not expose the backend port directly to the internet.

The Compose MongoDB replica set is a single-node development/evaluation service, not a managed production database. For production, use an authenticated, TLS-protected MongoDB deployment with backups and set `MONGODB_URI`/`MONGODB_DB` accordingly.

The synthetic `/api/eval/token` user-provisioning endpoint is disabled when `PRODUCTION=true`; run isolated evaluations only in a non-production environment.

| Setting | Purpose |
|---|---|
| `MONGODB_URI`, `MONGODB_DB` | MongoDB replica-set connection and database name. `MONGODB_DATABASE` is also accepted. |
| `JWT_SECRET`, `ACCESS_TOKEN_MINUTES` | JWT signer and token lifetime. |
| `PRODUCTION`, `CORS_ORIGINS` | Production validation and comma-separated browser origins; production requires a unique secret and HTTPS origins. |
| `APP_SUBNET`, `FRONTEND_PROXY_IP`, `FORWARDED_ALLOW_IPS` | Compose network and exact trusted Nginx proxy IPs; keep proxy trust limited to trusted containers. |
| `GROQ_API_KEY`, `GROQ_MODEL` | Groq credentials and model. The example uses `openai/gpt-oss-120b`. |
| `GROQ_FALLBACK_MODEL` | Optional second Groq model for HTTP 429 responses. The agent switches at the model call, keeping completed MCP operations intact. |
| `GROQ_TIMEOUT_SECONDS`, `GROQ_MAX_RETRIES`, `GROQ_MIN_REQUEST_INTERVAL_SECONDS` | Per-request timeout, bounded retry count, and process-wide minimum spacing between model requests. Retry-After/reset headers and exponential backoff are honored; provider quotas remain authoritative. |
| `MCP_SERVER_URL` | Official Streamable HTTP endpoint used by Genie, normally `http://127.0.0.1:8000/mcp`. |
| `MAX_AGENT_ITERATIONS`, `MAX_AGENT_TOOL_CALLS`, `AGENT_TIMEOUT_SECONDS`, `AGENT_TOKEN_BUDGET` | Limits for an agent turn. |
| `DELIVERY_SPEED_KMPH`, `FALLBACK_TRAVEL_MINUTES` | Haversine travel at 25 km/h by default, with a five-minute minimum. Missing coordinates use a 15-minute travel estimate by default. Dish preparation time is added to travel time. |
| `CONFIRMATION_MINUTES`, `ORDER_TRANSITION_SECONDS` | Checkout expiry and simulator step interval. |

## MCP and the evaluation token

`POST /api/eval/token` creates a fresh user and returns `{"token":"…"}`. It accepts diet, allergens, city and budget. Every issued token is scoped to a distinct user. The bucket allows 60 requests per source address per minute.

```bash
curl -sS -X POST http://localhost:8000/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Bangalore","budget":500}'
```

Run `npx @modelcontextprotocol/inspector`, select **Streamable HTTP** and connect to `http://localhost:8000/mcp` for a local API process or `http://localhost:5173/mcp` through Compose. Add an `Authorization` header with value `Bearer <token>`. In other MCP clients, configure the same URL, transport and header. Treat the bearer token as a credential.

| Tools | Purpose |
|---|---|
| `search_restaurants`, `get_menu` | Find restaurants, candidate dishes and restrictions. |
| `add_to_cart`, `view_cart`, `update_cart_item`, `remove_from_cart`, `clear_cart` | Manage the authenticated user's cart. |
| `preview_order`, `place_order` | Preview checkout and place an approved order. |
| `track_order`, `cancel_order`, `get_order_history` | Manage and inspect orders. |
| `get_user_preferences` | Read the authenticated profile. |

Call `preview_order` and show the exact cart total, fees and ETA. Collect explicit approval before calling `place_order` with that preview's `confirmation_id`. When the preview flags an order above ₹2,000, external clients must collect a second explicit approval and then supply `high_value_approved: true`. This flag records the client's attestation. Genie records both steps server-side and requires a separate **Confirm high-value order** turn. Any successful checkout consumes the confirmation. Changes to the cart or its quoted pricing require a fresh preview. Orders remain cancellable through `PREPARING`.

Stored restrictions always apply. Genie also extracts and persists explicit session constraints and applies tighter limits at the tool boundary. To raise a conversation budget, send a standalone message such as **increase budget to 500**. The saved profile ceiling still applies. Edit the profile to change it, or clear the field to remove that ceiling. Other session restrictions remain conservative until a fresh conversation. Searches default to open restaurants using Asia/Kolkata time. Allergen enforcement uses the supplied metadata and cannot assess shared equipment or cross-contamination.

## Explainable AI Recommendations

Genie provides personalized and explainable food recommendations
using verified catalogue data, MCP tool results, user preferences,
and active conversation constraints.

### Key Features

- Personalized dish recommendations based on user preferences.
- Budget-aware recommendations, including applicable taxes and delivery fees.
- Dietary and allergen compatibility checks.
- Spice-level and cuisine preference matching.
- Delivery ETA and restaurant availability validation.
- Interactive recommendation cards within the Genie chat.
- Expandable **"Why this recommendation?"** explanations.
- Alternative recommendations when suitable dishes are unavailable.

### Recommendation Workflow

1. Extract user preferences and active constraints.
2. Discover compatible dishes through existing MCP tools.
3. Validate recommendations against catalogue and commerce data.
4. Generate structured, evidence-based recommendation explanations.
5. Display recommendation cards within the existing chat interface.

### Example

**Recommended: Spicy Paneer Bowl — ₹249**

**Why this recommendation?**

- Within your ₹300 total budget.
- Matches your vegetarian diet.
- No peanuts listed in the catalogue allergen data.
- Matches your preferred spice level.
- Estimated delivery within 24 minutes.

### Safety and Reliability

Recommendations are grounded in verified MCP tool results
rather than fabricated LLM information. Missing allergen data
is never treated as proof of safety. Recommendations do not
bypass existing cart validation, profile restrictions or
explicit checkout confirmation requirements.

## Verification and evaluation

```powershell
cd backend
.\venv\Scripts\python.exe -m pytest -q -o asyncio_default_fixture_loop_scope=function
.\venv\Scripts\ruff.exe check app scripts tests
.\venv\Scripts\python.exe -m scripts.isolated_eval --smoke-only
.\venv\Scripts\python.exe -m scripts.isolated_eval --stream
.\venv\Scripts\python.exe -m scripts.isolated_eval --case 1 --case 2
cd ../frontend
npm.cmd run lint
npm.cmd test
npm.cmd run build
```

Each isolated command creates a random database on the configured MongoDB cluster, seeds the official files and starts its own loopback FastAPI/MCP server with a fresh JWT key. No running app server is required. The runner retains the database for inspection; remove it only after verifying its exact name and that it is an evaluation database. The smoke command uses no Groq calls. A full SSE evaluation spends Groq quota and writes a uniquely named `evaluation-isolated-<database>.json`; selected SSE cases write `evaluation-retest-<database>.json`, preserving earlier reports. The restaurant clock alone is fixed to 19:00 IST to exercise both opening schedules. The worker runs in explicit test steps. The ordinary `scripts/evaluate_intents.py` command instead targets an existing API and creates accounts and orders there. The evaluator creates a new user per case, goes through the actual Genie endpoint, records tool evidence, checks cart and order state, and sends explicit follow-up confirmations where applicable. Qualitative answers are marked for review. The cost estimate uses published non-cached input and output prices for supported model IDs. Provider rate limits cannot be bypassed by retries; a run may report errors if the provider quota is exhausted. [Groq model pricing](https://console.groq.com/docs/model/openai/gpt-oss-120b)

See [Architecture](ARCHITECTURE.md) and [Requirements matrix](REQUIREMENTS_MATRIX.md) for implementation boundaries, rubric coverage, and verification status.

## Isolated evaluation, 25 December 2026

[Full JSON run](evaluation-isolated.json) and [targeted SSE rechecks](evaluation-retest.json) are separate runs. The original benchmark below is historical. Neither its successes nor the targeted runs are substituted into the current results.

| Outcome | Cases | IDs |
|---|---:|---|
| Passed automated checks | 5 | 7, 8, 9, 13, 14 |
| Qualitative review | 7 | 3, 4, 10, 12, 17, 18, 19 |
| Failed checks | 5 | 2, 5, 6, 15, 16 |
| HTTP 502 | 2 | 1, 11 |
| HTTP 429 | 21 | 20 through 40 |

All 40 requests were attempted. Only 17 completed. Automated passes were 5/40 overall and 5/17 among completed cases. Completed cases averaged 21.74 seconds and two tool calls including profile reads. P95 was 70.23 seconds. Reported usage for completed cases was 151,132 input and 8,434 output tokens. The report omits cost because the model mix and incomplete requests do not support a reliable estimate. An HTTP error does not establish whether a mutation occurred. Check persisted state before retrying.

Case 8 confirmed an order for two biryanis and verified one persisted order. Case 2 stopped at suggestions. Case 5 asks for an order above 2,000 rupees despite a 400 rupee profile cap and no open Pune paneer biryani listing. Case 6 names a restaurant absent from the catalogue. Case 15 has no open Delhi chicken biryani listing. Case 16 returned no candidates despite compatible Hyderabad menu entries. No fixture or expected outcome was changed. Qualitative cases include refusal, alternative and clarification requests. Case 10 in particular needs review because the assistant suggested relaxing a restriction.

The full run started before the final provider cooldown, search normalization and preview refinements. Targeted attempts on cases 1 and 2 received a rate limit and a subsequent cooldown respectively. They did not verify successful live chat streaming. The final fallback preview response is covered locally. A full rerun with available Groq quota is still required to assess the final code. The evaluator checks candidate IDs and persisted state, not every claim in the generated prose.

## Verification boundaries

- 22 backend tests and nine frontend tests passed. Ruff, ESLint and the Vite production build passed. A browser screenshot check was unavailable.
- Isolated REST and official HTTP MCP checks verified authentication, duplicate signup, account separation, 13-tool discovery, single-use checkout, concurrent placement, high-value approval, cancellation and authenticated order tracking through delivery.
- The session extractor can miss unusual language. Catalogue allergen fields cannot certify safety. Closed restaurants remain unavailable. Browser JWT storage requires careful XSS prevention. Login and signup use IP-based minute buckets, so configure proxy forwarding correctly. Provider cooldowns are local to each API process.
- No Docker deployment or production migration was performed. Restart the local API and worker after code changes. Existing MongoDB test databases are retained separately from the application database.

## Historical evaluation results

On December 25, 2026 the live evaluation used `openai/gpt-oss-120b`, the official MCP SDK, and a dedicated MongoDB database seeded with 120 restaurants and 3,000 dishes. All 40 official intents were attempted. The reported automated score uses the 25 completed cases as its denominator.

| Measure | Result |
|---|---:|
| Attempts / completed | 40 / 25 |
| Automated pass / manual review / task failure | 7 / 8 / 10 |
| Automated pass rate among completed cases | 28% |
| Execution errors | 15 of 40 (37.5%) |
| Average tool calls per completed case | 1.64 |
| Average / P50 / P95 latency | 24.38 s / 21.33 s / 75.19 s |
| Input / output tokens for completed cases | 257,264 / 23,781 |
| Estimated model cost for completed cases | US$0.101782 |

The run recorded five missing previews and eight cases without a supported outcome. No completed Genie case placed an order, so this evaluation provides no evidence of successful Genie checkout. The separate live MCP smoke test placed and cancelled orders, rejected replay and cross-user access, and exercised high-value approval and competing placements. The simulator verification carried a real order from placement through delivery and checked the authenticated SSE stream.

Several original model replies requested the city already present in the authenticated profile. Genie now fetches that profile through MCP before tool selection. It also prepares a real preview when a checkout request successfully adds an item and the model ends with a cart summary. Order placement still requires a separate explicit confirmation.

Two targeted live rechecks passed end to end through Groq, MCP and MongoDB. Intent 1 placed one spicy vegetarian meal for ?228. Intent 8 placed one order containing two chicken biryanis. The rechecks used the configured GPT-OSS 20B fallback when GPT-OSS 120B returned HTTP 429. They are recorded in `evaluation-recheck.json` (intent 1 passed and intent 8 initially failed) and `evaluation-checkout-recheck.json` (intent 8 passed after the preview fix). The full 40-intent table above predates those changes, and its raw results remain in `evaluation-results.json`.
