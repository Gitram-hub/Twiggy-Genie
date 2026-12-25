# Chatbot

Twiggy is a food ordering app for the India AI Open challenge. The React chat sends natural-language turns to Chatbot, which uses Groq and the official Python MCP client. External MCP clients and Chatbot share the FastMCP tools and FastAPI's MongoDB-backed commerce service.

## Run locally

Use Python 3.12, Node.js 20 or later, and a MongoDB replica set that supports transactions. Use a dedicated database for synthetic tests. Copy `.env.example` to `backend/.env` and configure the connection and Groq key. Keep both the JWT secret and Groq key private.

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

The browser app is available at `http://localhost:5173`. The browser creates a demo user with fixed sample preferences. Use `POST /api/auth/signup` and `POST /api/auth/login` for regular user JWTs and `PATCH /api/profile` for profile edits, including latitude and longitude.

Alternatively, set the Groq key and JWT secret in the repository-root `.env` and run `docker compose up --build`. Compose initializes the replica set, seeds the bundled dataset and starts the API, worker and frontend. For deployment, set `PRODUCTION=true`, a generated JWT secret of at least 32 characters, explicit `CORS_ORIGINS`, and `VITE_API_URL` at frontend build time. Use HTTPS and a reverse proxy configured to forward bearer headers and disable buffering for SSE. `/health` reports process liveness and `/ready` checks MongoDB.

| Setting | Purpose |
|---|---|
| `MONGODB_URI`, `MONGODB_DB` | MongoDB replica-set connection and database name. `MONGODB_DATABASE` is also accepted. |
| `JWT_SECRET`, `ACCESS_TOKEN_MINUTES` | JWT signer and token lifetime. |
| `GROQ_API_KEY`, `GROQ_MODEL` | Groq credentials and model. The example uses `openai/gpt-oss-120b`. |
| `GROQ_FALLBACK_MODEL` | Optional second Groq model for HTTP 429 responses. The agent switches at the model call, keeping completed MCP operations intact. |
| `MCP_SERVER_URL` | Official Streamable HTTP endpoint used by Chatbot, normally `http://127.0.0.1:8000/mcp`. |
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

Run `npx @modelcontextprotocol/inspector`, select **Streamable HTTP** and connect to `http://localhost:8000/mcp`. Add an `Authorization` header with value `Bearer <token>`. In other MCP clients, configure the same URL, transport and header. Treat the bearer token as a credential.

| Tools | Purpose |
|---|---|
| `search_restaurants`, `get_menu` | Find restaurants, candidate dishes and restrictions. |
| `add_to_cart`, `view_cart`, `update_cart_item`, `remove_from_cart`, `clear_cart` | Manage the authenticated user's cart. |
| `preview_order`, `place_order` | Preview checkout and place an approved order. |
| `track_order`, `cancel_order`, `get_order_history` | Manage and inspect orders. |
| `get_user_preferences` | Read the authenticated profile. |

Call `preview_order` and show the exact cart total, fees and ETA. Collect explicit approval before calling `place_order` with that preview's `confirmation_id`. When the preview flags an order above ₹2,000, external clients must collect a second explicit approval and then supply `high_value_approved: true`. This flag records the client's attestation. Chatbot records both steps server-side and requires a separate **Confirm high-value order** turn. Any successful checkout consumes the confirmation. Changes to the cart or its quoted pricing require a fresh preview. Orders remain cancellable through `PREPARING`.

Stored restrictions always apply. Chatbot also extracts and persists explicit session constraints and applies tighter limits at the tool boundary. Start a fresh conversation to relax a previous session-only limit. Allergen enforcement uses the supplied metadata and cannot assess shared equipment or cross-contamination.

## Verification and evaluation

```powershell
cd backend
.\venv\Scripts\python.exe -m pytest -q -o asyncio_default_fixture_loop_scope=function
.\venv\Scripts\ruff.exe check app scripts tests
.\venv\Scripts\python.exe tests/mcp_smoke.py
.\venv\Scripts\python.exe scripts/evaluate_intents.py --limit 40 --output evaluation-results.json
```

The smoke test requires a seeded backend and an open Bengaluru restaurant. The evaluator creates a new user per case, goes through the actual Chatbot endpoint, records tool evidence, checks cart and order state, and sends explicit follow-up confirmations where applicable. Qualitative answers are marked for review. The cost estimate uses published non-cached input and output prices for supported model IDs. [Groq model pricing](https://console.groq.com/docs/model/openai/gpt-oss-120b)

See [Architecture](ARCHITECTURE.md) and [Requirements matrix](REQUIREMENTS_MATRIX.md) for implementation boundaries and verification status.

## Live evaluation results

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

The run recorded five missing previews and eight cases without a supported outcome. No completed Chatbot case placed an order, so this evaluation provides no evidence of successful Chatbot checkout. The separate live MCP smoke test placed and cancelled orders, rejected replay and cross-user access, and exercised high-value approval and competing placements. The simulator verification carried a real order from placement through delivery and checked the authenticated SSE stream.

Several original model replies requested the city already present in the authenticated profile. Chatbot now fetches that profile through MCP before tool selection. It also prepares a real preview when a checkout request successfully adds an item and the model ends with a cart summary. Order placement still requires a separate explicit confirmation.

Two targeted live rechecks passed end to end through Groq, MCP and MongoDB. Intent 1 placed one spicy vegetarian meal for ?228. Intent 8 placed one order containing two chicken biryanis. The rechecks used the configured GPT-OSS 20B fallback when GPT-OSS 120B returned HTTP 429. They are recorded in `evaluation-recheck.json` (intent 1 passed and intent 8 initially failed) and `evaluation-checkout-recheck.json` (intent 8 passed after the preview fix). The full 40-intent table above predates those changes, and its raw results remain in `evaluation-results.json`.
