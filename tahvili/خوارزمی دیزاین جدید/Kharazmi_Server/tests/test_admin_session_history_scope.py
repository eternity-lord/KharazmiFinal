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
