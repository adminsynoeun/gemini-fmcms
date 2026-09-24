"""Tests for agent chat, thinking reasoning, and sessions."""

from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_agent_chat_thinking_response():
    """Test asking the agent and receiving a structured reply with thinking steps."""
    payload = {
        "message": "Calculate dispatch requirements for 5 delivery drones and explain reasoning.",
        "include_thinking": True,
        "thinking_budget": 1024,
    }
    response = client.post("/api/v1/chat", json=payload)
    assert response.status_code == 200
    data = response.json()

    assert data["role"] == "assistant"
    assert "session_id" in data
    assert len(data["content"]) > 0
    assert data["thinking"] is not None
    assert isinstance(data["thinking_steps"], list)
    assert len(data["thinking_steps"]) > 0
    assert "duration_ms" in data


def test_session_continuity_and_history():
    """Test multi-turn conversation maintains session state."""
    # Turn 1
    t1 = client.post("/api/v1/chat", json={"message": "System status check."})
    assert t1.status_code == 200
    session_id = t1.json()["session_id"]

    # Turn 2 with same session_id
    t2 = client.post(
        "/api/v1/chat",
        json={"session_id": session_id, "message": "Confirm drone status."},
    )
    assert t2.status_code == 200
    assert t2.json()["session_id"] == session_id

    # Inspect session details
    session_res = client.get(f"/api/v1/chat/sessions/{session_id}")
    assert session_res.status_code == 200
    session_data = session_res.json()["data"]
    # 2 user messages + 2 assistant messages = 4
    assert session_data["message_count"] == 4


def test_streaming_chat_sse():
    """Test streaming chat endpoint returns SSE events for thinking and answer."""
    payload = {
        "message": "Stream analysis of perimeter security sensor grid.",
        "include_thinking": True,
    }
    with client.stream("POST", "/api/v1/chat/stream", json=payload) as response:
        assert response.status_code == 200
        assert "text/event-stream" in response.headers["content-type"]
        events = []
        for line in response.iter_lines():
            if line and line.startswith("data: "):
                events.append(line)
        assert len(events) >= 3  # at least init, thoughts/answers, done
