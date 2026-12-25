# Requirements matrix

| Requirement | Implementation | Verification |
|---|---|---|
| M1 Authentication and profile | Argon2, JWT expiration, owner-scoped state, profile validation, rate-limited evaluation token | Real MCP tests covered missing, invalid and expired tokens. Live smoke issued independent evaluation tokens and checked cross-user isolation. |
| M2 Commerce API | Official data, diet and allergen checks, distance-based ETA, cart fees, versioned updates, transactional checkout and order lifecycle | Seeded 120 restaurants and 3,000 dishes across six cities. Live smoke verified budget rejection, cart version invalidation, concurrent checkout, replay and cancellation. Simulator verified all four transitions and persisted event history. |
| M3 Remote MCP | Official FastMCP SDK, direct Streamable HTTP at `/mcp`, 13 tools, Pydantic result envelopes, stable domain errors | Official SDK discovered all 13 tools and exercised them over HTTP. SDK 1.9.4 transports result envelopes as JSON text. |
| M4 Chatbot | Native Groq loop, dynamic discovery, bounded tool execution, MongoDB sessions and two-stage high-value approval | Live Groq and MCP calls confirmed. Tests covered tool validation, duplicate rejection and explicit approval. |
| M5 Guardrails | Shared profile checks, stricter session limits, quote validation, single-use transactional confirmation, catalogue description isolation | Local diet and allergen tests and live commerce smoke passed. No general guarantee extends to restrictions the LLM fails to extract or allergies absent from catalogue data. |
| M6 Evaluation | Official intent runner with fresh users, persisted state checks, safety outcomes, latency, usage and cost reporting | See the live results in the README. |
| Engineering | Settings, indexes, request IDs, health checks, Docker and documentation | Ruff, pytest and frontend production build passed. Docker deployment was not run on this host. |
| G1 Chat and tool traces | SSE tool activity, cart state, preview, final response fragments and errors | Verified via local tests and frontend build. Final model fragments are buffered to distinguish final text from tool-call turns. |
| G2 Preference memory | Chatbot can use order history to resolve reorder requests | Dedicated aggregate preference memory was not implemented. |
| G3 Live order tracking | Authenticated SSE and reconnecting React client | Live SSE returned persisted status from placement through delivery. |

## Repository date

GitHub reports creation on December 23, 2026 at 16:35:42 UTC, or 22:05:42 IST. The earliest local commit is December 23 at 22:08:09 IST. [GitHub repository metadata](https://api.github.com/repos/Gitram-hub/Twiggy-Genie)
