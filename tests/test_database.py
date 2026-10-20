"""Tests for Fabric Control Database integration and Text-to-SQL endpoints."""

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_database_status_endpoint():
    """Verify database status and connection details."""
    response = client.get("/api/v1/database/status")
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    db_info = data["data"]
    assert db_info["connected"] is True
    assert db_info["database"] == "fc_enterprise"
    assert db_info["total_tables"] >= 50


def test_database_tables_endpoint():
    """Verify table listing and schema counts."""
    response = client.get("/api/v1/database/tables")
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    tables = data["data"]
    assert len(tables) >= 50
    table_names = [t["name"] for t in tables]
    assert "buyers" in table_names
    assert "purchase_orders" in table_names
    assert "fabric_grn_items" in table_names


def test_database_table_detail_endpoint():
    """Verify table columns and sample rows inspection."""
    response = client.get("/api/v1/database/tables/buyers?samples=3")
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    detail = data["data"]
    assert detail["name"] == "buyers"
    assert len(detail["columns"]) > 0
    col_names = [c["name"] for c in detail["columns"]]
    assert "id" in col_names
    assert "code" in col_names
    assert "name" in col_names


def test_database_safe_query_select():
    """Verify safe SELECT execution."""
    response = client.post(
        "/api/v1/database/query",
        json={"query": "SELECT TOP 2 id, name FROM buyers", "max_rows": 2},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    result = data["data"]
    assert result["row_count"] == 2
    assert "id" in result["columns"]
    assert "name" in result["columns"]


def test_database_safe_query_blocks_mutations():
    """Verify that INSERT/UPDATE/DROP/DELETE mutations are strictly rejected."""
    dangerous_queries = [
        "DROP TABLE buyers",
        "DELETE FROM buyers WHERE id = 1",
        "INSERT INTO buyers (name) VALUES ('Hacked')",
        "UPDATE buyers SET name = 'Hacked'",
        "TRUNCATE TABLE buyers",
    ]
    for q in dangerous_queries:
        response = client.post("/api/v1/database/query", json={"query": q})
        assert response.status_code == 400


def test_agent_action_database_status():
    """Verify agent action for database status inspection."""
    response = client.post(
        "/api/v1/agent/action",
        json={"action": "database_status"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["result"]["connected"] is True
