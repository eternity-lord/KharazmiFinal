"""Public pre-login release metadata must not trigger a download or reveal account data."""
from .route_registry import route_id, routes

ROUTE_IDS = ["GET /updates/status"]


def test_public_update_status_is_read_only_on_public_portal(client, monkeypatch):
    from server_version import VERSION

    from services import release_updates

    def forbidden():
        raise AssertionError("Public update request triggered a network operation")

    monkeypatch.setenv("KHARAZMI_UPDATES_ENABLED", "1")
    monkeypatch.setattr(release_updates, "_cache", {})
    monkeypatch.setattr(release_updates, "_session", forbidden)
    query = "/updates/status?channel=original"
    headers = {"Host": "portal.trycloudflare.com"}
    response = client.get(query, headers=headers)
    assert response.status_code == 200
    assert response.json() == {"serverVersion": VERSION, "android": None}
    assert client.post(query, headers=headers).status_code == 405
    assert {route_id(row) for row in routes() if row["handler"].startswith("services.release_updates.")} == set(ROUTE_IDS)
