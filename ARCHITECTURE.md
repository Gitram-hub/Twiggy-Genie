# Architecture

```mermaid
flowchart LR
    UI[React chat] --> API[FastAPI Genie endpoint]
    API --> State[(MongoDB conversations)]
    State --> Context[History and active limits]
    API --> Context
    Context --> Groq[Groq Chat Completions]
    Groq -->|Tool selection| Client[Official MCP ClientSession]
    Client -->|Streamable HTTP| MCP[FastMCP /mcp]
    External[External MCP clients] --> MCP
    REST[FastAPI commerce routes] --> Commerce[CommerceService]
    MCP --> Guard[JWT ownership and typed input checks]
    Guard --> Commerce
    Commerce -->|Validated tool results| Client
    Client -->|Tool call ID and sanitized observations| Groq
    Groq -->|Final response| API
    API -->|Authenticated SSE| UI
    Commerce --> DB[(MongoDB commerce)]
    Worker[Order simulator] --> DB
    DB --> SSE[Order SSE]
    SSE --> UI
```

## Agent turns

The REST route authenticates the bearer token, scopes the conversation lookup by its owner, and acquires a time-limited MongoDB lease. Genie forwards the bearer token, initializes an MCP session, discovers tools and validates the published schemas. Groq extracts constraints only from the current user message, then receives the recent turns, restrictions and discovered tool definitions. The loop validates every proposed call, passes stronger session limits to commerce tools, and executes calls in order. Each provider tool message references the actual call ID.

Tool results are passed as explicitly labeled untrusted data with catalogue descriptions removed. Size limits apply to individual results and saved history. The agent checks iteration, call, time and token budgets. The SDK itself does not retry. The orchestrator retries only the failed model stage up to the configured limit, with bounded exponential backoff, jitter, provider reset/Retry-After handling, process-wide request spacing and an optional fallback model. Groq requests are serialized within each API process to avoid bursts. If the remaining cooldown exceeds the turn deadline, the API reports rate limiting rather than retrying early. Cooldown coordination remains process-local; retries cannot override exhausted provider quotas. Mutating MCP calls execute once per accepted call and transport failures end the turn. Completed tool batches are checkpointed for subsequent turns. A failed turn consumes its outstanding approval state to avoid automatic replay.

The chat route can return JSON or SSE. SSE carries the session ID, tool start and result events, cart and preview state, provider response fragments and the terminal result. Response fragments are buffered until the completion is known to be a final answer. Order streams send the persisted state immediately and on change. The browser reconnects while a nonterminal order is active. The UI consumes cart snapshots on chat events, refreshes an open cart on focus and every 15 seconds, and discards outdated previews. A search trace exposes sampled menu items and an effective budget. The UI labels these as search-time matches.

## Memory and ownership

GET /api/agent/conversations reads the latest 40 sessions of the verified JWT subject, returning user text and final answers only. The browser uses a tab cache to retain timestamps and activity, cleared at logout. The server keeps a bounded history per conversation. After switching chats, request a new quote before confirming. The preferences tool derives up to three repeated dishes from the last 20 delivered orders. These hints are never authorizations to purchase.

An explicit standalone budget change replaces the conversation ceiling. The profile maximum still applies to search, cart validation and checkout. Common exclusions and explicit ordering language have deterministic parsing as a supplement to model extraction. The restaurant clock is real in normal operation. Only the isolated evaluation process fixes the restaurant time, leaving authentication, order simulation and confirmation deadlines on the real clock.

## Authentication and data

JWTs require subject, issued-at and expiration claims. Passwords use Argon2. REST dependency checks and MCP tool checks derive the user from the verified subject. Evaluation profiles receive independent credentials. The database uses indexed identifiers for restaurants, dishes, per-user carts and orders, confirmations and conversations. Confirmation expiry is enforced at execution and TTL subsequently removes old records. Production settings reject known development secrets and require explicit HTTPS browser origins.

User/cart state is shared across a user's conversations. Conversation histories and approval state are scoped independently. The bundled dataset IDs remain unchanged. Catalogued opening hours use Asia/Kolkata. Menus distinguish compatible items from unavailable or incompatible items. Cart changes use version-checked updates, and final totals come from persisted prices plus taxes and delivery fees.

## Checkout

```mermaid
sequenceDiagram
    participant Human
    participant Genie
    participant MCP
    participant DB as MongoDB
    Genie->>MCP: preview_order
    MCP->>DB: Persist user, cart snapshot and expiry
    Genie-->>Human: Show exact preview
    Human->>Genie: Explicit approval in a new turn
    opt Above ₹2,000
        Genie-->>Human: Request second approval
        Human->>Genie: Confirm high-value order in another turn
    end
    Genie->>MCP: place_order
    MCP->>DB: Revalidate, claim confirmation, consume cart and create order atomically
    MCP-->>Genie: Persisted order
    Genie-->>Human: Final response
```

Cart identity, quantities, prices, address and ETA are checked against the preview. Restrictions and availability are revalidated using current records. MongoDB transaction write conflicts and version checks serialize competing checkout requests. The worker atomically advances each due status with a matching order event. Cancellation updates the order and records its event in one transaction.

FastMCP 1.9.4 serializes Pydantic result envelopes as JSON text in MCP content. Genie also accepts structured results from compatible servers. The supported input schema vocabulary matches the registered tools and unknown schema keywords fail discovery. Stored profile limits are deterministic. Session limits depend on the model recognizing the user's language, followed by deterministic validation of the extracted limits.

## Deployment

Compose serves the compiled React app through Nginx. Nginx proxies `/api` and `/mcp` to FastAPI with streaming buffering disabled. The FastAPI host port is bound to loopback; remote access should terminate HTTPS at a reverse proxy and reach the frontend proxy. The database runs on an internal network, and Uvicorn trusts forwarded headers only from the configured frontend container IP and loopback. Compose requires an explicit `PRODUCTION`, `JWT_SECRET`, and `CORS_ORIGINS` value. Production startup rejects a short or known development JWT secret and non-HTTPS browser origins.
