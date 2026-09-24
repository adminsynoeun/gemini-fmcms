"""Tests for agent control service actions and status."""

from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_agent_status_endpoint():
    response = client.get("/api/v1/agent/status")
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    agent_state = data["data"]
    assert "agent_id" in agent_state
    assert agent_state["status"] == "idle"
    assert "capabilities" in agent_state
    assert len(agent_state["capabilities"]) > 0


def test_agent_diagnostics_action():
    payload = {"action": "diagnostics"}
    response = client.post("/api/v1/agent/action", json=payload)
    assert response.status_code == 200
    res = response.json()
    assert res["success"] is True
    assert res["action"] == "diagnostics"
    assert "agent_id" in res["result"]


def test_agent_reset_session_action():
    # Create a session first
    chat_res = client.post("/api/v1/chat", json={"message": "Setup temporary session."})
    session_id = chat_res.json()["session_id"]

    # Reset it via agent action
    action_res = client.post(
        "/api/v1/agent/action",
        json={"action": "reset_session", "session_id": session_id},
    )
    assert action_res.status_code == 200
    data = action_res.json()
    assert data["success"] is True
    assert data["result"]["cleared"] is True

    # Verifying session is gone
    check_res = client.get(f"/api/v1/chat/sessions/{session_id}")
    assert check_res.status_code == 404
