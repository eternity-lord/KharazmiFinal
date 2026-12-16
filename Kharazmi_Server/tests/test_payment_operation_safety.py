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


@pytest.mark.parametrize('changed', [{'amount': 121}, {'student_id': 102}, {'payment_method': 'حواله'}])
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


def test_legacy_numbering_skips_duplicate_keys_and_numbers_unambiguous_once(tmp_path):
    import sqlite3

    db = tmp_path / 'numbering.sqlite3'
    _seed(db)
    with sqlite3.connect(db) as conn:
        for ident, key in [(1, 'dup'), (2, 'dup'), (3, 'single')]:
            conn.execute("INSERT INTO transactions (id,idempotency_key,student_id,amount,type,target_wallet,is_deleted) VALUES (?,?,1,50,'deposit','institute',0)", (ident, key))
        before = conn.execute('SELECT * FROM transactions WHERE id IN (1,2) ORDER BY id').fetchall()
    first = _start(db)
    assert first.returncode == 0
    assert 'skipped ambiguous rows: 2' in first.stdout.lower()
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT * FROM transactions WHERE id IN (1,2) ORDER BY id').fetchall() == before
        number = conn.execute('SELECT remittance_number FROM transactions WHERE id=3').fetchone()[0]
        assert number is not None
        versions = conn.execute('SELECT * FROM schema_version ORDER BY version').fetchall()
    second = _start(db)
    assert second.returncode == 0
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT * FROM transactions WHERE id IN (1,2) ORDER BY id').fetchall() == before
        assert conn.execute('SELECT remittance_number FROM transactions WHERE id=3').fetchone()[0] == number
        assert conn.execute('SELECT * FROM schema_version ORDER BY version').fetchall() == versions


def test_split_legacy_index_links_both_receipts_to_operation(tmp_path):
    engine = make_engine(f'sqlite:///{tmp_path / "links.sqlite3"}')
    with sessionmaker(bind=engine, expire_on_commit=False)() as db:
        seed_world(db)
        db.execute(text('CREATE UNIQUE INDEX uq_transactions_idempotency_key ON transactions (idempotency_key)'))
        db.commit()
        result = _pay(db, _data(target_wallet='both'))
        links = db.execute(text('SELECT transaction_id FROM payment_operation_receipts ORDER BY transaction_id')).scalars().all()
        assert links == sorted(result['receipt_ids'])
        keys = db.query(models.Transaction.idempotency_key).filter(models.Transaction.id.in_(links)).order_by(models.Transaction.id).all()
        assert keys == [('operation-key',), (None,)]
    engine.dispose()


def test_ambiguous_wallet_destination_is_not_numbered(tmp_path):
    import sqlite3

    db = tmp_path / 'unclear-wallet.sqlite3'
    _seed(db)
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO transactions (id,idempotency_key,student_id,amount,type,target_wallet,is_deleted) VALUES (1,'one',1,50,'deposit',NULL,0)")
        before = conn.execute('SELECT * FROM transactions WHERE id=1').fetchone()
    result = _start(db)
    assert result.returncode == 0
    assert 'skipped ambiguous rows: 1' in result.stdout.lower()
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT * FROM transactions WHERE id=1').fetchone() == before


def test_legacy_ambiguous_replay_is_rejected_without_changes(tmp_path):
    engine = make_engine(f'sqlite:///{tmp_path / "ambiguous-replay.sqlite3"}')
    with sessionmaker(bind=engine, expire_on_commit=False)() as db:
        seed_world(db)
        db.add_all([models.Transaction(student_id=101, amount=60, type='deposit', idempotency_key='operation-key', payment_method='نقدی'),
                    models.Transaction(student_id=101, amount=60, type='deposit', idempotency_key='operation-key', payment_method='نقدی')])
        db.commit()
        with pytest.raises(HTTPException) as error:
            _pay(db, _data())
        assert error.value.status_code == 409
        assert db.query(models.Transaction).filter_by(idempotency_key='operation-key').count() == 2
        assert db.execute(text('SELECT count(*) FROM payment_operations')).scalar_one() == 0
    engine.dispose()


@pytest.mark.parametrize('legacy_unique', [False, True])
def test_concurrent_split_payment_commits_one_operation(tmp_path, monkeypatch, legacy_unique):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, local

    engine = make_engine(f'sqlite:///{tmp_path / "race-split.sqlite3"}')
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as db:
        seed_world(db)
        if legacy_unique:
            db.execute(text('CREATE UNIQUE INDEX uq_transactions_idempotency_key ON transactions (idempotency_key)'))
            db.commit()
    barrier = Barrier(2, timeout=20)
    state = local()
    original = payments._replay_idempotent_payment

    def synchronize(db, key, data):
        result = original(db, key, data)
        if not getattr(state, 'checked', False):
            state.checked = True
            assert result is None
            barrier.wait()
        return result

    monkeypatch.setattr(payments, '_replay_idempotent_payment', synchronize)
    def run_one(_):
        with sessions() as db:
            return _pay(db, _data(target_wallet='both'))
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(run_one, range(2)))
    assert results[0]['receipt_ids'] == results[1]['receipt_ids']
    assert sum(bool(result.get('duplicate')) for result in results) == 1
    with sessions() as db:
        assert db.query(models.Transaction).filter_by(type='deposit').count() == 2
        assert db.execute(text('SELECT count(*) FROM payment_operations')).scalar_one() == 1
        assert db.execute(text('SELECT count(*) FROM payment_operation_receipts')).scalar_one() == 2
        assert db.get(models.Student, 101).wallet_balance == 120
        assert db.query(models.Enrollment).filter_by(student_id=101).one().total_paid == 120
    engine.dispose()


def test_operation_migration_failure_restores_and_blocks(tmp_path):
    import sqlite3
    import subprocess
    import sys

    from test_safe_upgrade_passwords import SERVER, _environment

    db = tmp_path / 'fail-operation-migration.sqlite3'
    _seed(db)
    with sqlite3.connect(db) as conn:
        conn.execute('DROP TABLE payment_operation_receipts')
        conn.execute('DROP TABLE payment_operations')
    script = '''
import models
from sqlalchemy import event
@event.listens_for(models.engine, 'before_cursor_execute')
def fail(conn, cursor, statement, parameters, context, executemany):
    if 'CREATE TABLE payment_operation_receipts' in statement:
        raise RuntimeError('synthetic operation migration failure')
import main
'''
    result = subprocess.run([sys.executable, '-c', script], cwd=SERVER, env=_environment(db),
                            capture_output=True, text=True, timeout=60)
    assert result.returncode != 0
    assert 'synthetic operation migration failure' not in result.stdout + result.stderr
    backups = list((tmp_path / 'backups').glob('*.sqlite3'))
    assert len(backups) == 1 and str(backups[0]) in result.stdout
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM sqlite_master WHERE name IN ('payment_operations','payment_operation_receipts','schema_version')").fetchone() == (0,)
        assert conn.execute('PRAGMA integrity_check').fetchone() == ('ok',)


def test_unrelated_integrity_error_is_not_replayed(tmp_path):
    from sqlalchemy.exc import IntegrityError

    engine = make_engine(f'sqlite:///{tmp_path / "unrelated.sqlite3"}')
    with sessionmaker(bind=engine, expire_on_commit=False)() as db:
        seed_world(db)
        @event.listens_for(engine, 'before_cursor_execute')
        def fail_receipt(conn, cursor, statement, parameters, context, executemany):
            if statement.lstrip().upper().startswith('INSERT INTO TRANSACTIONS'):
                raise IntegrityError('synthetic insert', (), RuntimeError('unrelated constraint'))
        with pytest.raises(IntegrityError):
            _pay(db, _data())
        event.remove(engine, 'before_cursor_execute', fail_receipt)
        with engine.connect() as check:
            assert check.execute(text('SELECT count(*) FROM payment_operations')).scalar_one() == 0
            assert check.execute(text("SELECT count(*) FROM transactions WHERE type='deposit'")).scalar_one() == 0
            assert check.execute(text('SELECT wallet_institute FROM students WHERE id=101')).scalar_one() == 0
    engine.dispose()


def test_failure_after_installment_update_rolls_back_everything(tmp_path):
    engine = make_engine(f'sqlite:///{tmp_path / "installment-rollback.sqlite3"}')
    with sessionmaker(bind=engine, expire_on_commit=False)() as db:
        world = seed_world(db)
        db.add(models.Installment(enrollment_id=world.enrollment.id, amount=120, paid_amount=0,
                                  due_date='1400/01/01', is_paid=False))
        db.commit()
        @event.listens_for(engine, 'before_cursor_execute')
        def fail_finalization(conn, cursor, statement, parameters, context, executemany):
            if statement.lstrip().upper().startswith('UPDATE PAYMENT_OPERATIONS SET'):
                raise RuntimeError('synthetic late failure')
        with pytest.raises(RuntimeError, match='synthetic late failure'):
            _pay(db, _data())
        event.remove(engine, 'before_cursor_execute', fail_finalization)
        with engine.connect() as check:
            assert check.execute(text('SELECT count(*) FROM payment_operations')).scalar_one() == 0
            assert check.execute(text('SELECT count(*) FROM payment_operation_receipts')).scalar_one() == 0
            assert check.execute(text('SELECT count(*) FROM transaction_installment_allocations')).scalar_one() == 0
            assert check.execute(text("SELECT count(*) FROM transactions WHERE type='deposit'")).scalar_one() == 0
            assert check.execute(text('SELECT paid_amount,is_paid FROM installments')).one() == (0, 0)
            assert check.execute(text('SELECT total_paid FROM enrollments WHERE student_id=101')).scalar_one() == 0
            assert check.execute(text('SELECT wallet_institute FROM students WHERE id=101')).scalar_one() == 0
    engine.dispose()



def test_split_invoice_total_posts_explicit_shares_only_once(tmp_path):
    engine = make_engine(f'sqlite:///{tmp_path / "invoice_split.sqlite3"}')
    with sessionmaker(bind=engine, expire_on_commit=False)() as db:
        seed_world(db)
        data = _data(target_wallet='both', amount=450_000, amount_teacher=350_000, amount_institute=100_000)
        result = _pay(db, data)
        retry = _pay(db, data)
        assert retry['duplicate'] and retry['receipt_ids'] == result['receipt_ids']
        receipts = db.query(models.Transaction).filter_by(type='deposit').all()
        assert {row.target_wallet: row.amount for row in receipts} == {'teacher': 350_000, 'institute': 100_000}
        student = db.get(models.Student, 101)
        db.refresh(student)
        assert (student.wallet_teacher, student.wallet_institute, student.wallet_balance) == (350_000, 100_000, 450_000)
    engine.dispose()
