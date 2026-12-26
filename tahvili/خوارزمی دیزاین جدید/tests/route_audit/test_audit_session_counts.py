"""Registered staff routes are read-only and protect both overview and detail."""
from .route_registry import route_id, routes

PREFIX = "/reports/session-counts"
ROUTE_IDS = [f"GET {PREFIX}", f"GET {PREFIX}/details/{{group}}/{{entity_id}}"]


def test_session_counts_are_registered_and_staff_scoped(client, auth_headers):
    assert {route_id(row) for row in routes() if row["handler"].startswith("routers.session_counts.")} == set(ROUTE_IDS)
    for path in (PREFIX, f"{PREFIX}/details/class/1"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers=auth_headers["admin"]).status_code == 200
        assert client.get(path, headers=auth_headers["secretary"]).status_code == 200
        for role in ("teacher", "student", "parent"):
            assert client.get(path, headers=auth_headers[role]).status_code == 403
        assert client.get(path, headers=auth_headers["secretary"], params={"branch_id": 2}).status_code == 403
        assert client.get(path, headers=auth_headers["admin"], params={"limit": 101}).status_code == 422
