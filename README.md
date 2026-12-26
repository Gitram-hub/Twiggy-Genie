# Twiggy Genie

**India AI Open · Round 2 · AI Engineer (Build)**

Twiggy Genie is a simulated food-ordering app. Users describe a meal in chat, see catalogue-backed recommendations, approve an order preview and track delivery. Genie and external MCP clients share the same commerce tools and service rules. The app simulates fulfilment and does not collect payment or dispatch food.

The project turns natural-language requests into verifiable commerce actions, enforces diet and checkout rules in code, and surfaces the evidence behind dish selections and order states.

| Layer | Technology |
| --- | --- |
| Web | React 19, Vite 6, React Router, TanStack Query, Inter and CSS |
| API and tools | Python 3.12, FastAPI, Uvicorn, Pydantic, official Python MCP SDK and FastMCP Streamable HTTP |
| Genie | Groq Chat Completions through the OpenAI-compatible client, tool calling, JSON and server-sent events (SSE) |
| Persistence and identity | MongoDB replica set, Motor/PyMongo, Argon2 and signed bearer JWTs |
| Packaging and checks | Docker Compose, Nginx, pytest, Ruff, Vitest, Testing Library and ESLint |

The [Twiggy Genie v1 dataset](twiggy_genie_v1/README.md) contains 120 restaurants, 3,000 dishes across six Indian cities and 40 evaluation intents. Seeding preserves the original identifiers. See [Architecture](ARCHITECTURE.md) for the REST inventory, data models and transaction boundaries.

## Feature status

The requirement labels describe the implementation. The bundled dataset notes establish the M6 minimum and reference `get_menu` and `add_to_cart`. The full organizer brief was unavailable, so exact rubric and contract parity remain open.

| Scope | Status | Evidence and scope |
| --- | --- | --- |
| M1 · Auth and profile | Implemented | Sign-up, sign-in, profile edits and owner-scoped carts, orders and conversations. |
| M2 · Commerce and lifecycle | Implemented | Filtered restaurant and menu lookup, one-restaurant cart, expiring preview, order placement, cancellation and delivery simulation. |
| M3 · External MCP | Implemented | 13 registered tools. Real loopback SDK discovery and bearer isolation tested. |
| M4 · Genie web agent | Implemented | Tool calling, multi-turn context, streamed chat, explicit approval and commerce panels. Live outcomes vary. |
| M5 · Service guardrails | Implemented | Checks diet, catalogue allergens, availability, budget, applicable ETA and checkout. See security limitations. |
| M6 · Evaluation | Implemented | Best retained full run completed 33 of 40 official intents, exceeding the dataset's 25-case minimum. Final-revision live evaluation is pending. |
| G1 · Streaming and activity | Implemented | Text and tool activity, with tool names, statuses, durations and available error codes. |
| G2 · Preference memory | Implemented | Profile and up to three repeated dishes from the last 20 delivered orders. Live reordering quality varies. |
| G3 · Live tracking | Implemented | Authenticated polling-backed SSE in Genie and My Orders. |
| Additional · Explainable recommendations | Implemented | Expandable catalogue-backed cards saved with conversation history. |
| Additional · Dedicated catalogue UI, voice and group ordering | Missing | Catalogue search is available through Genie, REST and MCP. These separate browser workflows are absent. |
| Submission · Hosted demo | Partially implemented | Compose and proxy configuration exist. A live HTTPS demo and reviewer smoke test were unavailable. |

Genie selects dish IDs from current-turn `search_restaurants` or `get_menu` results. The backend builds a card from the verified result. Each card includes the dish, restaurant, menu price, dish rating and estimated delivery time. **Why this recommendation?** expands the evidence for budget, diet, allergens, spice and ETA. Unknown IDs cannot create cards. The feature shares the existing Groq–MCP workflow and adds no endpoint or model call.

Budget fit refers to **one dish including tax and delivery**. Checkout separately validates the whole cart. Missing allergen information is shown as unknown. Catalogue data cannot establish cross-contact safety. ETA may use a default travel time, and structured cards depend on valid model selection markers. Surrounding prose remains model-generated.

## Windows setup

Use PowerShell, Git, Python 3.12, Node.js 22 or 24, and a transaction-capable MongoDB replica set. A standalone server cannot support transactional signup or checkout. Use an existing development replica set, or install MongoDB Server and `mongosh` and run a local single node in its own terminal.

```powershell
New-Item -ItemType Directory -Force "$env:LOCALAPPDATA\Twiggy\mongo" | Out-Null
mongod --dbpath "$env:LOCALAPPDATA\Twiggy\mongo" --bind_ip 127.0.0.1 --port 27017 --replSet rs0
```

From a second terminal, initialize the replica set once. Wait for the readiness command to return `true` before seeding.

```powershell
mongosh --host 127.0.0.1 --port 27017 --eval 'rs.initiate({_id: ''rs0'', members: [{_id: 0, host: ''localhost:27017''}]})'
mongosh --host 127.0.0.1 --port 27017 --eval 'db.hello().isWritablePrimary'
```

```powershell
git clone https://github.com/Gitram-hub/Twiggy-Genie.git
Set-Location Twiggy-Genie
Copy-Item .env.example backend/.env
Set-Location backend
py -3.12 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

Edit `backend/.env`. Set the database connection and enter a unique generated `JWT_SECRET`. Set `GROQ_API_KEY` for Genie and live intent evaluation. REST and external MCP can run without a provider key. On a fresh copy, this command fills the empty signing-secret field without displaying the value.

```powershell
.\venv\Scripts\python.exe -c "from pathlib import Path; from secrets import token_urlsafe; p=Path('.env'); s=p.read_text(encoding='utf-8'); p.write_text(s.replace('JWT_SECRET=\n', 'JWT_SECRET='+token_urlsafe(48)+'\n', 1), encoding='utf-8')"
.\venv\Scripts\python.exe scripts/seed_database.py
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Start the worker and frontend in separate terminals at the repository root.

```powershell
Set-Location backend
.\venv\Scripts\python.exe -m app.workers.order_simulator
```

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Open `http://localhost:5173`. OpenAPI is at `http://localhost:8000/docs`. `/health` reports process liveness and `/ready` checks MongoDB. Vite's default port calls `http://localhost:8000` directly. On an alternate port it uses the dev `/api` proxy unless `VITE_API_URL` overrides it.

### Test Login Credentials

Evaluators can use the following demo account to access Twiggy Genie without creating a new account.

| Field | Credentials |
|---|---|
| Email | `testuser@example.com` |
| Password | `Twiggy@123` |
| Role | Customer |

Use these credentials on the **Sign In** page to explore Genie, food recommendations, cart management, order placement and live order tracking.

### Reviewer login and walkthrough

1. Choose **Sign Up**, enter a unique synthetic email such as `reviewer-twiggy@example.com`, and choose a password of at least eight characters. Return with **Sign In**. The seeder does not create a shared account.
2. Set diet, exclusions, budget and delivery location in **Profile**. Supported cities are Bengaluru, Mumbai, Delhi, Hyderabad, Chennai and Pune. Coordinates are optional and enable distance-based ETA.
3. Try **Find spicy vegetarian food under ₹300** in Genie. Expand a recommendation if one is returned. Availability depends on the catalogue and current opening hours.
4. Add a dish, review the cart and request a preview. Check total and ETA, then send **Confirm the order**. Above ₹2,000 send **Confirm high-value order** in a separate turn after Genie requests it. Use **Tracking** or **My orders** to follow delivery.

## Docker Compose and deployment

Use Docker Desktop in Linux-container mode. On a fresh checkout copy the template to the repository-root `.env`. Set a random `JWT_SECRET`, `PRODUCTION=false`, `CORS_ORIGINS=http://localhost:5173` and **`VITE_API_URL=http://localhost:5173`**. Add the Groq key if using chat.

```powershell
Copy-Item .env.example .env
# Edit .env before continuing.
docker compose config --quiet
docker compose up --build -d
docker compose ps -a
Invoke-RestMethod http://localhost:8000/ready
```

Compose initializes MongoDB, runs a one-shot catalogue seed and starts the API, simulator and Nginx-served frontend. Open `http://localhost:5173`. Nginx proxies `/api/` and `/mcp` with buffering disabled. **An empty `VITE_API_URL` in the built image falls back to `http://localhost:8000`.** Set the intended frontend origin at build time to use Nginx, and rebuild after changing it. `docker compose down` stops the services and retains the named data volume.

For deployment, terminate TLS at a trusted public proxy in front of the loopback frontend port. Use `PRODUCTION=true`, a unique random signing secret of at least 32 characters and the actual HTTPS browser origin for both `CORS_ORIGINS` and `VITE_API_URL`. Forward the bearer and original client/protocol headers using trusted proxy hops. Use an authenticated, TLS-protected MongoDB replica set with backups. Base Compose hardcodes its internal development MongoDB URI for **backend, seed and worker**. Override connection settings for all three services and provide network reachability to an external database. The root `.env` alone does not replace these values. Keep `APP_SUBNET`, `FRONTEND_PROXY_IP` and `FORWARDED_ALLOW_IPS` aligned. Docker startup and hosted HTTPS were not tested during this audit.

### Environment reference

Use the [environment template](.env.example). Native backend settings read `backend/.env`. Compose interpolates repository-root `.env`. Native Vite can read `frontend/.env.local`. Keep real credentials out of Git.

| Settings | Purpose |
| --- | --- |
| `MONGODB_URI`, `MONGODB_DB` | Replica-set connection and database. `MONGODB_DATABASE` is a backend alias. |
| `PRODUCTION`, `CORS_ORIGINS` | Production validation and evaluator-token gate. Use comma-separated explicit HTTPS origins in production. |
| `JWT_SECRET`, `JWT_ALGORITHM`, `ACCESS_TOKEN_MINUTES` | Generated signer, HMAC algorithm (HS256 default) and token lifetime (30 minutes by default). |
| `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_FALLBACK_MODEL` | Genie key, primary model and optional fallback. The example uses `openai/gpt-oss-120b` and `openai/gpt-oss-20b`. |
| `GROQ_TIMEOUT_SECONDS`, `GROQ_MAX_RETRIES`, `GROQ_MIN_REQUEST_INTERVAL_SECONDS` | Individual request timeout, bounded retries and provider-request spacing. |
| `MCP_SERVER_URL` | Genie's MCP endpoint. HTTPS or loopback HTTP. Base Compose sets its local endpoint. |
| `MAX_AGENT_ITERATIONS`, `MAX_AGENT_TOOL_CALLS`, `AGENT_TIMEOUT_SECONDS`, `AGENT_TOKEN_BUDGET` | Limits for iterations, tool calls, elapsed time and model tokens. |
| `DELIVERY_SPEED_KMPH`, `FALLBACK_TRAVEL_MINUTES` | Travel estimate. Defaults are 25 km/h and 15 minutes without coordinates. |
| `CONFIRMATION_MINUTES`, `ORDER_TRANSITION_SECONDS` | Preview expiry and simulator step interval. Defaults are 10 minutes and 60 seconds. Override the Compose worker service to change its interval. |
| `APP_SUBNET`, `FRONTEND_PROXY_IP`, `FORWARDED_ALLOW_IPS` | Compose subnet, pinned proxy address and Uvicorn trusted proxy list. |
| `VITE_API_URL` | Public browser API base origin, without `/api` or a trailing slash. Set explicitly when building the Compose frontend. |

## Evaluation token and external MCP

On a **non-production** instance, each request creates an evaluation user and cart. The endpoint accepts diet, allergens, city and budget, and allows 60 requests per source address per minute.

```powershell
$api = 'http://localhost:8000' # Or http://localhost:5173 through Compose
$body = @{ diet = 'veg'; allergens = @('peanut'); city = 'Bengaluru'; budget = 500 } | ConvertTo-Json
$evalToken = (Invoke-RestMethod -Method Post -Uri "$api/api/eval/token" -ContentType 'application/json' -Body $body).token
Invoke-RestMethod -Uri "$api/api/profile" -Headers @{ Authorization = "Bearer $evalToken" }
```

Production disables evaluation signup. Use a synthetic normal account and the `access_token` returned by `POST /api/auth/login`.

Launch [MCP Inspector](https://github.com/modelcontextprotocol/inspector) with `npx.cmd @modelcontextprotocol/inspector` and a Node version supported by the Inspector release. Select **Streamable HTTP** and enter `http://localhost:8000/mcp`, `http://localhost:5173/mcp` through Compose, or the deployed HTTPS endpoint. Set `Authorization` to `Bearer <token>` in authentication or custom headers. List tools and start with `view_cart` or `get_user_preferences`. Use the same transport, URL and header in an external client that supports caller-supplied headers. The SDK transport was tested. Inspector and third-party client UIs were not run during this audit.

| Group | Exact registered tools |
| --- | --- |
| Catalogue | `search_restaurants`, `get_menu` |
| Cart | `add_to_cart`, `view_cart`, `update_cart_item`, `remove_from_cart`, `clear_cart` |
| Checkout and orders | `preview_order`, `place_order`, `track_order`, `cancel_order` |
| History and preferences | `get_order_history`, `get_user_preferences` |

The eight core names are `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order` and `cancel_order`. All are registered exactly as listed. Full brief parity, including payloads and the high-value protocol, remains unverified. The [REST inventory](ARCHITECTURE.md#rest-and-streaming-contract) lists the implemented paths.

External clients must show the preview and collect explicit approval before using its `confirmation_id` with `place_order`. When the preview requests additional confirmation, obtain a second explicit approval and supply `high_value_approved: true`. The flag attests to the client's approval flow. Cart or quote changes require a fresh preview. Keep tokens and confirmation values out of shared logs and recordings.

## Tests and evaluation

Run these commands from the repository root.

```powershell
Set-Location backend
.\venv\Scripts\python.exe -m pytest -q -o asyncio_default_fixture_loop_scope=function
.\venv\Scripts\ruff.exe check app scripts tests
Set-Location ../frontend
npm.cmd run lint
npm.cmd test -- --configLoader runner
npm.cmd run build -- --configLoader runner
```

**26 December 2026 audit on `d621487`:** 56 backend tests, 12 frontend tests, Ruff, ESLint and the frontend production build passed. Vite's runner loader was used in the Windows sandbox. Backend tests include real loopback MCP with substituted persistence. Recommendation tests mock Groq, and frontend tests simulate API responses.

From `backend`, run the integration commands with a dedicated MongoDB cluster or account and `PRODUCTION=false`.

```powershell
.\venv\Scripts\python.exe -m scripts.isolated_eval --smoke-only
.\venv\Scripts\python.exe -m scripts.isolated_eval --stream
.\venv\Scripts\python.exe -m scripts.isolated_eval --case 1 --case 2
```

The runner creates and retains a fresh database, seeds the fixtures and starts a loopback API/MCP server with a generated signing secret. It fixes restaurant time at 19:00 IST while security clocks remain real. Smoke checks cover account isolation, tool discovery, checkout, replay, competing placements, high-value approval, cancellation and tracking through delivery without Groq calls. Live runs consume Groq quota and write uniquely named reports. `scripts.evaluate_intents` targets an existing API and can create accounts, carts and orders there.

### Recorded live results

Each row describes a separate run. Completed cases include passes, qualitative reviews and failures. The scorer uses tool evidence and persisted state. It does not comprehensively score prose.

| Run | Attempted / completed | Pass / review / fail / error | Automated pass rate |
| --- | ---: | ---: | --- |
| [Full isolated SSE](evaluation-isolated-twiggy_eval_e7f281c67af2561a.json) | 40 / 33 | 11 / 13 / 9 / 7 | 11/40 overall, 11/33 completed |
| [Earlier isolated full run](evaluation-isolated.json) | 40 / 17 | 5 / 7 / 5 / 23 | 5/40 overall, 5/17 completed |
| [Targeted SSE retest](evaluation-retest.json) | 2 / 0 | 0 / 0 / 0 / 2 | Both HTTP 429, including cooldown |
| Historical full run, local `evaluation-results.json` | 40 / 25 | 7 / 8 / 10 / 15 | 7/40 overall, 7/25 completed |

| Completed-case metrics | Full isolated SSE | Earlier isolated | Historical |
| --- | ---: | ---: | ---: |
| Mean tool calls | 2.27 | 2.00 | 1.64 |
| Mean / P50 / P95 elapsed | 13.89 / 8.62 / 54.42 s | 21.74 / 21.74 / 70.23 s | 24.38 / 21.33 / 75.19 s |
| Input / output tokens | 287,115 / 18,003 | 151,132 / 8,434 | 257,264 / 23,781 |
| Estimated cost | Unreported | Unreported | US$0.101782 |

- The full SSE run persisted one order each for cases 1, 8 and 22. It recorded six HTTP 429s, one 502, four missing previews and eight cases without a supported outcome. The report has no tested Git SHA.
- The earlier isolated run persisted one order for case 8 and had 21 HTTP 429s and two 502s. Case 2 stopped at suggestions, case 5 conflicted with the ₹400 profile cap and available Pune listings, case 6 named an absent restaurant, case 15 lacked an open Delhi match and case 16 unexpectedly returned no candidates. Case 10 warrants review because the assistant suggested relaxing a restriction.
- The historical 25 December GPT-OSS 120B run recorded five missing previews and eight unsupported outcomes, with no successful Genie order. Separate live MCP and REST smoke checks exercised checkout and tracking through delivery.
- Local `evaluation-recheck.json` records case 1 passing with a ₹228 order and case 8 initially failing. Local `evaluation-checkout-recheck.json` records case 8 passing with two chicken biryanis in one order. These rechecks used GPT-OSS 20B fallback after a primary quota error. Both files and the historical full report are gitignored and unavailable in a fresh clone.

No new live Groq evaluation ran during this audit. After an HTTP or provider error, check persisted cart and order state before repeating a request.

## AI usage log

| Date and tool | Verified activity | Evidence |
| --- | --- | --- |
| 26 Dec 2026 · OpenAI Codex | Implemented recommendation payloads and cards, history persistence and tests at the author's request. | Conversation record, [feature commit](https://github.com/Gitram-hub/Twiggy-Genie/commit/d621487), recommendation tests. |
| 26 Dec 2026 · OpenAI Codex | Inspected code and history, verified GitHub metadata, screened tracked content, ran regression checks and rewrote submission documentation and env guidance. | This audit, its test results and the documentation diff. |
| App runtime · Groq | Extracts ordering restrictions, selects tools and recommends dishes in Genie. | [Agent implementation](backend/app/agent/loop.py) and retained reports. |

Earlier commit messages establish milestones. They do not identify which AI tools contributed.

## Submission readiness

- [x] Public repository verified. GitHub records creation on **23 December 2026 at 22:05:42 IST**. The earliest reachable local commit, `91bbeea`, is from **23 December at 22:08:09 IST**. Both follow the published **21 December** brief unlock. The participant-specific unlock timestamp was unavailable. [GitHub metadata](https://api.github.com/repos/Gitram-hub/Twiggy-Genie) · [Organizer rules](https://acciojob.com/aiopen/rules)
- [x] Reviewer access, setup, architecture, evaluation evidence and AI usage documented. Local regression suite, lint and build passed.
- [x] Tracked files and reachable Git history screened for credentials. See [security findings](ARCHITECTURE.md#security-audit-findings).
- [ ] Verify exact routes, MCP schemas, second-confirmation protocol and feature requirements against the authoritative participant brief.
- [ ] Verify a hosted HTTPS link, Docker startup, external MCP and reviewer access. Prepare the three-line portal summary and walkthrough. [Organizer rules](https://acciojob.com/aiopen/rules)
- [ ] Repeat live evaluation on the submitted revision and adjudicate qualitative cases separately.
