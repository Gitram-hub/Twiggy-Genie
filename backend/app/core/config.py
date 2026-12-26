from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore", hide_input_in_errors=True)

    mongodb_uri: str = "mongodb://127.0.0.1:27017/?replicaSet=rs0"
    mongodb_db: str = Field(default="twiggy_genie", validation_alias=AliasChoices("MONGODB_DB", "MONGODB_DATABASE"))
    production: bool = False
    jwt_secret: str = "development-only-change-me"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = Field(default=30, gt=0)
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_fallback_model: str = ""
    mcp_server_url: str = "http://127.0.0.1:8000/mcp"
    max_agent_iterations: int = Field(default=10, ge=1, le=30)
    max_agent_tool_calls: int = Field(default=20, ge=1, le=100)
    agent_timeout_seconds: int = Field(default=90, gt=0)
    agent_token_budget: int = Field(default=90_000, ge=1000)
    cors_origins: str = "http://localhost:5173"
    delivery_speed_kmph: float = Field(default=25.0, gt=0, allow_inf_nan=False)
    fallback_travel_minutes: int = Field(default=15, ge=1)
    order_transition_seconds: int = Field(default=60, ge=1)
    confirmation_minutes: int = Field(default=10, ge=1)

    @model_validator(mode="after")
    def validate_production_secret(self):
        if self.jwt_algorithm not in {"HS256", "HS384", "HS512"}:
            raise ValueError("Use a supported HMAC algorithm.")
        if not self.mcp_server_url.startswith("https://"):
            from urllib.parse import urlsplit
            url = urlsplit(self.mcp_server_url)
            if url.scheme != "http" or url.hostname not in {"127.0.0.1", "::1", "localhost"}:
                raise ValueError("Use HTTPS for a remote MCP server.")
        if self.production and (
            len(self.jwt_secret) < 32 or self.jwt_secret == "change-this-in-production-to-a-long-random-secret"
        ):
            raise ValueError("Set a unique JWT_SECRET with at least 32 characters for production.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
