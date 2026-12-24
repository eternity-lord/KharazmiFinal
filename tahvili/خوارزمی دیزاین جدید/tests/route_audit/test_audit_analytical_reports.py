from io import BytesIO

from openpyxl import load_workbook

from .route_registry import route_id, routes

ROUTE_IDS = {"GET /analytics/reports/filters", "GET /analytics/reports/{tab}", "GET /analytics/reports/{tab}/export"}


def test_analytical_report_paths_are_registered():
    assert {route_id(r) for r in routes() if r["handler"].startswith("routers.analytical_reports.")} == ROUTE_IDS


def test_report_caps_authorization_row_revision_and_excel_pdf_parity(client, auth_headers, db):
    from models import User

    base = "/analytics/reports"
    admin = auth_headers["admin"]
    filters = dict(start="۱۴۰۵/۰۵/۰۱", end="۱۴۰۵/۰۷/۰۱", branch_id=1)
    for tab in ("class", "teacher", "finance"):
        assert client.get(f"{base}/{tab}", params=filters).status_code == 401
        assert client.get(f"{base}/{tab}", params=filters, headers=auth_headers["teacher"]).status_code == 403
        path = f"{base}/{tab}"
        initial = client.get(path, headers=admin, params=filters)
        assert initial.status_code == 200, initial.text
        initial = initial.json()
        assert initial["scope"]["branch_id"] == 1
        assert any(value["row_count"] > 0 for value in initial["metrics"])
        for metric in initial["metrics"]:
            detail = client.get(path, headers=admin, params={**filters, "revision": initial["revision"],
                                                             "metric": metric["key"]}).json()["detail"]
            assert detail["row_count"] == metric["row_count"]
            assert detail["total"] == metric["total"]
        assert client.get(path, headers=admin, params={**filters, "revision": "0"*64}).status_code == 409
        export = {**filters, "revision": initial["revision"]}
        pdf = client.get(path + "/export", params={**export, "format": "pdf_data"}, headers=admin).json()
        xlsx = client.get(path + "/export", params=export, headers=admin)
        assert xlsx.status_code == 200, xlsx.text
        book = load_workbook(BytesIO(xlsx.content), data_only=False)
        assert pdf["scope"] == initial["scope"]
        assert len(book.worksheets) == 1 + len(initial["metrics"])
        for idx, (metric, original) in enumerate(zip(pdf["metrics"], initial["metrics"]), 1):
            rows = list(book.worksheets[idx].values)[2:]
            assert len(rows) == metric["row_count"]
            assert metric["total"] == original["total"]
            if metric["available"]:
                assert sum(row[4] for row in rows) == original["total"]
            assert [(row[0], row[1], row[4], row[5]) for row in rows] == [
                (row["id"], row["label"], row["amount"], row["denominator"]) for row in metric["rows"]]
    assert client.get(base + "/finance", headers=admin, params={**filters, "end": "1404/12/30"}).status_code == 422
    assert client.get(base + "/finance", headers=admin, params={**filters, "start": "1401/01/01"}).status_code == 422
    assert client.get(base + "/finance", headers=admin, params={**filters, "end": "1500/01/01"}).status_code == 422
    owner = db.get(User, 1)
    before = owner.branch_id
    try:
        owner.branch_id = 1
        db.commit()
        assert client.get(base + "/filters", headers=admin).json()["branch_locked"] is True
        assert client.get(base + "/filters", headers=admin, params={"branch_id": 2}).status_code == 403
        assert client.get(base + "/finance", headers=admin, params={**filters, "branch_id": 2}).status_code == 403
    finally:
        owner.branch_id = before
        db.commit()


def test_current_debt_matches_existing_class_payable_instead_of_period_difference(client, auth_headers, db):
    from financial_calculations import calculate_enrollment_debt_breakdown, class_balance_fields
    from models import Enrollment

    start, end = "1405/06/01", "1405/07/01"
    result = client.get("/analytics/reports/finance", headers=auth_headers["admin"],
                        params={"start": start, "end": end, "branch_id": 1, "course_id": 1}).json()
    metrics = {value["key"]: value for value in result["metrics"]}
    balance = calculate_enrollment_debt_breakdown(db, db.get(Enrollment, 1))
    payable = class_balance_fields(balance)["payable_balance"]
    detail = client.get("/analytics/reports/finance", headers=auth_headers["admin"],
                        params={"start": start, "end": end, "branch_id": 1, "course_id": 1,
                                "metric": "current_debt"}).json()["detail"]
    assert any(row["id"] == 1 and row["amount"] == payable > 0 for row in detail["rows"])
    assert metrics["current_debt"]["total"] != max(0, metrics["commitments"]["total"] - metrics["receipts"]["total"])
    assert metrics["closing_debt"]["total"] is None and not metrics["closing_debt"]["available"]


def test_history_captures_bulk_mutations_rollback_and_reset_without_fabricating_old_totals(tmp_path, audit_app, monkeypatch):
    from datetime import date

    from sqlalchemy import create_engine

    from models import Base, Branch, Course, Enrollment, Student, Transaction
    from services import analytics_history as history
    from services.analytical_reports import Scope, balance_rows

    engine = create_engine(f"sqlite:///{tmp_path / 'analytics.sqlite'}")
    stamp = ["2026-09-01T12:00:00.000Z"]
    monkeypatch.setattr(history, "_CLOCK", "analytics_test_clock()")
    try:
        with engine.connect() as conn:
            conn.connection.driver_connection.create_function("analytics_test_clock", 0, lambda: stamp[0])
            Base.metadata.create_all(conn)
            conn.execute(Branch.__table__.insert().values(id=1, name="شعبه"))
            conn.execute(Course.__table__.insert().values(id=1, branch_id=1, title="کلاس"))
            conn.execute(Student.__table__.insert().values(id=1, first_name="شاگرد"))
            conn.execute(Enrollment.__table__.insert().values(id=1, student_id=1, course_id=1, branch_id=1,
                                                               total_tuition=600, total_paid=100))
            conn.commit()
            history.install_analytics_history(conn)
            scope = Scope(date(2026, 9, 1), date(2026, 9, 4), 1, None, None)
            assert history.closing_state(conn, "2026-09-01T12:00:00.000Z")[1] is None
            old = history.closing_state(conn, "2026-09-03T20:30:00.000Z")[1]
            assert balance_rows(old, scope)[0]["amount"] == 500
            stamp[0] = "2026-09-05T10:00:00.000Z"
            conn.exec_driver_sql("UPDATE enrollments SET total_tuition = 250 WHERE id = 1")
            conn.rollback()
            conn.execute(Transaction.__table__.insert().values(id=1, student_id=1, course_id=1, enrollment_id=1,
                           branch_id=1, amount=400, type="deposit", target_wallet="institute"))
            conn.commit()
            history.install_analytics_history(conn)  # idempotent restart neither moves the marker nor duplicates the baseline
            _, earlier = history.closing_state(conn, "2026-09-04T20:30:00.000Z")
            _, later = history.closing_state(conn, "2026-09-05T20:30:00.000Z")
            assert balance_rows(earlier, scope)[0]["amount"] == 500
            assert balance_rows(later, scope)[0]["amount"] == 200
            conn.exec_driver_sql("DROP TRIGGER analytics_v1_enrollments_update")
            conn.exec_driver_sql("UPDATE enrollments SET is_deleted = 1 WHERE id = 1")
            conn.commit()
            stamp[0] = "2026-09-06T12:00:00.000Z"
            history.install_analytics_history(conn)
            assert history.closing_state(conn, "2026-09-06T11:00:00.000Z")[1] is None
            assert balance_rows(history.closing_state(conn, "2026-09-06T20:30:00.000Z")[1], scope) == []
    finally:
        engine.dispose()


def test_formula_looking_report_cells_are_stored_as_plain_text(audit_app):
    from routers.analytical_reports import _cells
    from openpyxl import Workbook

    workbook = Workbook()
    cell_value = '=HYPERLINK("https://example.invalid","نام کلاس")'
    _cells(workbook.active, [cell_value, 0])
    output = BytesIO()
    workbook.save(output)
    result = load_workbook(output)
    assert result.active["A1"].data_type == "s" and result.active["A1"].value == cell_value
    assert result.active["B1"].value == 0
