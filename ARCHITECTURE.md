# Twiggy Genie architecture

[Setup and reviewer guide](README.md) · [Fixture contract](twiggy_genie_v1/README.md)

Twiggy places the trust boundary at the commerce service. Genie plans through Groq and calls the same authenticated MCP tools exposed to external clients. REST routes share the commerce implementation. MongoDB records the actual cart, approval and order state.

## System architecture

```mermaid
flowchart LR
    UI["React web app"]
    External["External MCP client"]
    Groq["Groq Chat Completions"]
    subgraph API["FastAPI process"]
        REST["REST routes"]
        Agent["Genie orchestrator"]
        MCPClient["Official MCP client"]
        MCP["FastMCP /mcp"]
        Commerce["CommerceService and guardrails"]
    end
    Mongo[("MongoDB replica set")]
    Worker["Order simulator process"]
    UI -->|"JSON and authenticated SSE"| REST
    REST --> Agent
    REST --> Commerce
    Agent <-->|"Tool schemas, observations and model output"| Groq
    Agent --> MCPClient
    MCPClient -->|"Streamable HTTP with caller JWT"| MCP
    External -->|"Streamable HTTP with caller JWT"| MCP
    MCP --> Commerce
    Agent -->|"Conversation and pending approval"| Mongo
    Commerce --> Mongo
    Worker -->|"Status and event transactions"| Mongo
```

| Location | Responsibility |
| --- | --- |
| [frontend/src](frontend/src) | Landing, sign-up, sign-in, protected profile, chat and orders. Responsive chat includes tool activity, search matches, cards, checkout and tracking panels. |
| [backend/app/api/routes](backend/app/api/routes) | REST, HTTP error mapping, authenticated chat and order streams. |
| [backend/app/agent](backend/app/agent) | Restriction extraction, model calls, MCP discovery and execution, history, approval gating and recommendation payloads. |
| [backend/app/mcp/server.py](backend/app/mcp/server.py) | Stateless FastMCP tools, typed request arguments and structured success/error results. |
| [backend/app/services](backend/app/services) | Catalogue and commerce rules, cart snapshots, checkout transactions and ownership filters. |
| [backend/app/db](backend/app/db) and [backend/app/workers](backend/app/workers) | Driver, indexes and order simulator. |
| [backend/scripts](backend/scripts) and [backend/tests](backend/tests) | Repeatable seed, live evaluator, integration smoke and regression checks. |

## Agent execution

```mermaid
sequenceDiagram
    actor User
    participant API as Genie REST and SSE
    participant DB as Conversation store
    participant LLM as Groq
    participant MCP as FastMCP through SDK
    participant Shop as CommerceService

    User->>API: Message, optional session ID, bearer JWT
    API->>DB: Load owner-scoped session and claim timed lease
    API->>MCP: Initialize, discover schema, read preferences
    API->>LLM: Extract explicit current-message restrictions
    loop Bounded model and tool loop
        API->>LLM: Recent history, active limits and discovered tools
        LLM-->>API: Stream content or propose tool calls
        alt Tool call
            API->>API: Validate schema, scope, limits and approval
            API->>MCP: Call only accepted tool with caller token
            MCP->>Shop: Verify identity and run commerce checks
            Shop-->>API: Structured result through MCP
            API->>DB: Checkpoint tool batch and restrictions
            API-->>User: Activity, cart, preview or order events
        else Final reply
            API->>API: Resolve selected IDs against current-turn MCP results
            API->>DB: Persist final text, cards and pending state
            API-->>User: Final result
        end
    end
    API->>DB: Release lease
```

A standalone explicit budget change can replace the conversation limit. The saved profile cap still applies. The agent supplements extraction with deterministic parsing for common exclusions, diet, ordering language and quantities. Resolved restrictions are applied at tool invocation. A fresh chat starts fresh session constraints with the same profile and cart. The model receives up to three repeated dishes from the last 20 delivered orders as preference hints.

Tool calls are associated with their actual call IDs. The orchestrator validates schemas, rejects duplicate operations within a turn and checkpoints completed tool batches. A timed owner-scoped lease prevents overlapping turns in the same session. It clears the outstanding approval while processing and persists a replacement only when appropriate. A failed request may already have mutated the cart or created an order. Inspect the cart and orders before repeating it.

Groq calls are serialized and spaced within the API process, with configured timeouts, bounded retries, jitter and provider reset or `Retry-After` handling. The optional fallback model is selected at the failed model stage without rerunning accepted MCP mutations. Process-local cooldown does not coordinate replicas or override quotas. Defaults bound each turn to 10 iterations, 20 tool calls, 90 seconds and a projected 90,000-token budget. Sanitized observations are capped at 22,000 bytes and retained history at 65,000 bytes.

### Recommendation data lineage

The agent gathers candidate IDs from successful current-turn search results and compatible available menu entries. The final model reply proposes IDs using `[[dish:ID]]`. The backend removes those markers from final user-facing text, deduplicates selections and projects only verified catalogue facts and applied filter evidence. The server calculates the one-dish quote using the commerce pricing function. A card records metadata availability, comparison limits and outcomes. Recommendation data travels alongside final text in the existing result and conversation history. The UI renders it as text using a collapsible **Why this recommendation?** panel and reuses the existing chat Add to cart workflow.

The budget comparison does not account for other cart items. Missing ratings and allergen metadata are represented as unavailable. Catalogue exclusion checks do not establish cross-contact safety. A missing or malformed selection marker can leave a reply without cards. A verified card does not validate all claims in the free-form text.

## REST and streaming contract

The paths and methods below are from the route registrations. FastAPI exposes `/docs` and `/openapi.json`. The organizer's full participant brief was unavailable, so exact path, method, schema, tool and approval parity cannot be certified. In particular, compare the profile routes, Genie chat/history routes and the high-value approval payload against the official brief before submission. [Route sources](backend/app/api/routes)

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/auth/signup` | Register user and create a cart, return `access_token`. |
| POST | `/api/auth/login` | Issue normal bearer `access_token`. |
| POST | `/api/eval/token` | Non-production synthetic account and `token`. |
| GET, PATCH | `/api/profile` | Read or update authenticated profile. |
| GET | `/api/restaurants` | Filtered restaurant and eligible dish search. |
| GET | `/api/restaurants/{restaurant_id}` | Restaurant detail. |
| GET | `/api/restaurants/{restaurant_id}/menu` | Menu with filtering, availability and restriction indicators. |
| GET, DELETE | `/api/cart` | View or clear current user's cart. |
| POST | `/api/cart/items` | Add by `dish_id` and quantity. |
| PATCH, DELETE | `/api/cart/items/{item_id}` | Update quantity or remove by cart item ID. |
| POST | `/api/orders/preview` | Validate current cart and create an expiring preview. |
| POST, GET | `/api/orders` | Place with `confirmation_id` and optional `high_value_approved`, or list owned orders. |
| GET | `/api/orders/{order_id}` | Owned order details and status history. |
| POST | `/api/orders/{order_id}/cancel` | Cancel eligible owned order with optional reason. |
| GET | `/api/orders/{order_id}/events` | JSON order snapshot with history. |
| GET | `/api/orders/{order_id}/stream` | Authenticated order SSE. |
| POST | `/api/agent/chat` | `message`, optional `session_id`, optional `stream`. JSON by default and SSE with `stream: true`. |
| GET | `/api/agent/conversations` | Latest 40 owned sessions with user text, final responses and stored cards. |
| GET | `/health`, `/ready` | Process liveness and database ping. |
| Streamable HTTP | `/mcp`, `/mcp/` | FastMCP protocol transport. Each commerce tool verifies the bearer identity. |

Account signup, login, non-production evaluator signup and health checks are public routes. Other domain REST routes require `Authorization: Bearer <token>`. Tool discovery is separate from authenticated execution. Tool results use `{ok, data}` or `{ok, error}`. The SDK schemas are discoverable through `tools/list`. The [reviewer guide](README.md#evaluation-token-and-external-mcp) lists all 13 exact tool names.

Chat SSE uses `session`, `status`, `tool_started`, `tool`, `response_delta`, `response_reset`, `cart`, `preview`, `order` and terminal `result` or `error` events as applicable. Provisional text can stream before the model finishes. The agent resets it when the completion turns into a tool call or a partial response fails. The terminal result carries the authoritative reply and structured cards. The UI caches local chat metadata per tab, clears it on logout and can resume server history. An open cart is refreshed on focus and every 15 seconds when idle. Changes can invalidate the displayed preview.

Order SSE emits the current persisted status immediately, polls approximately every three seconds and emits on change plus keep-alive comments. It stops at delivery, cancellation or token expiry. The browser reconnects while tracking an active order. The stream is separate from chat SSE.

## Checkout and order state

```mermaid
flowchart TD
    Cart["Validated cart for one restaurant"] --> Preview["Create owner-bound preview with totals, ETA and expiry"]
    Preview --> Review["Present preview and collect explicit approval"]
    Review --> High{"Total above ₹2,000?"}
    High -->|No| Verify
    High -->|Yes| Second["Collect additional approval"]
    Second --> Verify["Re-read preview, cart, profile and catalogue in transaction"]
    Verify --> Valid{"Owned, unused, unexpired and exact quote still matches?"}
    Valid -->|No| Refresh["Reject placement and request a fresh preview where applicable"]
    Valid -->|Yes| Commit["Consume confirmation, clear cart, write order and first event atomically"]
    Commit --> Placed["PLACED"]
    Placed --> Accepted["ACCEPTED"]
    Accepted --> Preparing["PREPARING"]
    Preparing --> Dispatch["OUT_FOR_DELIVERY"]
    Dispatch --> Delivered["DELIVERED"]
    Placed --> Cancelled["CANCELLED"]
    Accepted --> Cancelled
    Preparing --> Cancelled
```

- **Quote.** Currency is whole rupees. Delivery is ₹49 for positive subtotals below ₹499 and ₹0 otherwise. Tax is 5% rounded up to a rupee. The final payable is subtotal plus tax and delivery. Saved and applicable session ceilings are hard limits. An over-budget order is refused rather than escalated by additional consent.
- **Timing.** Open status requires both the catalogue flag and current Asia/Kolkata hours. The guard handles overnight ranges. ETA is prep time plus Haversine travel at the configured speed, with a five-minute floor for coordinate-based travel or a configured fallback when coordinates are missing. Cart ETA uses the longest prep time.
- **Consent.** Genie accepts exact approval phrases such as `yes` and `confirm the order` only against a usable pending preview. A high-value first approval sets a server-side flag and waits for `confirm high-value order` in a new turn. Genie supplies the actual token to MCP server-side. Direct REST and MCP placement validate the preview and additional boolean attestation. The service cannot verify what the external client displayed to a human.
- **Commit.** The preview stores owner, cart version, quote, restrictions and expiry. Placement revalidates current dish and restaurant availability, diet, allergens, budget and applicable ETA. It compares line items, pricing, address and ETA before claiming the unused confirmation and changing the expected cart version in a transaction. One transaction writes the order and first event. A changed quote, stale version or used or expired confirmation cannot create another order.
- **Lifecycle.** The worker checks for due records once per second when healthy, advances up to 100 due orders per pass, and writes each event with the guarded transition in one transaction. The default state interval is 60 seconds. Cancellation is allowed through `PREPARING` and applies with a guarded status update and event.

## MongoDB collections and ownership

Documents use MongoDB's default unique `_id` index. Foreign keys are application-level references. Arrows indicate aggregate relationships, with catalogue data shared.

```mermaid
erDiagram
    USERS ||--|| CARTS : owns
    USERS ||--o{ ORDERS : owns
    USERS ||--o{ CONFIRMATIONS : owns
    USERS ||--o{ CONVERSATION_SESSIONS : owns
    RESTAURANTS ||--o{ DISHES : lists
    RESTAURANTS ||--o{ ORDERS : fulfils
    ORDERS ||--o{ ORDER_EVENTS : records
    CARTS ||--o{ CONFIRMATIONS : snapshots
```

| Collection | Model and relationships | Additional indexes |
| --- | --- | --- |
| `users` | ObjectId account, lowercased email, password hash for normal users, diet, allergens, budget, city, address and optional coordinates. Evaluation identities carry `eval_profile`. | Unique sparse `email`, sparse `eval_profile`. |
| `restaurants` | Shared catalogue ID, name, city, cuisine, description, coordinates, rating, opening hours, open flag and price band. | Unique `id`, compound `city, is_open, rating DESC`. |
| `dishes` | Shared dish ID and `restaurant_id`, dietary classification, Jain flag, allergens, spice, price, prep time, rating and optional availability. | Unique `id`, `restaurant_id, price`, `restaurant_id, rating DESC, price, id`, `veg_type, allergens`. |
| `carts` | One cart per string user ID, cart version, restaurant ID and embedded items with `item_id`, `dish_id` and quantity. User cart shared across that user's chat sessions. | Unique `user_id`. |
| `confirmations` | Opaque `confirmation_id`, user ID, cart version, snapshot, saved restrictions, creation/expiry and used markers. | Unique `confirmation_id`, TTL 86,400 seconds after `expires_at`. Checkout enforces expiry immediately. |
| `orders` | Unique public order ID, user and restaurant IDs, embedded purchased-line and price snapshot, timestamps, ETA, status and cancellation state. | Unique `order_id`, `user_id, created_at DESC`, `status, next_transition_at`. |
| `order_events` | `order_id`, status and timestamp. User-facing reads authorize against the parent order before retrieving its events. | `order_id, at`. |
| `conversation_sessions` | Session key, user ID, bounded turns with tool observations and cards, restrictions, timestamps, pending preview and turn lease. | `user_id, updated_at DESC`. No session TTL. |
| `eval_token_limits` | Minute bucket keyed by action, source address and interval. Stores count and expiry for signup, login and evaluation. | TTL on `expires_at` with a zero-second offset. |

Normal and evaluation account creation inserts both user and cart in a transaction. JWT `sub` is a user ObjectId serialized as a string. The server derives it from the verified bearer. Request bodies do not choose ownership. Restaurant and dish IDs remain stable across seeding. Cart, order, confirmation and session queries are scoped by the authenticated user. For code-level index definitions see [indexes.py](backend/app/db/indexes.py).

## Deployment topology

```mermaid
flowchart LR
    Browser["Browser or external MCP client"]
    TLS["Optional public HTTPS reverse proxy"]
    subgraph Host["Docker host"]
        Nginx["Frontend Nginx · host 127.0.0.1:5173"]
        subgraph App["Compose app network"]
            API["FastAPI and FastMCP · host 127.0.0.1:8000"]
        end
        subgraph Data["Internal Compose data network"]
            Mongo[("MongoDB rs0")]
            Volume[("mongodb-data volume")]
            Init["mongo-init · one-shot"]
            Seed["Catalogue seed · one-shot"]
            Worker["Order simulator"]
        end
    end
    Browser --> TLS --> Nginx
    Nginx -->|"Unbuffered /api and /mcp"| API
    API --> Mongo
    Worker --> Mongo
    Init --> Mongo
    Init -.-> Seed
    Seed --> Mongo
    Seed -.-> API
    Seed -.-> Worker
    Mongo --> Volume
```

The frontend joins the app network at a pinned address. The API joins both networks. The worker and one-shot database jobs use the internal data network. Remote users should connect through the HTTPS proxy, while local reviewers can use the loopback service ports. Nginx disables proxy buffering for streaming and has a 180-second upstream read timeout. The production profile disables eval-token creation and requires specific HTTPS CORS origins and an acceptable signing secret. See [Compose setup](README.md#docker-compose-and-deployment) for the required frontend build argument and external-database overrides.

## Security and engineering trade-offs

| Boundary | Implemented control | Remaining limitation |
| --- | --- | --- |
| Identity and transport | Argon2 hashes; signed JWTs require `sub`, `iat` and `exp`. Token-derived user IDs scope operations. API responses carry request IDs and sensitive route responses disable caching. | Browser access tokens use local storage and are exposed if same-origin script execution is compromised. There is no server-side refresh or revocation flow. Use HTTPS and a unique secret. |
| Public request limits | Per-source MongoDB minute buckets allow 15 signups, 30 logins and 60 evaluator-token requests. Production disables evaluator signup. | Proxy trust controls accuracy of client address. Rate buckets are not comprehensive abuse protection or quota isolation for chat. |
| Prompt injection | Genie labels observations as untrusted data, removes descriptions and selected sensitive fields before sending tool data to Groq, limits result size and enforces tool and approval rules in code. The Markdown renderer skips raw HTML, suppresses images and renders links as text. | Raw catalogue descriptions are still present in some REST and external MCP results. External assistants must treat them as data. Fields that remain and model prose can still carry misleading content. |
| Constraints | Availability, diet, exclusions, budget and applicable ETA are checked in the commerce path. Missing or malformed allergen metadata blocks a dish when exclusions apply. | Catalogue evidence cannot guarantee absence of cross-contact. Vegan and plant-based wording maps to vegetarian, so strict vegan suitability is unverified. Session language parsing and unsupported diets have gaps. Spice is a search filter rather than a checkout restriction. |
| Side effects | Single-use versioned previews, owner scoping, quote revalidation, atomic placement and cancellation, conversation leases and structured tool results. | External checkout relies on client consent attestation. There is no separate external two-challenge handshake. A failed HTTP request may leave a completed mutation. |
| Persistence and throughput | Shared MongoDB state and transactional worker transitions allow consistent state across readers. Indexed due-status scans and bounded histories reduce per-request work. | Provider scheduling is process-local. More API workers can multiply provider pressure. Order SSE polls MongoDB per client, catalogue search reads by restaurant, and the worker processes due records in batches. No production load or failover test was performed. |
| Deployment | Loopback host ports, an internal data network, a pinned trusted frontend proxy and production config validation. | Bundled MongoDB is single-node and unauthenticated. Hosted secrets, backups, dependency advisories, production headers and operational controls require separate verification. |

Normal runs use actual opening hours. The isolated evaluator only freezes restaurant time. User chat text and selected profile/preferences context are sent to Groq, and conversations persist without a built-in deletion or retention workflow. Use synthetic reviewer data and account for the provider when communicating data handling.

### Security audit findings

- **Credential screening.** Screened the 72 tracked paths and all seven reachable commits, covering 143 distinct tracked path/blob pairs before this documentation edit. No likely credential exposure was identified in the inspected scope. Known development placeholders and synthetic signing-secret values in tests were excluded after context review. The scan looked for known provider token formats, JWTs, private-key markers, credentialed connection URLs and suspicious dotenv assignments. The local secret-bearing env files are ignored. No credential values were printed or tested against services.
- **Scope.** This was a source review and pattern-based Git scan. It does not establish the state of ignored local credentials, unreachable objects, GitHub secret-scanning alerts, forks, deployment settings or dependency advisory status. No production penetration test was run.
- **Deployment issues.** The frontend build needs an explicit `VITE_API_URL` to use its intended proxy. Base Compose embeds the internal database connection for three services. The supplied database and loopback bindings are suitable for local review, and public operation needs the deployment configuration described above.
- **Challenge evidence.** The dataset verifies the M6 minimum and references exact names for two tooling examples. Code and SDK tests verify this app's 13 tool registrations and the REST inventory above. Full compatibility with the participant brief or organizer test harness remains unverified. Public visibility and repository creation were checked via GitHub's unauthenticated API. [GitHub metadata](https://api.github.com/repos/Gitram-hub/Twiggy-Genie) · [Organizer rules](https://acciojob.com/aiopen/rules)

The tracked `frontend/public/feast.png` is the landing illustration. No standalone architecture images were found in tracked files or reachable history. The diagrams above describe the current implementation.
