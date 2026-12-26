"""Run genuine HTTP + MCP + Groq evaluation without touching the configured app database."""
import argparse
import asyncio
import json
import os
import secrets
import socket
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import httpx
import uvicorn


async def verify_lifecycle(base):
    from app.workers.order_simulator import run_once
    async with httpx.AsyncClient(base_url=base, timeout=30) as client:
        account = {"email": "isolated@example.org", "password": secrets.token_urlsafe(20)}
        signup = await client.post("/api/auth/signup", json={**account, "name": "Isolated"})
        signup.raise_for_status()
        assert (await client.post("/api/auth/signup", json={**account, "name": "Isolated"})).status_code == 409
        login = await client.post("/api/auth/login", json=account)
        client.headers["Authorization"] = "Bearer " + login.raise_for_status().json()["access_token"]
        profile = (await client.patch("/api/profile", json={"budget": 500})).json()
        assert profile["budget"] == 500 and "password_hash" not in profile
        assert (await client.get("/api/agent/conversations")).json() == []
        search = (await client.get("/api/restaurants?budget=1000")).json()
        assert search["effective_budget"] == 500
        dish = search["restaurants"][0]["matching_dishes"][0]
        cart = (await client.post("/api/cart/items", json={"dish_id": dish["id"]})).json()
        preview = (await client.post("/api/orders/preview")).json()
        assert preview["final_payable"] == cart["total"] <= 500
        result = (await client.post("/api/orders", json={"confirmation_id": preview["confirmation_id"]})).json()
        assert result["status"] == "PLACED"
        states = []
        async with asyncio.timeout(55), client.stream("GET", f"/api/orders/{result['order_id']}/stream") as stream:
            stream.raise_for_status()
            async for line in stream.aiter_lines():
                if line.startswith("data: "):
                    states.append(json.loads(line[6:])["status"])
                    if states[-1] != "DELIVERED":
                        await asyncio.sleep(1.2)
                        await run_once()
        assert states == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
        print("Verified REST signup, login, profile, checkout and authenticated SSE:", states, flush=True)


async def run(args):
    db = "twiggy_eval_" + secrets.token_hex(8)
    os.environ["MONGODB_DB"] = db
    os.environ["JWT_SECRET"] = secrets.token_urlsafe(48)
    os.environ["ORDER_TRANSITION_SECONDS"] = "1"
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    base = f"http://127.0.0.1:{sock.getsockname()[1]}"
    os.environ["MCP_SERVER_URL"] = base + "/mcp"
    from scripts import evaluate_intents, seed_database
    from app.core.config import get_settings
    from app.services import commerce
    from app.services.guardrails import is_open_now
    from app.main import app

    settings = get_settings()
    if settings.mongodb_db != db or settings.mcp_server_url != base + "/mcp" or (
        not args.smoke_only and not settings.groq_api_key
    ):
        raise RuntimeError("Check isolation settings and Groq credentials")
    print("Evaluation database:", db, flush=True)
    if not await seed_database.seed():
        return 1
    # Freeze only the restaurant clock. JWTs, checkout expiry and elapsed time stay real.
    commerce.is_open_now = lambda row: is_open_now(row, datetime(2026, 12, 25, 19))
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        while not server.started:
            if task.done():
                await task
                raise RuntimeError("Server startup failed")
            await asyncio.sleep(0.1)
        smoke = await asyncio.create_subprocess_exec(
            sys.executable, str(Path(__file__).resolve().parents[1] / "tests/mcp_smoke.py"),
            "--base-url", base,
        )
        if await smoke.wait():
            raise RuntimeError("MCP smoke failed")
        await verify_lifecycle(base)
        if args.smoke_only:
            return 0
        return await evaluate_intents.main(SimpleNamespace(
            base_url=base,
            output=f"../evaluation-retest-{db}.json" if args.case else f"../evaluation-isolated-{db}.json",
            limit=40, case=args.case, stream=bool(args.case or args.stream),
            environment={"database": db, "restaurant_clock_ist": "19:00", "live_groq": True,
                         "transport": "SSE" if args.case or args.stream else "JSON"},
        ))
    finally:
        server.should_exit = True
        await task
        sock.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke-only", action="store_true")
    parser.add_argument("--case", type=int, choices=range(1, 41), action="append")
    parser.add_argument("--stream", action="store_true", help="Run selected or all intents over the browser SSE endpoint.")
    raise SystemExit(asyncio.run(run(parser.parse_args())))
