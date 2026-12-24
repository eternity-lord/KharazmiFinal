"""Best-effort staff FCM v1 push, only after the in-app notification commits."""
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore

from sqlalchemy import event
from sqlalchemy.orm import sessionmaker

from types import SimpleNamespace

from models import DeviceToken, Notification
from push_service import deliver_push, fcm_provider

logger = logging.getLogger('kharazmi.push')
_PENDING = 'staff_push_notification_ids'
_STAFF = {'admin', 'teacher'}
_capacity = BoundedSemaphore(128)
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix='staff-phone-push')


def _dispatch(factory, notification_id):
    with factory() as db:
        row = db.get(Notification, notification_id)
        if not row or row.recipient_role not in _STAFF or row.is_read or fcm_provider() != 'fcm_v1':
            return
        tokens = db.query(DeviceToken).filter_by(user_id=row.recipient_user_id, role=row.recipient_role).all()
        if not tokens:
            return
        # End the read transaction before crossing the network. Retain the loaded token rows.
        active_tokens = [SimpleNamespace(id=token.id, token=token.token, user_id=token.user_id, role=token.role) for token in tokens]
        db.expunge_all()
        db.rollback()
        data = {'uid': row.recipient_user_id, 'role': row.recipient_role, 'type': row.type, 'notification_id': row.id}
        if row.type == 'message':
            try:
                stored = json.loads(row.data or '{}')
                if isinstance(stored, dict) and type(stored.get('conversation_id')) is int and stored['conversation_id'] > 0:
                    data['conversation_id'] = stored['conversation_id']
            except ValueError:
                pass
        # A token can be re-bound by a login before FCM returns UNREGISTERED. Revalidate
        # the row before the provider cleanup mutates the database.
        class Cleanup:
            def delete(self, snapshot):
                current = db.get(DeviceToken, snapshot.id)
                if current and (current.token, current.user_id, current.role) == (snapshot.token, snapshot.user_id, snapshot.role):
                    db.delete(current)

            def commit(self):
                db.commit()

        deliver_push(Cleanup(), active_tokens, title='خوارزمی', body='اعلان تازه', data=data)


def _enqueue(factory, notification_id):
    if not _capacity.acquire(blocking=False):
        logger.warning('FCM queue full; in-app notification retained')
        return

    def work():
        try:
            _dispatch(factory, notification_id)
        except Exception as exc:
            logger.warning('FCM staff delivery failed: %s', type(exc).__name__)
        finally:
            _capacity.release()

    try:
        _executor.submit(work)
    except RuntimeError:
        _capacity.release()


def install_staff_push(factory, enqueue=_enqueue):
    """Hook only the app's session factory. Unit tests can inject an isolated factory."""
    if not isinstance(factory, sessionmaker):
        logger.info('FCM post-commit hook unavailable on a wrapped session factory')
        return

    @event.listens_for(factory, 'after_flush')
    def capture(db, _context):
        if fcm_provider() != 'fcm_v1':
            return
        rows = {obj.id for obj in db.new if isinstance(obj, Notification) and obj.id is not None
                and obj.recipient_role in _STAFF and not getattr(obj, '_suppress_phone_push', False)}
        if rows:
            db.info.setdefault(_PENDING, set()).update(rows)

    @event.listens_for(factory, 'after_commit')
    def committed(db):
        if db.in_nested_transaction():
            return
        for identifier in sorted(db.info.pop(_PENDING, ())):
            enqueue(factory, identifier)

    @event.listens_for(factory, 'after_rollback')
    def rollback(db):
        # Conservatively drop pending pushes on rollback. The new transaction can requeue them.
        db.info.pop(_PENDING, None)
