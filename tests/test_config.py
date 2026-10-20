"""Tests for pydantic-settings configuration."""

import os
from app.core.config import Settings


def test_default_settings():
    settings = Settings()
    assert settings.PROJECT_NAME == "Gemini FMCMS"
    assert settings.SERVER_PORT == 8090
    assert settings.API_V1_PREFIX == "/api/v1"
    assert settings.GEMINI_MODEL in ["gemini-3.8-flash", "gemini-3.5-flash", "gemini-3.6-flash", "gemini-2.5-flash"]
    assert settings.GEMINI_INCLUDE_THOUGHTS is True
    assert settings.DB_CONNECTION == "sqlserver"
    assert settings.DB_DATABASE == "fc_enterprise"
    assert settings.DB_USERNAME == "sa"


def test_cors_origins_parsing():
    # Test JSON list parsing
    s1 = Settings(CORS_ORIGINS='["http://localhost:3000", "http://localhost:5173"]')
    assert len(s1.CORS_ORIGINS) == 2
    assert "http://localhost:3000" in s1.CORS_ORIGINS

    # Test comma-separated parsing
    s2 = Settings(CORS_ORIGINS="http://foo.com,http://bar.com")
    assert len(s2.CORS_ORIGINS) == 2
    assert "http://foo.com" in s2.CORS_ORIGINS


def test_env_override(monkeypatch):
    monkeypatch.setenv("PROJECT_NAME", "Custom FMCMS Cluster")
    monkeypatch.setenv("SERVER_PORT", "9090")
    monkeypatch.setenv("GEMINI_THINKING_BUDGET", "4096")

    settings = Settings()
    assert settings.PROJECT_NAME == "Custom FMCMS Cluster"
    assert settings.SERVER_PORT == 9090
    assert settings.GEMINI_THINKING_BUDGET == 4096
