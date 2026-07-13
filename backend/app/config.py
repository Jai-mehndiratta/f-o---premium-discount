import os
import json
from typing import List, Any
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, field_validator

class Settings(BaseSettings):
    # App Settings
    APP_NAME: str = "F&O Premium Analytics"
    DEBUG: bool = False

    # Database Settings
    DATABASE_URL: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/fo_analytics",
        description="Async PostgreSQL connection URL"
    )

    SYNC_DATABASE_URL: str = Field(
        default="postgresql://postgres:postgres@localhost:5432/fo_analytics",
        description="Sync PostgreSQL connection URL for migrations and script loading"
    )

    # Broker settings
    BROKER_CLIENT_TYPE: str = Field(
        default="simulated",
        description="Type of broker client: 'simulated', 'fyers', 'kite', 'angel_one', 'shoonya'"
    )

    # Market Data
    LOT_SIZE_FILE_PATH: str = Field(
        default="data/lot_sizes.csv",
        description="Path to local static lot size CSV file (relative to backend dir)"
    )

    WS_PUSH_INTERVAL: float = Field(
        default=1.0,
        description="WebSocket broadcast throttling interval in seconds"
    )

    CORS_ORIGINS: List[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://localhost:3001"],
        description="Allowed CORS origins — comma-separated in env, e.g. 'http://localhost:3000,https://myapp.com'"
    )

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def _parse_cors_origins(cls, v: Any) -> List[str]:
        """Accept both JSON list and comma-separated string from env vars."""
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("["):
                try:
                    return json.loads(v)
                except json.JSONDecodeError:
                    pass
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        if isinstance(v, list):
            return v
        return [str(v)]

    # Extensible credentials placeholders
    BROKER_API_KEY: str = ""
    BROKER_API_SECRET: str = ""
    BROKER_ACCESS_TOKEN: str = ""

    # Shoonya Credentials
    SHOONYA_USER_ID: str = ""
    SHOONYA_PASSWORD: str = ""
    SHOONYA_API_KEY: str = ""
    SHOONYA_TOTP_SECRET: str = ""

    # Angel One Credentials
    ANGEL_API_KEY: str = ""
    ANGEL_CLIENT_ID: str = ""
    ANGEL_MPIN: str = ""
    ANGEL_TOTP_SECRET: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

settings = Settings()
