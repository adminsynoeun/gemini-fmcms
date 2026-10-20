"""Configuration management using pydantic-settings."""

import json
from functools import lru_cache
from typing import List, Union
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Project metadata
    PROJECT_NAME: str = Field(default="Gemini FMCMS", description="Name of the application")
    APP_VERSION: str = Field(default="1.0.0", description="Application version")
    APP_ENV: str = Field(default="development", description="Environment: development, production, test")
    DEBUG: bool = Field(default=True, description="Debug mode")

    # Server Networking
    SERVER_HOST: str = Field(default="0.0.0.0", description="Server host interface")
    SERVER_PORT: int = Field(default=8090, description="Server listen port")
    API_V1_PREFIX: str = Field(default="/api/v1", description="Prefix for API version 1")

    # CORS Configuration
    CORS_ORIGINS: List[str] = Field(
        default=["*"],
        description="Allowed CORS origins list or JSON-encoded array",
    )

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Union[str, List[str]]) -> List[str]:
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("[") and v.endswith("]"):
                try:
                    return json.loads(v)
                except Exception:
                    pass
            # Split comma-separated string
            return [i.strip() for i in v.split(",") if i.strip()]
        elif isinstance(v, list):
            return v
        return ["*"]

    # Google Gemini API Settings
    GEMINI_API_KEY: str = Field(
        default="",
        description="Google Gemini API key for official google-genai SDK",
    )
    GEMINI_MODEL: str = Field(
        default="gemini-3.8-flash",
        description="Default Gemini model to use for agent reasoning",
    )
    GEMINI_FALLBACK_MODEL: str = Field(
        default="gemini-3.5-flash",
        description="Fallback Gemini model if primary is unavailable",
    )
    GEMINI_TEMPERATURE: float = Field(
        default=0.7,
        ge=0.0,
        le=2.0,
        description="Sampling temperature",
    )
    GEMINI_MAX_OUTPUT_TOKENS: int = Field(
        default=4096,
        description="Max output tokens for Gemini completion",
    )

    # Gemini Thinking Configuration
    GEMINI_INCLUDE_THOUGHTS: bool = Field(
        default=True,
        description="Whether to capture and return thought processes from Gemini thinking models",
    )
    GEMINI_THINKING_BUDGET: int = Field(
        default=2048,
        description="Thinking token budget for models supporting thinking_config (0 for unbounded/auto)",
    )

    # Agent Control Service Settings
    AGENT_NAME: str = Field(
        default="FMCMS-Agent-Prime",
        description="Agent service identity name",
    )
    AGENT_SYSTEM_PROMPT: str = Field(
        default=(
            "You are the FMCMS Intelligent Agent Controller, specialized in reasoning through "
            "complex user tasks, providing structured insights, and step-by-step thinking for "
            "control and management operations."
        ),
        description="Default system instruction for the agent control service",
    )
    AGENT_MAX_SESSION_HISTORY: int = Field(
        default=50,
        description="Maximum number of historical conversation turns to retain per session",
    )

    # Fabric Control Database Settings
    DB_CONNECTION: str = Field(
        default="sqlserver",
        description="Database connection driver type (sqlserver)",
    )
    DB_HOST: str = Field(
        default="127.0.0.1",
        description="Database server hostname or IP address",
    )
    DB_PORT: int = Field(
        default=12433,
        description="Database port",
    )
    DB_FALLBACK_PORT: int = Field(
        default=14333,
        description="Fallback database port if DB_PORT connection fails",
    )
    DB_DATABASE: str = Field(
        default="fc_enterprise",
        description="Database catalog name",
    )
    DB_USERNAME: str = Field(
        default="sa",
        description="Database username",
    )
    DB_PASSWORD: str = Field(
        default="TL404@2026$@@",
        description="Database user password",
    )
    DB_SCHEMA: str = Field(
        default="dbo",
        description="Default schema namespace",
    )
    DB_QUERY_TIMEOUT: int = Field(
        default=25,
        description="SQL query timeout in seconds",
    )
    DB_MAX_ROWS: int = Field(
        default=100,
        description="Maximum rows to return in an agent query response",
    )


@lru_cache()
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
