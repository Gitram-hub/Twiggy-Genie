# Implementation plan

1. Audit the existing FastAPI, commerce service, MCP server, simulator, frontend, dataset and evaluator.
2. Preserve the shared commerce service and replace the heuristic Chatbot route with async Groq tool selection over real MCP.
3. Add durable conversations, explicit checkout approval, price and cart revalidation, and atomic persistence.
4. Wire the existing React interface to chat and order streams.
5. Verify the protocol locally, run the seeded commerce flow and run all official intents against a dedicated evaluation database.
6. Record the actual verification outcomes and deployment instructions.

The old reported 40/40 evaluated whether MCP search returned `ok`. The replacement exercises Chatbot and verifies evidence and persisted state. Its results use a different success criterion.
