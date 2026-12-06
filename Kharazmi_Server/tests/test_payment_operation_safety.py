"""Required operation-level payment guarantees; all data is synthetic."""
import pytest
from fastapi import HTTPException
from sqlalchemy import event, text
from sqlalchemy.orm import sessionmaker
from test_safe_upgrade_passwords import _seed
from test_startup_versioned_integration import _start
from test_wallet_finance_audit import TODAY_JALALI, make_engine, seed_world

import models
from schemas import FinanceSubmitData
from services import payments


def _data(**changes):
    values = {'student_id': 101, 'amount': 120, 'target_wallet': 'institute', 'description': 'synthetic',
                  'payment_method': 'نقدی', 'date': TODAY_JALALI, 'idempotency_key': 'operation-key'}
    values.update(changes)
    return FinanceSubmitData(**values)


def _pay(db, data):
    return payments.submit_payment(data, db=db, _='admin', authorization='Bearer wallet-admin-token')


@pytest.mark.xfail(strict=True, reason='operation-level split replay not implemented')
@pytest.mark.parametrize('legacy_unique', [False, True])
def test_split_operation_has_two_receipts_and_replays(tmp_path, legacy_unique):
    engine = make_engine(f'sqlite:///{tmp_path / "split.sqlite3"}')
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as db:
        seed_world(db)
        if legacy_unique:
            db.execute(text('CREATE UNIQUE INDEX uq_transactions_idempotency_key ON transactions (idempotency_key)'))
            db.commit()
        first = _pay(db, _data(target_wallet='both'))
        second = _pay(db, _data(target_wallet='both'))
        assert len(first['receipt_ids']) == 2
        assert second['receipt_ids'] == first['receipt_ids'] and second['duplicate'] is True
        assert db.query(models.Transaction).filter_by(type='deposit').count() == 2
        db.refresh(db.get(models.Student, 101))
        assert db.get(models.Student, 101).wallet_balance == 120
        assert db.execute(text('SELECT count(*) FROM payment_operations')).scalar_one() == 1
    engine.dispose()


@pytest.mark.parametrize('changed', [{'amount': 121}, {'student_id': 102}, pytest.param({'payment_method': 'حواله'}, marks=pytest.mark.xfail(strict=True, reason='method mismatch is not checked'))])
def test_incompatible_key_is_rejected(tmp_path, changed):
    engine = make_engine(f'sqlite:///{tmp_path / "conflict.sqlite3"}')
    with sessionmaker(bind=engine, expire_on_commit=False)() as db:
        seed_world(db)
        _pay(db, _data())
        with pytest.raises(HTTPException) as error:
            _pay(db, _data(**changed))
        assert error.value.status_code == 422
        assert db.query(models.Transaction).filter_by(type='deposit').count() == 1
        assert db.get(models.Student, 101).wallet_institute == 120
    engine.dispose()


@pytest.mark.xfail(strict=True, reason='operation reservation and rollback not implemented')
def test_failure_mid_payment_rolls_back_operation_and_financial_state(tmp_path):
    engine = make_engine(f'sqlite:///{tmp_path / "failure.sqlite3"}')
    with sessionmaker(bind=engine, expire_on_commit=False)() as db:
        seed_world(db)
        @event.listens_for(engine, 'before_cursor_execute')
        def fail_after_reservation(conn, cursor, statement, parameters, context, executemany):
            if statement.lstrip().upper().startswith('UPDATE STUDENTS SET'):
                raise RuntimeError('synthetic mid-payment error')
        with pytest.raises(RuntimeError, match='synthetic mid-payment error'):
            _pay(db, _data())
        event.remove(engine, 'before_cursor_execute', fail_after_reservation)
        with engine.connect() as check:
            assert check.execute(text('SELECT count(*) FROM payment_operations')).scalar_one() == 0
            assert check.execute(text("SELECT count(*) FROM transactions WHERE type='deposit'")).scalar_one() == 0
            assert check.execute(text('SELECT wallet_institute FROM students WHERE id=101')).scalar_one() == 0
            assert check.execute(text('SELECT total_paid FROM enrollments WHERE student_id=101')).scalar_one() == 0
    engine.dispose()


@pytest.mark.xfail(strict=True, reason='legacy ambiguous groups are not protected and counted')
def test_legacy_ambiguous_group_is_counted_without_changes(tmp_path):
    db = tmp_path / 'legacy.sqlite3'
    _seed(db)
    with __import__('sqlite3').connect(db) as conn:
        conn.execute("INSERT INTO transactions (id,idempotency_key,student_id,amount,type,is_deleted) VALUES (100,'ambiguous',1,50,'deposit',0)")
        conn.execute("INSERT INTO transactions (id,idempotency_key,student_id,amount,type,is_deleted) VALUES (101,'ambiguous',1,50,'deposit',0)")
        before = conn.execute('SELECT * FROM transactions ORDER BY id').fetchall()
    result = _start(db)
    assert result.returncode == 0
    assert 'startup legacy_ambiguous_payment_groups=1' in result.stdout.lower()
    with __import__('sqlite3').connect(db) as conn:
        assert conn.execute('SELECT * FROM transactions ORDER BY id').fetchall() == before
        assert conn.execute('SELECT count(*) FROM payment_operations').fetchone() == (0,)
