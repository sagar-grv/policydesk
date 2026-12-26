import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.conftest import DATABASE_READY

pytestmark = pytest.mark.skipif(not DATABASE_READY, reason="needs Postgres with the demo schema")


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_health_reports_retrieval_and_postgres(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["retrieval"]["chunks"] > 50
    assert body["mcp"]["postgres"] is True
    assert "get_leave_balance" in body["mcp"]["tools"]


def test_employees_endpoint_hides_pii(client):
    employees = client.get("/api/employees").json()["employees"]
    assert len(employees) >= 8
    assert set(employees[0]) == {"employee_id", "full_name", "department", "designation"}


def test_chat_round_trip(client):
    response = client.post("/api/chat", json={"employee_id": "E102", "message": "How many casual days do I have left?", "channel": "text"})
    assert response.status_code == 200
    body = response.json()
    assert "7 casual" in body["answer"]
    assert body["events"]


def test_unknown_employee_is_rejected(client):
    response = client.post("/api/chat", json={"employee_id": "E999", "message": "hello there", "channel": "text"})
    assert response.status_code == 400


def test_overlong_question_is_rejected(client):
    response = client.post("/api/chat", json={"employee_id": "E102", "message": "a" * 501, "channel": "text"})
    assert response.status_code == 422


def test_static_ui_is_served(client):
    assert client.get("/").status_code == 200
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/styles.css").status_code == 200
