"""HTTP contracts against the real application and route registry."""
from .route_registry import route_id, routes

PUBLIC = "/auth/teacher-password-recovery"
QUEUE = "/admin/teacher-password-recovery"
ROUTE_IDS = [f"POST {PUBLIC}", f"GET {QUEUE}", f"POST {QUEUE}/{{request_id}}"]


def test_recovery_routes_are_registered_and_reviews_are_admin_only(client, auth_headers):
    assert {route_id(row) for row in routes() if row["handler"].startswith("routers.password_recovery.")} == set(ROUTE_IDS)
    assert client.post(PUBLIC, json={}).status_code == 422
    assert client.get(QUEUE).status_code == 401
    assert client.post(f"{QUEUE}/1", json={"approve": False}).status_code == 401
    for role in ("teacher", "student", "parent", "secretary"):
        assert client.get(QUEUE, headers=auth_headers[role]).status_code == 403
        assert client.post(f"{QUEUE}/1", json={"approve": False}, headers=auth_headers[role]).status_code == 403
    response = client.get(QUEUE, headers=auth_headers["admin"])
    assert response.status_code == 200
    assert response.json() == {"items": [], "next_before": None}
    assert client.post(f"{QUEUE}/1", json={"approve": False}, headers=auth_headers["admin"]).status_code == 409
