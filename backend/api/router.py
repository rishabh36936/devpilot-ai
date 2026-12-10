from __future__ import annotations

from fastapi import APIRouter

from backend.api import auth, chat, kb, ops, rag, repos

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(repos.router)
api_router.include_router(rag.router)
api_router.include_router(chat.router)
api_router.include_router(ops.router)
api_router.include_router(kb.router)
