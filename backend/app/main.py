from uuid import uuid4
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.routing import Route

from app.core.config import get_settings
from app.db.mongodb import close_db, connect_db, get_db
from app.db.indexes import create_indexes
from app.api.routes.auth import router as auth_router
from app.api.routes.profile import router as profile_router
from app.api.routes.restaurants import router as restaurants_router
from app.api.routes.cart import router as cart_router
from app.api.routes.orders import router as orders_router
from app.api.routes.agent import router as agent_router
from app.mcp.server import mcp


mcp_app = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        await connect_db()
        await create_indexes(get_db())
        async with mcp_app.router.lifespan_context(mcp_app):
            yield
    finally:
        await close_db()


app = FastAPI(title="Twiggy Genie", version="1.0.0", lifespan=lifespan)
settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",")],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID", "Retry-After"],
)

@app.middleware("http")
async def request_id(request, call_next):
    request.state.request_id = uuid4().hex
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    if request.url.path.startswith(("/api/", "/mcp")):
        response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(auth_router)
app.include_router(profile_router)
app.include_router(restaurants_router)
app.include_router(cart_router)
app.include_router(orders_router)
app.include_router(agent_router)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/ready")
async def ready():
    await get_db().command("ping")
    return {"status": "ready"}


class StreamableTransport:
    async def __call__(self, scope, receive, send):
        await mcp.session_manager.handle_request(scope, receive, send)


app.router.routes.extend([
    Route("/mcp", StreamableTransport()),
    Route("/mcp/", StreamableTransport()),
])
