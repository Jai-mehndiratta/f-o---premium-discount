from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


def _parse_cors(raw: str) -> List[str]:
    """Split a comma-separated CORS origins string into a list."""
    if not raw or not raw.strip():
        return ["http://localhost:3000"]
    return [o.strip() for o in raw.split(",") if o.strip()]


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
        description="Type of broker client: 'simulated', 'angel_one'. (Shoonya/Fyers/Kite reserved for future use)"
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

    # Use str here so Render env vars (plain text) work directly —
    # parsed into a list via the helper above
    CORS_ORIGINS_RAW: str = Field(
        default="http://localhost:3000",
        alias="CORS_ORIGINS",
        description="Allowed CORS origins — comma-separated, e.g. 'http://localhost:3000,https://myapp.com'"
    )

    @property
    def CORS_ORIGINS(self) -> List[str]:
        return _parse_cors(self.CORS_ORIGINS_RAW)

    # Extensible credentials placeholders
    BROKER_API_KEY: str = ""
    BROKER_API_SECRET: str = ""
    BROKER_ACCESS_TOKEN: str = ""

    # -----------------------------------------------------------------
    # Shoonya Credentials — DISABLED (future use only)
    # Not in use. Angel One is the active broker.
    # Uncomment when Shoonya API access is provisioned.
    # -----------------------------------------------------------------
    # SHOONYA_USER_ID: str = ""
    # SHOONYA_PASSWORD: str = ""
    # SHOONYA_API_KEY: str = ""
    # SHOONYA_TOTP_SECRET: str = ""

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
