"""FastAPI Dependency Injection helpers."""

from typing import Optional
from fastapi import Depends

from app.core.config import Settings, get_settings
from app.services.agent_control_service import AgentControlService
from app.services.database_service import DatabaseService
from app.services.fabric_control_service import FabricControlService
from app.services.gemini_service import GeminiService
from app.services.session_manager import SessionManager

# Global singleton service references
_session_manager: Optional[SessionManager] = None
_gemini_service: Optional[GeminiService] = None
_agent_control_service: Optional[AgentControlService] = None
_database_service: Optional[DatabaseService] = None
_fabric_control_service: Optional[FabricControlService] = None


def get_session_manager(
    settings: Settings = Depends(get_settings),
) -> SessionManager:
    """Provide singleton SessionManager."""
    global _session_manager
    if _session_manager is None:
        _session_manager = SessionManager(max_history=settings.AGENT_MAX_SESSION_HISTORY)
    return _session_manager


def get_gemini_service(
    settings: Settings = Depends(get_settings),
) -> GeminiService:
    """Provide singleton GeminiService."""
    global _gemini_service
    if _gemini_service is None:
        _gemini_service = GeminiService(settings=settings)
    return _gemini_service


def get_database_service(
    settings: Settings = Depends(get_settings),
) -> DatabaseService:
    """Provide singleton DatabaseService."""
    global _database_service
    if _database_service is None:
        _database_service = DatabaseService(settings=settings)
    return _database_service


def get_fabric_control_service(
    settings: Settings = Depends(get_settings),
    db: DatabaseService = Depends(get_database_service),
    gemini: GeminiService = Depends(get_gemini_service),
    sessions: SessionManager = Depends(get_session_manager),
) -> FabricControlService:
    """Provide singleton FabricControlService."""
    global _fabric_control_service
    if _fabric_control_service is None:
        _fabric_control_service = FabricControlService(
            settings=settings,
            db_service=db,
            gemini_service=gemini,
            session_manager=sessions,
        )
    return _fabric_control_service


def get_agent_control_service(
    settings: Settings = Depends(get_settings),
    gemini: GeminiService = Depends(get_gemini_service),
    sessions: SessionManager = Depends(get_session_manager),
    db: DatabaseService = Depends(get_database_service),
) -> AgentControlService:
    """Provide singleton AgentControlService."""
    global _agent_control_service
    if _agent_control_service is None:
        _agent_control_service = AgentControlService(
            settings=settings,
            gemini_service=gemini,
            session_manager=sessions,
            db_service=db,
        )
    return _agent_control_service
