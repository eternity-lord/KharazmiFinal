"""Check the archive against the actual server and seeded auth/finance fixtures."""

ROUTE_IDS = [
    'GET /admin/people_archive/legacy_finance/cases',
    'POST /admin/people_archive/legacy_finance/{enrollment_id}/apply',
    'GET /admin/people_archive/{kind}',
    'POST /admin/people_archive/{kind}/{person_id}/restore',
    'POST /admin/people_archive/{kind}/{person_id}/purge',
]


def test_people_archive_real_auth_and_existing_finance(client, auth_headers, db):
    import models

    student = db.get(models.Student, 1)
    code = student.student_code or 0
    balance = (student.wallet_teacher, student.wallet_institute, student.wallet_balance)
    student.is_deleted = True
    db.commit()
    path = '/admin/people_archive/students'
    assert client.get(path).status_code == 401
    assert client.get(path, headers=auth_headers['teacher']).status_code == 403
    headers = auth_headers['admin']
    listing = client.get(path, headers=headers)
    assert listing.status_code == 200, listing.text
    assert next(item for item in listing.json()['items'] if item['id'] == 1)['can_purge'] is False
    purge = client.post(f'{path}/1/purge', headers=headers, json={'expected_code': code, 'confirmation': 'permanent_delete'})
    assert purge.status_code == 409, purge.text
    restore = client.post(f'{path}/1/restore', headers=headers, json={'expected_code': code})
    assert restore.status_code == 200, restore.text
    db.expire_all()
    assert not student.is_deleted
    assert (student.wallet_teacher, student.wallet_institute, student.wallet_balance) == balance


def test_legacy_finance_is_admin_only_and_empty_without_legacy_case(client, auth_headers):
    path = '/admin/people_archive/legacy_finance'
    assert client.get(f'{path}/cases').status_code == 401
    assert client.get(f'{path}/cases', headers=auth_headers['teacher']).status_code == 403
    assert client.get(f'{path}/cases', headers=auth_headers['admin']).status_code == 200
    assert client.post(f'{path}/1/apply', headers=auth_headers['admin'], json={}).status_code == 422
