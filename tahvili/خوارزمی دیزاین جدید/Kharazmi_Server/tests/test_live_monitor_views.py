"""The two read-only monitors agree about active membership and session phase."""
import json
import time

import models
from test_group1_blockers import Group1World, hdr


class TestLiveMonitorViews(Group1World):
    def setUp(self):
        super().setUp()
        self.db.add(models.Branch(id=2, name='Other synthetic branch', active=True))
        self.db.add_all([
            models.Course(id=61, title='Local live class', teacher_id=51, branch_id=1),
            models.Course(id=62, title='Other live class', teacher_id=51, branch_id=2),
            models.Course(id=63, title='Archived live class', teacher_id=51, branch_id=1, is_deleted=True),
            models.Student(id=43, first_name='Archived', branch_id=1, is_deleted=True),
            models.Student(id=44, first_name='Suspended', branch_id=1, is_suspended=True),
        ])
        self.db.flush()
        self.db.add_all(models.Enrollment(student_id=i, course_id=61, branch_id=1) for i in (41, 42, 43, 44))
        roster = json.dumps({'41': {'status': 'Late'}, '43': {'status': 'Present'}, '44': {'status': 'Absent'}})
        started = int(time.time()) - 120
        self.db.add_all(models.LiveSession(id=key, course_id=key - 10, teacher_id=51, started_at_ts=started,
                                           status='LIVE', live_roster=roster) for key in (71, 72, 73))
        self.db.commit()

    def test_consistent_counts_for_both_office_roles(self):
        for token in ('tok-admin', 'tok-sec'):
            with self.subTest(token=token):
                listing = self.client.get('/admin/live_sessions', headers=hdr(token))
                listing.raise_for_status()
                [card] = listing.json()
                assert card['live_session_id'] == 71
                response = self.client.get('/admin/live_sessions/71/roster', headers=hdr(token))
                response.raise_for_status()
                roster = response.json()
                keys = ('total_enrolled', 'present', 'absent', 'undetermined')
                assert [card[key] for key in keys] == [roster[key] for key in keys] == [2, 1, 0, 1]
                assert [(row['student_id'], row['status']) for row in roster['students']] == [(41, 'Late'), (42, 'UNSET')]
                assert roster['elapsed_minutes'] >= 2
                assert self.client.get('/admin/live_sessions/72/roster', headers=hdr(token)).status_code == 404

    def test_closed_roster_has_phase_but_no_running_clock(self):
        self.client.post('/attendance/71/cancel_live', headers=hdr('tok-teacher')).raise_for_status()
        assert self.client.get('/admin/live_sessions', headers=hdr('tok-admin')).json() == []
        row = self.client.get('/admin/live_sessions/71/roster', headers=hdr('tok-admin')).json()
        assert (row['status'], row['elapsed_minutes'], row['present'], row['undetermined']) == ('CANCELLED', 0, 0, 2)
        assert self.client.get('/admin/live_sessions', headers=hdr('tok-teacher')).status_code == 403

    def test_non_owner_teacher_cannot_start_end_or_cancel_live_session(self):
        self.db.add(models.Teacher(id=52, first_name='Other synthetic teacher', branch_id=1))
        self.db.get(models.Course, 61).teacher_id = 52
        self.db.commit()
        for route in ('/attendance/61/start_live', '/attendance/71/end_live', '/attendance/71/cancel_live'):
            with self.subTest(route=route):
                response = self.client.post(route, headers=hdr('tok-teacher'))
                assert response.status_code == 403, response.text
        assert self.db.get(models.LiveSession, 71).status == 'LIVE'
        assert self.db.query(models.SessionLog).count() == 0
