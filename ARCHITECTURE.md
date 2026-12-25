# Architecture

```mermaid
flowchart LR
    UI[React chat] --> API[FastAPI Chatbot endpoint]
    API --> State[(MongoDB conversations)]
    API --> Groq[Groq Chat Completions]
    API --> Client[Official MCP ClientSession]
    Client -->|Streamable HTTP| MCP[FastMCP /mcp]
    External[External MCP clients] --> MCP
    REST[FastAPI commerce routes] --> Commerce[CommerceService]
    MCP --> Commerce
    Commerce --> DB[(MongoDB commerce)]
    Worker[Order simulator] --> DB
    DB --> SSE[Order SSE]
    SSE --> UI
```

## Agent turns

The REST route authenticates the bearer token, scopes the conversation lookup by its owner, and acquires a time-limited MongoDB lease. Chatbot forwards the bearer token, initializes an MCP session, discovers tools and validates the published schemas. Groq extracts constraints only from the current user message, then receives the recent turns, restrictions and discovered tool definitions. The loop validates every proposed call, passes stronger session limits to commerce tools, and executes calls in order. Each provider tool message references the actual call ID.

Tool results are passed as data with catalogue descriptions removed. Size limits apply to individual results and saved history. The agent checks iteration, call, time and token budgets. Groq requests have bounded SDK retries. Mutating MCP calls execute once per accepted call and transport failures end the turn. Completed tool batches are checkpointed for subsequent turns. A failed turn consumes its outstanding approval state to avoid automatic replay.

The chat route can return JSON or SSE. SSE carries the session ID, tool start and result events, cart and preview state, provider response fragments and the terminal result. Response fragments are buffered until the completion is known to be a final answer. Order streams send the persisted state immediately and on change. The browser reconnects while a nonterminal order is active.

## Authentication and data

JWTs require subject, issued-at and expiration claims. Passwords use Argon2. REST dependency checks and MCP tool checks derive the user from the verified subject. Evaluation profiles receive independent credentials. The database uses indexed identifiers for restaurants, dishes, per-user carts and orders, confirmations and conversations. Confirmation expiry is enforced at execution and TTL subsequently removes old records.

User/cart state is shared across a user's conversations. Conversation histories and approval state are scoped independently. The bundled dataset IDs remain unchanged. Catalogued opening hours use Asia/Kolkata. Menus distinguish compatible items from unavailable or incompatible items. Cart changes use version-checked updates, and final totals come from persisted prices plus taxes and delivery fees.

## Checkout

```mermaid
sequenceDiagram
    participant Human
    participant Chatbot
    participant MCP
    participant DB as MongoDB
    Chatbot->>MCP: preview_order
    MCP->>DB: Persist user, cart snapshot and expiry
    Chatbot-->>Human: Show exact preview
    Human->>Chatbot: Explicit approval in a new turn
    opt Above ₹2,000
        Chatbot-->>Human: Request second approval
        Human->>Chatbot: Confirm high-value order in another turn
    end
    Chatbot->>MCP: place_order
    MCP->>DB: Revalidate, claim confirmation, consume cart and create order atomically
    MCP-->>Chatbot: Persisted order
    Chatbot-->>Human: Final response
```

Cart identity, quantities, prices, address and ETA are checked against the preview. Restrictions and availability are revalidated using current records. MongoDB transaction write conflicts and version checks serialize competing checkout requests. The worker atomically advances each due status with a matching order event. Cancellation updates the order and records its event in one transaction.

FastMCP 1.9.4 serializes Pydantic result envelopes as JSON text in MCP content. Chatbot also accepts structured results from compatible servers. The supported input schema vocabulary matches the registered tools and unknown schema keywords fail discovery. Stored profile limits are deterministic. Session limits depend on the model recognizing the user's language, followed by deterministic validation of the extracted limits.
