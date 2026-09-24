"""Session and conversation history management."""

import threading
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

from app.schemas.chat import ChatMessage, MessageRole, SessionDetail


class SessionData:
    """Internal container for conversation history and metadata."""

    def __init__(self, session_id: str, max_history: int = 50):
        self.session_id = session_id
        self.max_history = max_history
        self.created_at = datetime.now(timezone.utc)
        self.updated_at = datetime.now(timezone.utc)
        self.messages: List[ChatMessage] = []

    def add_message(
        self,
        role: MessageRole,
        content: str,
        thoughts: Optional[str] = None,
    ) -> ChatMessage:
        msg = ChatMessage(
            role=role,
            content=content,
            thoughts=thoughts,
            timestamp=datetime.now(timezone.utc),
        )
        self.messages.append(msg)
        if len(self.messages) > self.max_history:
            # Keep the oldest system message if present, or trim oldest
            self.messages = self.messages[-self.max_history :]
        self.updated_at = datetime.now(timezone.utc)
        return msg

    def to_detail(self) -> SessionDetail:
        return SessionDetail(
            session_id=self.session_id,
            created_at=self.created_at,
            updated_at=self.updated_at,
            message_count=len(self.messages),
            history=list(self.messages),
        )


class SessionManager:
    """Thread-safe in-memory session manager for agent conversations."""

    def __init__(self, max_history: int = 50):
        self._sessions: Dict[str, SessionData] = {}
        self._lock = threading.RLock()
        self._max_history = max_history

    def get_or_create_session(self, session_id: Optional[str] = None) -> str:
        with self._lock:
            if not session_id:
                session_id = str(uuid.uuid4())
            if session_id not in self._sessions:
                self._sessions[session_id] = SessionData(
                    session_id=session_id,
                    max_history=self._max_history,
                )
            return session_id

    def add_message(
        self,
        session_id: str,
        role: MessageRole,
        content: str,
        thoughts: Optional[str] = None,
    ) -> ChatMessage:
        with self._lock:
            if session_id not in self._sessions:
                self._sessions[session_id] = SessionData(
                    session_id=session_id,
                    max_history=self._max_history,
                )
            return self._sessions[session_id].add_message(
                role=role,
                content=content,
                thoughts=thoughts,
            )

    def get_history(self, session_id: str) -> List[ChatMessage]:
        with self._lock:
            session = self._sessions.get(session_id)
            if not session:
                return []
            return list(session.messages)

    def get_session_detail(self, session_id: str) -> Optional[SessionDetail]:
        with self._lock:
            session = self._sessions.get(session_id)
            if not session:
                return None
            return session.to_detail()

    def list_sessions(self) -> List[SessionDetail]:
        with self._lock:
            return [s.to_detail() for s in self._sessions.values()]

    def delete_session(self, session_id: str) -> bool:
        with self._lock:
            if session_id in self._sessions:
                del self._sessions[session_id]
                return True
            return False

    def count(self) -> int:
        with self._lock:
            return len(self._sessions)
