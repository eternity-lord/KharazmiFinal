"""Group 07: validate financial input and branch scope on the isolated API."""
import models
from test_roles_installment_notifications_audit import PAST_JALALI, hdr

pytest_plugins = ['test_roles_installment_notifications_audit']


def test_share_edit_is_all_or_nothing_and_zero_is_valid(api):
    admin = hdr('tok_admin')
    old = api.client.get('/config/share', headers=admin)
    old.raise_for_status()
    amounts = {f'count_{i}': 10000 + i for i in range(1, 16)}
    amounts['count_1'] = 0
    for illegal in (-1, 2**63, 'bad amount'):
        response = api.client.post('/config/share/update', headers=admin, json=dict(amounts, count_15=illegal))
        assert response.status_code == 422
        assert api.client.get('/config/share', headers=admin).json() == old.json()
    response = api.client.post('/config/share/update', headers=hdr('tok_secretary'), json=amounts)
    assert response.status_code == 403
    api.client.post('/config/share/update', headers=admin, json=amounts).raise_for_status()
    latest = api.client.get('/config/share', headers=admin).json()
    assert {k: latest[k] for k in amounts} == amounts


def test_rate_is_advisory_and_not_visible_across_branches(api):
    api.db.add(models.Branch(id=2, name='Other branch', active=True))
    api.db.get(models.User, 4).branch_id = 2
    api.db.get(models.Teacher, 2).branch_id = 2
    api.db.commit()
    prices = api.db.query(models.Course.id, models.Course.teacher_session_price).order_by(models.Course.id).all()
    wallet = api.db.query(models.Student.id, models.Student.wallet_balance).order_by(models.Student.id).all()
    admin = hdr('tok_admin')
    row = {'attendees': 3, 'amount_toman': 125000}
    draft = {'branch_id': 1, 'description': 'Advisory group test', 'rows': [row]}
    for rows in ([row, row], [dict(row, attendees=0)], [dict(row, amount_toman=0)]):
        assert api.client.put('/rate_advice', headers=admin, json=dict(draft, rows=rows)).status_code == 422
    assert api.client.put('/rate_advice', headers=admin, json=dict(draft, branch_id=2)).status_code == 403
    assert api.client.put('/rate_advice', headers=hdr('tok_teacher_a'), json=draft).status_code == 403
    saved = api.client.put('/rate_advice', headers=admin, json=draft)
    saved.raise_for_status()
    assert api.client.put('/rate_advice', headers=admin, json=draft).status_code == 409
    assert api.client.get('/rate_advice', headers=hdr('tok_teacher_a')).json()['notice']['rows'] == [row]
    assert api.client.get('/rate_advice', headers=hdr('tok_teacher_b')).json()['notice'] is None
    assert api.db.query(models.Course.id, models.Course.teacher_session_price).order_by(models.Course.id).all() == prices
    assert api.db.query(models.Student.id, models.Student.wallet_balance).order_by(models.Student.id).all() == wallet


def test_overdue_preview_filters_missing_contacts_and_paid_installments_without_sending(api):
    api.db.get(models.Student, 102).parent_mobile = None
    api.db.add_all([
        models.Installment(id=701, enrollment_id=1, due_date=PAST_JALALI, amount=150000),
        models.Installment(id=702, enrollment_id=2, due_date=PAST_JALALI, amount=80000),
        models.Installment(id=703, enrollment_id=1, due_date=PAST_JALALI, amount=90000, is_paid=True),
    ])
    api.db.commit()
    old = api.db.query(models.SmsLog).count()
    r = api.client.get('/dunning/drafts', params={'phone': 'true'}, headers=hdr('tok_admin'))
    r.raise_for_status()
    assert [row['installment_id'] for row in r.json()] == [701]
    assert r.json()[0]['category'] == 'overdue'
    assert api.client.get('/dunning/drafts', headers=hdr('tok_secretary')).status_code == 403
    assert api.db.query(models.SmsLog).count() == old
