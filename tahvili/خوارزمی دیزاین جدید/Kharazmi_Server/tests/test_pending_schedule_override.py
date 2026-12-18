"""Unscheduled approval requires explicit consent and must not bypass conflicts."""
from test_group1_blockers import Group1World, hdr

import models


class TestPendingScheduleOverride(Group1World):
    def test_teacher_class_can_be_approved_with_explicit_unscheduled_consent(self):
        cid = self.create_class(days="نامشخص", time="نامشخص", token="tok-teacher", approve=False)
        assert self.enroll(cid, token="tok-teacher").status_code == 200
        assert self.client.post(f"/admin/approve_class/{cid}", headers=hdr("tok-admin")).status_code == 400
        res = self.client.post(f"/admin/approve_class/{cid}?allow_unscheduled=true", headers=hdr("tok-admin"))
        assert res.status_code == 200, res.text
        assert res.json()["schedule_check_available"] is False
        assert cid not in [row["id"] for row in self.client.get("/admin/pending_classes", headers=hdr("tok-admin")).json()]

    def test_override_never_bypasses_a_known_conflict(self):
        self.create_class(days="شنبه", time="17:30", approve=True)
        cid = self.create_class(days="یکشنبه", time="17:30", token="tok-teacher", approve=False)
        self.db.get(models.Course, cid).days_of_week = "شنبه"
        self.db.commit()
        res = self.client.post(f"/admin/approve_class/{cid}?allow_unscheduled=true", headers=hdr("tok-admin"))
        assert res.status_code == 409

    def test_bulk_requires_consent_and_remains_atomic_for_conflicts(self):
        missing = self.create_class(days="نامشخص", time="نامشخص", token="tok-teacher", approve=False)
        self.create_class(days="شنبه", time="17:30", approve=True)
        conflict = self.create_class(days="یکشنبه", time="17:30", token="tok-teacher", approve=False)
        self.db.get(models.Course, conflict).days_of_week = "شنبه"
        self.db.commit()
        endpoint = "/classes/pending_approval/bulk_approve"
        assert self.client.post(endpoint, json={"course_ids": [missing]}, headers=hdr("tok-admin")).status_code == 400
        res = self.client.post(endpoint, json={"course_ids": [missing, conflict], "allow_unscheduled": True}, headers=hdr("tok-admin"))
        assert res.status_code == 409
        res = self.client.post(endpoint, json={"course_ids": [missing], "allow_unscheduled": True}, headers=hdr("tok-admin"))
        assert res.status_code == 200
        assert res.json()["unscheduled_course_ids"] == [missing]

    def test_teacher_cannot_approve_even_with_consent_flag(self):
        cid = self.create_class(days="نامشخص", time="نامشخص", token="tok-teacher", approve=False)
        res = self.client.post(f"/admin/approve_class/{cid}?allow_unscheduled=true", headers=hdr("tok-teacher"))
        assert res.status_code == 403

    def test_missing_day_also_requires_consent(self):
        cid = self.create_class(days="نامشخص", time="17:30", token="tok-teacher", approve=False)
        rows = self.client.get("/admin/pending_classes", headers=hdr("tok-admin")).json()
        assert next(row for row in rows if row["id"] == cid)["schedule_check_available"] is False
        assert self.client.post(f"/admin/approve_class/{cid}", headers=hdr("tok-admin")).status_code == 400
        assert self.client.post(f"/admin/approve_class/{cid}?allow_unscheduled=true", headers=hdr("tok-admin")).status_code == 200

    def test_invalid_time_cannot_be_overridden(self):
        cid = self.create_class(days="شنبه", time="نادرست", token="tok-teacher", approve=False)
        assert self.client.post(f"/admin/approve_class/{cid}?allow_unscheduled=true", headers=hdr("tok-admin")).status_code == 400


def test_android_requires_confirmation_before_requesting_unscheduled_approval():
    from pathlib import Path

    main = Path(__file__).resolve().parents[2] / "KharazmiAdmin/app/src/main"
    activity = (main / "java/com/example/kharazmiadmin/PendingClassesActivity.kt").read_text(encoding="utf8")
    api = (main / "java/com/example/kharazmiadmin/AdminClassApi.kt").read_text(encoding="utf8")
    assert 'getString(R.string.pcls_confirm_unscheduled)' in activity
    assert 'allow_unscheduled = true' in activity
    assert '@Query("allow_unscheduled")' in api
