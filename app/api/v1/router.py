"""API v1 master router."""

from fastapi import APIRouter

from app.api.v1.endpoints import agent, chat, database, health

api_v1_router = APIRouter()

api_v1_router.include_router(health.router)
api_v1_router.include_router(chat.router)
api_v1_router.include_router(agent.router)
api_v1_router.include_router(database.router)
