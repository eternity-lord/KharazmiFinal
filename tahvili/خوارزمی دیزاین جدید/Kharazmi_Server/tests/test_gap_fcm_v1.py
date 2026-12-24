"""FCM provider requests are mocked; acceptance here is not device delivery."""
from types import SimpleNamespace

import push_service as push


def test_v1_sends_only_account_scoped_data_and_rejects_unregistered(tmp_path, monkeypatch):
    account = tmp_path / 'synthetic-config.json'
    account.write_text('{}')
    monkeypatch.setenv('FCM_SERVICE_ACCOUNT_FILE', str(account))
    monkeypatch.setenv('FCM_PROJECT_ID', 'demo-chat')
    monkeypatch.setenv('FCM_REALM', 'redesign-test')
    calls = []

    class Transport:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, **kw):
            calls.append((url, kw))
            if len(calls) == 1:
                return SimpleNamespace(ok=True, status_code=200, json=lambda: {'name': 'projects/demo-chat/messages/test'})
            return SimpleNamespace(ok=False, status_code=404, json=lambda: {'error': {'details': [{'errorCode': 'UNREGISTERED'}]}})

    monkeypatch.setattr(push, '_v1_session', Transport)
    assert push.fcm_provider() == 'fcm_v1'
    invalidated = []
    db = SimpleNamespace(delete=invalidated.append, commit=lambda: None)
    rows = [SimpleNamespace(token=x) for x in ['stub-a', 'stub-b']]
    result = push.deliver_push(db, rows, title='private title', body='private text', data={
        'type': 'message', 'uid': 7, 'role': 'teacher', 'conversation_id': 18, 'notification_id': 6, 'irrelevant': 'text'})
    assert (result.attempted, result.sent, result.failed) == (2, 1, 1)
    assert invalidated == rows[1:]
    url, request = calls[0]
    assert url == 'https://fcm.googleapis.com/v1/projects/demo-chat/messages:send'
    assert request['json']['message'] == {'token': 'stub-a', 'data': {'type': 'message', 'uid': '7', 'role': 'teacher',
        'conversation_id': '18', 'notification_id': '6', 'realm': 'redesign-test'}, 'android': {'priority': 'HIGH', 'ttl': '300s'}}
    result = push.deliver_push(db, rows, title='private', body='text', data={'type': 'payment'})
    assert result.sent == 0 and len(calls) == 2


def test_unconfigured_v1_and_retired_legacy_default_do_not_send(monkeypatch):
    monkeypatch.delenv('FCM_SERVICE_ACCOUNT_FILE', raising=False)
    monkeypatch.setenv('FCM_SERVER_KEY', 'test-placeholder')
    monkeypatch.delenv('FCM_ENDPOINT', raising=False)
    result = push.deliver_push(None, [SimpleNamespace(token='stub')], title='t', body='b')
    assert result.skipped_reason == 'legacy_fcm_unavailable'
    monkeypatch.setenv('FCM_SERVICE_ACCOUNT_FILE', '/missing/fixture.json')
    assert push.fcm_provider() == 'misconfigured'
    assert not push.fcm_configured()


def test_staff_notification_dispatch_waits_for_commit_and_respects_mute(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from models import Base, Notification
    from services import staff_push_dispatch

    monkeypatch.setattr(staff_push_dispatch, 'fcm_provider', lambda: 'fcm_v1')
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    sent = []
    staff_push_dispatch.install_staff_push(factory, enqueue=lambda _, id_: sent.append(id_))
    with factory() as db:
        row = Notification(recipient_user_id=1, recipient_role='admin', type='missed_session_request')
        muted = Notification(recipient_user_id=1, recipient_role='teacher', type='message')
        muted._suppress_phone_push = True
        student = Notification(recipient_user_id=1, recipient_role='student', type='message')
        db.add_all([row, muted, student])
        db.flush()
        assert not sent
        id_ = row.id
        db.commit()
        assert sent == [id_]
        db.add(Notification(recipient_user_id=1, recipient_role='teacher', type='remittance'))
        db.flush()
        db.rollback()
        assert sent == [id_]
    engine.dispose()
