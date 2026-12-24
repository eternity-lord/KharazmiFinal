"""Atomic publication, branch visibility and financial separation for F22."""
from sqlalchemy import select

from .route_registry import route_id, routes

ROUTE_IDS = {"GET /rate_advice", "PUT /rate_advice"}


def test_rate_advice_routes_are_explicit():
    assert {route_id(row) for row in routes() if row["handler"].startswith("routers.rate_advice.")} == ROUTE_IDS


def test_rate_advice_is_advisory_scoped_and_rejects_stale_revisions(client, auth_headers, db):
    from models import Course, InstituteShare, PricingTable, RateAdvice, Settlement, Teacher, Transaction, User

    path = "/rate_advice"
    admin, teacher = (auth_headers[role] for role in ("admin", "teacher"))
    models = (Course, InstituteShare, PricingTable, Settlement, Transaction)

    def finance_snapshot():
        return {model.__name__: db.execute(select(model.__table__).order_by(model.id)).all() for model in models}

    initial = finance_snapshot()
    admin_user, teacher_profile = db.get(User, 1), db.get(Teacher, 1)
    original_admin_branch, original_teacher_branch = admin_user.branch_id, teacher_profile.branch_id
    draft = {"branch_id": 1, "description": "  صرفاً پیشنهاد مدیر  ", "rows": [
        {"attendees": 4, "amount_toman": 450000}, {"attendees": 1, "amount_toman": 200000},
    ]}
    branch_two = {**draft, "branch_id": 2, "description": "پیشنهاد شعبهٔ دوم"}
    try:
        got = client.get(path, headers=admin).json()
        assert got["branch_id"] is None and {b["id"] for b in got["available_branches"]} == {1, 2}
        assert client.get(path, headers=teacher).json()["notice"] is None
        assert client.get(path, headers=teacher, params={"branch_id": 2}).status_code == 403
        assert client.get(path).status_code == 401
        assert client.put(path, json=draft).status_code == 401
        for role in ("secretary", "student", "parent"):
            assert client.get(path, headers=auth_headers[role]).status_code == 403
        for role in ("teacher", "secretary", "student", "parent"):
            assert client.put(path, headers=auth_headers[role], json=draft).status_code == 403
        for changes in ({"description": "   "}, {"rows": [draft["rows"][0]] * 2}, {"rows": []},
                        {"rows": [{"attendees": 0, "amount_toman": 200}]},
                        {"rows": [{"attendees": 1, "amount_toman": 1_000_000_001}]},
                        {"rows": [{"attendees": True, "amount_toman": 200}]},
                        {"price_per_session": 123}):
            assert client.put(path, headers=admin, json={**draft, **changes}).status_code == 422
        assert client.get(path, headers=teacher).json()["notice"] is None
        assert client.put(path, headers=admin, json=branch_two).status_code == 200
        assert client.get(path, headers=teacher).json()["notice"] is None

        saved = client.put(path, headers=admin, json=draft)
        assert saved.status_code == 200, saved.text
        notice = saved.json()["notice"]
        assert notice["description"] == draft["description"].strip()
        assert notice["rows"] == list(reversed(draft["rows"]))
        assert client.get(path, headers=teacher).json()["notice"] == notice
        assert client.put(path, headers=admin, json=draft).status_code == 409
        new_draft = {**draft, "description": "پیشنهاد تازه", "expected_revision": notice["revision"]}
        new_notice = client.put(path, headers=admin, json=new_draft).json()["notice"]
        assert new_notice["revision"] != notice["revision"]
        assert client.put(path, headers=admin, json=new_draft).status_code == 409
        assert client.get(path, headers=teacher).json()["notice"] == new_notice

        admin_user.branch_id, teacher_profile.branch_id = 1, 2
        db.commit()
        assert client.get(path, headers=admin, params={"branch_id": 2}).status_code == 403
        assert client.put(path, headers=admin, json=branch_two).status_code == 403
        assert client.get(path, headers=teacher).json()["notice"]["description"] == branch_two["description"]
        assert finance_snapshot() == initial
    finally:
        db.rollback()
        admin_user.branch_id, teacher_profile.branch_id = original_admin_branch, original_teacher_branch
        db.query(RateAdvice).filter(RateAdvice.branch_id.in_((1, 2))).delete(synchronize_session=False)
        db.commit()
