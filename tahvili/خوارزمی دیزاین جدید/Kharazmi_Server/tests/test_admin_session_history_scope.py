"""Admin history, export, and reopen respect the actor's branch."""
from io import BytesIO

from openpyxl import load_workbook

import models
from test_group1_blockers import Group1World, hdr


class TestAdminSessionHistoryScope(Group1World):
    def setUp(self):
        super().setUp()
        self.db.add(models.Branch(id=2, name='Second test branch', active=True))
        self.db.add_all([
            models.Course(id=61, title='Local session', teacher_id=51, branch_id=1),
            models.Course(id=62, title='Other branch session', teacher_id=51, branch_id=2),
            models.Course(id=63, title='Archived course session', teacher_id=51, branch_id=1,
                          is_deleted=True),
        ])
        self.db.flush()
        self.db.add_all(models.SessionLog(id=key, course_id=key - 10, date='1405/06/02', status='Finished')
                        for key in (71, 72, 73))
        self.db.commit()

    def test_list_and_export_do_not_cross_branch_or_show_archived_course(self):
        url = '/admin/session_history'
        headers = hdr('tok-admin')
        response = self.client.get(url, headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()['count'] == 1
        assert [row['id'] for row in response.json()['items']] == [71]
        assert self.client.get(url, headers=headers, params={'course_id': 62}).json()['items'] == []
        exported = self.client.get(url, headers=headers, params={'export': 'true'})
        assert exported.status_code == 200, exported.text
        with BytesIO(exported.content) as data:
            workbook = load_workbook(data, read_only=True)
            try:
                rows = list(workbook.active.values)
                assert [row[0] for row in rows[1:]] == [71]
            finally:
                workbook.close()

    def test_reopen_respects_role_branch_and_archive(self):
        def reopen(key, token):
            return self.client.post(f'/admin/session_history/{key}/reopen', headers=hdr(token),
                                    params={'reason': 'Synthetic correction'})

        assert self.client.get('/admin/session_history', headers=hdr('tok-sec')).status_code == 403
        assert reopen(71, 'tok-sec').status_code == 403
        assert reopen(72, 'tok-admin').status_code == 404
        assert reopen(73, 'tok-admin').status_code == 404
        self.db.expire_all()
        assert self.db.get(models.SessionLog, 72).status == 'Finished'
        assert self.db.get(models.SessionLog, 73).status == 'Finished'
        assert reopen(71, 'tok-admin').status_code == 200
        self.db.expire_all()
        assert self.db.get(models.SessionLog, 71).status == 'Reopened'

    def test_each_filter_and_workbook_match_the_visible_list(self):
        self.db.add(models.Teacher(id=52, first_name='Second', mobile='09120000152', branch_id=1))
        self.db.flush()
        self.db.add(models.Course(id=64, title='Second local class', teacher_id=52, branch_id=1))
        self.db.flush()
        self.db.add_all([
            models.SessionLog(id=74, course_id=61, date='1405/06/03', status='Modified', time='09:00', start_time='09:05'),
            models.SessionLog(id=75, course_id=64, date='1405/06/04', status='Finished', time='10:00'),
        ])
        self.db.commit()
        url = '/admin/session_history'
        headers = hdr('tok-admin')
        for filters, expected in [
            ({'date_from': '1405/06/03'}, {74,75}),
            ({'date_to': '1405/06/03'}, {71,74}),
            ({'teacher_id': 51}, {71,74}),
            ({'course_id': 64}, {75}),
            ({'status': 'Modified'}, {74}),
            ({'flag': 'started_late'}, {74}),
            ({'search': 'Second local'}, {75}),
            ({'status': 'Finished', 'flag': 'started_late'}, set()),
        ]:
            response = self.client.get(url, headers=headers, params=filters)
            response.raise_for_status()
            assert response.json()['count'] == len(expected), filters
            assert {item['id'] for item in response.json()['items']} == expected, filters
            file = self.client.get(url, headers=headers, params={**filters, 'export': 'true'})
            file.raise_for_status()
            with BytesIO(file.content) as data:
                workbook = load_workbook(data, read_only=True)
                try:
                    rows = list(workbook['session_history'].values)
                    assert {row[0] for row in rows[1:]} == expected, filters
                finally:
                    workbook.close()
