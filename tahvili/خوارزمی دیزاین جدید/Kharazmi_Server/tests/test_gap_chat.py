"""Staff conversations, membership, state, and retries on a temporary store."""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import models as m
from dependencies import get_db
from routers import auth, messages


def hdr(i):
    return {'Authorization': f'Bearer gap-fixture-{i}'}


@pytest.fixture
def world():
    engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
    m.Base.metadata.create_all(engine)
    with Session(engine) as db:
        for id_, role, branch, teacher_id in [(1, 'admin', 1, None), (2, 'admin', 2, None),
                (3, 'teacher', 1, 11), (11, 'teacher', 2, 12), (5, 'student', 1, None), (6, 'secretary', 1, None),
                (7, 'admin', None, None), (8, 'teacher', 1, 13)]:
            username = f'091200000{teacher_id}' if teacher_id else f'actor-{id_}'
            db.add(m.User(id=id_, role=role, sub_role=role, branch_id=branch, username=username, full_name=f'Account {id_}'))
            db.add(m.UserSession(user_id=id_, sub_role=role, teacher_id=teacher_id, token=f'gap-fixture-{id_}'))
        for id_, b, suspended in [(11, 1, False), (12, 2, False), (13, 1, False), (14, 1, True)]:
            db.add(m.Teacher(id=id_, branch_id=b, is_approved=True, is_suspended=suspended, first_name=f'Teacher {id_}',
                             mobile=f'091200000{id_}'))
        db.commit()
        app = FastAPI()
        app.include_router(auth.router)
        app.include_router(messages.router)
        app.dependency_overrides[get_db] = lambda: db
        with TestClient(app) as client:
            yield client, db
    engine.dispose()


def create(client, as_user, mode, pairs, title=None):
    return client.post('/messages/conversations/create', headers=hdr(as_user), json={
        'type': mode, 'title': title, 'participant_ids': [p[1] for p in pairs], 'participant_roles': [p[0] for p in pairs]})


def test_staff_directory_and_group_scope_do_not_leak_cross_branch_or_phone(world):
    client, db = world
    assert client.get('/messages/contacts').status_code == 401
    assert client.get('/messages/contacts', headers=hdr(6)).status_code == 403
    assert client.get('/messages/contacts', headers=hdr(3)).json() == [
        {'id': 1, 'role': 'admin', 'name': 'Account 1'}, {'id': 7, 'role': 'admin', 'name': 'Account 7'}]
    assert [(i['role'], i['id']) for i in client.get('/messages/contacts', headers=hdr(1)).json()] == [
        ('admin', 7), ('teacher', 11), ('teacher', 13)]
    assert create(client, 3, 'private', [('admin', 2)]).status_code == 403
    assert create(client, 1, 'private', [('teacher', 12)]).status_code == 403
    assert create(client, 1, 'private', [('teacher', 14)]).status_code == 403
    assert create(client, 3, 'group', [('admin', 1), ('admin', 7)], 'محدود').status_code == 403
    assert create(client, 1, 'group', [('teacher', 11), ('teacher', 11)], 'تکراری').status_code == 422
    assert db.query(m.Conversation).count() == 0
    result = create(client, 1, 'group', [('teacher', 11), ('teacher', 13)], 'همکاران')
    assert result.status_code == 200, result.text
    assert {p.user_id for p in db.query(m.ConversationParticipant)} == {1, 11, 13}


def test_support_private_chat_is_listed_and_reused_without_creating_messages_or_notices(world):
    client, db = world
    contacts = client.get('/messages/contacts', headers=hdr(3))
    assert contacts.status_code == 200
    assert [row['id'] for row in contacts.json() if row['role'] == 'admin'] == [1, 7]
    assert db.query(m.Conversation).count() == 0

    first = create(client, 3, 'private', [('admin', 1)])
    assert first.status_code == 200
    chat = first.json()['conversation_id']
    repeated = create(client, 3, 'private', [('admin', 1)])
    assert repeated.status_code == 200 and repeated.json()['conversation_id'] == chat
    inbox = client.get('/messages/conversations?gap=true', headers=hdr(3)).json()
    assert [(row['id'], row['type']) for row in inbox] == [(chat, 'private')]
    assert client.get(f'/messages/conversations/{chat}/history?gap=true', headers=hdr(3)).json() == []
    assert db.query(m.Conversation).count() == 1
    assert {(row.role, row.user_id) for row in db.query(m.ConversationParticipant)} == {('admin', 1), ('teacher', 11)}
    assert db.query(m.Message).count() == db.query(m.Notification).count() == 0


def test_membership_no_id_alias_scoped_reply_idempotency_and_personal_state(world, monkeypatch):
    client, db = world
    sent = []
    from dependencies import NotificationService
    save = NotificationService.send_notification
    def spy(**kw):
        sent.append(kw['notify_push'])
        return save(**kw)
    monkeypatch.setattr(NotificationService, 'send_notification', spy)
    direct = create(client, 3, 'private', [('admin', 1)]).json()['conversation_id']
    assert create(client, 1, 'private', [('teacher', 11)]).json()['conversation_id'] == direct
    other = create(client, 1, 'private', [('teacher', 13)]).json()['conversation_id']
    path = f'/messages/conversations/{direct}'
    assert client.get(path + '/history', headers=hdr(11)).status_code == 403
    assert client.get('/messages/conversations?gap=true', headers=hdr(11)).json() == []
    assert client.post(path + '/state', headers=hdr(11), json={'muted': True}).status_code == 403
    assert client.post(path + '/state', headers=hdr(3), json={'muted': True}).json()['muted'] is True
    payload = {'body': 'پیام آزمایشی', 'client_id': 'aaaa-test-retry-01'}
    for _ in range(2):
        assert client.post(path + '/send', headers=hdr(1), json=payload).status_code == 200
    assert sent == [False]
    assert db.query(m.Message).count() == 1
    notice = db.query(m.Notification).one()
    assert json.loads(notice.data) == {'conversation_id': direct}
    assert payload['body'] not in notice.body
    assert client.post(path + '/send', headers=hdr(1), json={**payload, 'body': 'دیگر'}).status_code == 409
    inbox = client.get('/messages/conversations?gap=true', headers=hdr(3)).json()[0]
    assert inbox['unread_count'] == 1 and inbox['is_muted'] is True
    first = client.get(path + '/history?gap=true', headers=hdr(3)).json()[0]
    assert first['is_self'] is False and first['sender_name'] == 'Account 1'
    assert client.post(path + '/state', headers=hdr(3), json={'read_through': first['id']}).status_code == 200
    inbox = client.get('/messages/conversations?gap=true', headers=hdr(3)).json()[0]
    assert inbox['unread_count'] == 0 and inbox['is_muted'] is True
    assert client.post(f'/messages/conversations/{other}/send', headers=hdr(1),
                       json={'body': 'نامربوط', 'reply_to_id': first['id']}).status_code == 422
    assert client.post(path + '/send', headers=hdr(3), json={
        'body': 'جواب', 'client_id': 'another-test-reply', 'reply_to_id': first['id']}).status_code == 200
    reply = client.get(path + '/history?gap=true', headers=hdr(3)).json()[-1]
    assert reply['reply_preview'] == payload['body'] and reply['is_self'] is True
    assert client.get('/notifications?gap=true', headers=hdr(3)).json()[0]['conversation_id'] == direct
    assert sent == [False, True]


def test_generic_notices_do_not_collapse_distinct_messages_or_threads(world):
    client, db = world
    direct = create(client, 1, 'private', [('teacher', 11)]).json()['conversation_id']
    group = create(client, 1, 'group', [('teacher', 11), ('teacher', 13)], 'Staff').json()['conversation_id']
    for chat, key in [(direct, 'distinct-message-a'), (group, 'distinct-message-b'), (group, 'distinct-message-c')]:
        request = {'body': 'fixture message', 'client_id': key}
        for _ in range(2):
            res = client.post(f'/messages/conversations/{chat}/send', headers=hdr(1), json=request)
            assert res.status_code == 200, res.text
    notices = client.get('/notifications?gap=true', headers=hdr(3)).json()
    assert sorted(n['conversation_id'] for n in notices) == sorted([direct, group, group])
    assert all('fixture message' not in n['body'] for n in notices)


def test_attachment_is_conversation_private_and_repeated_upload_is_not_duplicated(world, monkeypatch, tmp_path):
    client, db = world
    monkeypatch.setenv('KHARAZMI_UPLOAD_ROOT', str(tmp_path))
    direct = create(client, 3, 'private', [('admin', 1)]).json()['conversation_id']
    path = f'/messages/conversations/{direct}/attachment'
    pdf = b'%PDF-1.7\nexample only'
    files = {'file': ('sheet.pdf', pdf, 'application/pdf')}
    data = {'client_id': 'fixture-upload-token-1'}
    assert client.post(path, headers=hdr(11), files=files, data=data).status_code == 403
    assert client.post(path, headers=hdr(1), files={'file': ('sheet.pdf', b'not PDF', 'application/pdf')}, data=data).status_code == 415
    assert client.post(path, headers=hdr(1), files=files, data=data).status_code == 200
    assert client.post(path, headers=hdr(1), files=files, data=data).status_code == 200
    row = db.query(m.Message).one()
    assert row.body == 'sheet.pdf' and len(list((tmp_path / 'gap-private').iterdir())) == 1
    download = f'/messages/{row.id}/attachment'
    assert client.get(download, headers=hdr(11)).status_code == 404
    res = client.get(download, headers=hdr(3))
    assert res.content == pdf and res.headers['cache-control'] == 'private, no-store'
    assert client.delete(f'/messages/{row.id}', headers=hdr(1)).status_code == 200
    assert client.get(download, headers=hdr(3)).status_code == 404
