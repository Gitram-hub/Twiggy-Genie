# Requirements and Verification Matrix

This matrix describes the current implementation and recorded evidence. A passing unit test or a source-level guard is not proof of production deployment or live-model performance.

| Area | Implementation | Verification | Remaining limits |
|---|---|---|---|
| Authentication and isolation | Argon2 password hashes, signed expiring JWTs, owner-scoped carts/orders/conversations, and indexed unique identifiers. Production configuration rejects the development JWT secret and non-HTTPS CORS origins. | `backend/tests/test_mcp_agent.py`, `backend/tests/test_genie.py`, and isolated REST/MCP smoke scripts. | Browser bearer tokens are stored in local storage; protect the UI against XSS and use HTTPS. |
| Commerce and order lifecycle | Filtered restaurant/menu search, Asia/Kolkata hours, ETA estimates, persisted-price previews, atomic order placement, single-use confirmations, order tracking and cancellation through `PREPARING`. REST failures use non-success HTTP status codes. | `backend/tests/test_checkout.py`; isolated REST/MCP lifecycle checks. | ETA is an estimate and catalogue metadata may be incomplete. |
| MCP | FastMCP Streamable HTTP, JWT-derived identity, strict schemas, user-scoped tools, bounded results, and explicit preview/approval calls. | `backend/tests/test_mcp_agent.py` uses a real HTTP MCP transport; `backend/tests/mcp_smoke.py` exercises authenticated client operations. | External high-value approval is an MCP client's attestation; the server cannot verify that the client displayed a human approval prompt. |
| Agent | Groq tool selection remains the commerce decision-maker; the agent validates tool schemas and restrictions, redacts observations, checkpoints tool batches, and requires a separate approval turn before checkout. Explicit ordering language is recognized conservatively to improve delegated orders. | `backend/tests/test_mcp_agent.py`, `backend/tests/test_genie.py`, and browser tests. | Natural-language interpretation remains probabilistic. Verify multi-turn live-model outcomes with the isolated evaluator. |
| Guardrails | Profile and session restrictions combine conservatively; allergen aliases, unknown allergen metadata, budget-with-fees, ETA, availability and high-value confirmation are checked at the service boundary. MCP observations are labeled untrusted. | `backend/tests/test_guardrails.py`, `backend/tests/test_checkout.py`, `backend/tests/test_genie.py`. | Allergy safety is only as complete as the catalogue and cannot establish absence of cross-contact. |
| Provider resilience | Per-event-loop serialized and spaced Groq requests, configured timeouts, bounded exponential retries with jitter, provider reset/Retry-After handling, optional fallback model, and an explicit rate-limit response when cooldown exceeds the request deadline. | `backend/tests/test_genie.py`; verify actual quota behavior with a live evaluation. | Provider quotas and account availability are external; retries cannot guarantee a 40-case run when quota is exhausted. Cooldown coordination is process-local. |
| Evaluation | Isolated runner generates a fresh database name and JWT secret, seeds official fixtures, starts a local API/MCP server, records raw cases and checks persisted outcomes. | `python -m scripts.isolated_eval --smoke-only` and `python -m scripts.isolated_eval`. | Evaluation writes to the configured MongoDB cluster and live evaluation calls consume provider quota. The saved 40-case report predates this hardening and must not be reported as a post-change result. |
| Deployment and docs | Compose passes explicit production settings and secrets, serves the frontend through Nginx, proxies API/MCP streaming without buffering, and keeps the backend host port loopback-bound. | Static config review and local lint/tests. | A Docker deployment and live 40-case evaluation still require execution; set production HTTPS origins and a unique secret. |

## Commands

Run from `backend`:

```powershell
.\venv\Scripts\python.exe -m pytest tests -q -o asyncio_default_fixture_loop_scope=function
.\venv\Scripts\ruff.exe check app scripts tests
.\venv\Scripts\python.exe -m scripts.isolated_eval --smoke-only
.\venv\Scripts\python.exe -m scripts.isolated_eval --stream
```

Run from `frontend`:

```powershell
npm.cmd test
npm.cmd run lint
npm.cmd run build
```

The live evaluator creates and retains a distinct synthetic database. Do not point it at the application database.
