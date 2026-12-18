"""A proposed class without a schedule must not break the whole queue."""
from test_group1_blockers import Group1World, hdr


class TestPendingUnscheduledClasses(Group1World):
    def test_unscheduled_teacher_class_is_visible_but_not_approved_blindly(self):
        missing_id = self.create_class(days="نامشخص", time="نامشخص", token="tok-teacher", approve=False)
        valid_id = self.create_class(days="شنبه", time="17:30", token="tok-teacher", approve=False)
        response = self.client.get("/admin/pending_classes", headers=hdr("tok-admin"))
        assert response.status_code == 200
        rows = {row["id"]: row for row in response.json()}
        assert rows[missing_id]["schedule_check_available"] is False
        assert rows[valid_id]["schedule_check_available"] is True
        assert self.client.post(f"/admin/approve_class/{missing_id}", headers=hdr("tok-admin")).status_code == 400


def test_android_shows_unavailable_schedule_warning():
    from pathlib import Path

    app = Path(__file__).resolve().parents[2] / "KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin"
    assert "schedule_check_available == false" in (app / "PendingClassesActivity.kt").read_text(encoding="utf8")
    assert "schedule_check_available: Boolean? = null" in (app / "AppModels.kt").read_text(encoding="utf8")
