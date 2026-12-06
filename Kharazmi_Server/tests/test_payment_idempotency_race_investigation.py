"""Characterize the existing same-key payment race on disposable SQLite files.

The barrier forces both requests past their initial read-only duplicate check;
this is not a proposed fix and does not change production payment behavior.
"""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, local
from traceback import extract_tb

import pytest
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker
from test_wallet_finance_audit import TODAY_JALALI, make_engine, seed_world

import models
from schemas import FinanceSubmitData
from services import payments


@pytest.mark.xfail(strict=True, reason='concurrent same-key payments must commit once and replay the winner')
@pytest.mark.parametrize('legacy_unique', [False, True], ids=['non-unique', 'legacy-unique'])
def test_observe_simultaneous_same_key_payments(tmp_path, monkeypatch, legacy_unique):
    engine = make_engine(f'sqlite:///{tmp_path / "synthetic.sqlite3"}')
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as db:
        seed_world(db)
        if legacy_unique:
            db.execute(text('CREATE UNIQUE INDEX uq_transactions_idempotency_key ON transactions (idempotency_key)'))
            db.commit()

    barrier = Barrier(2, timeout=20)
    state = local()
    original = payments._replay_idempotent_payment

    def synchronized_check(db, key, data):
        result = original(db, key, data)
        if not getattr(state, 'checked', False):
            state.checked = True
            assert result is None
            barrier.wait()
        return result

    monkeypatch.setattr(payments, '_replay_idempotent_payment', synchronized_check)

    def run_one():
        data = FinanceSubmitData(student_id=101, amount=120, target_wallet='institute',
                                 description='synthetic', payment_method='نقدی', date=TODAY_JALALI,
                                 idempotency_key='synthetic-race-key')
        with sessions() as db:
            try:
                return payments.submit_payment(data, db=db, _='admin', authorization='Bearer wallet-admin-token')
            except Exception as exc:
                db.rollback()
                return (type(exc).__name__, [(frame.name, frame.lineno) for frame in extract_tb(exc.__traceback__) if frame.filename.endswith('payments.py')])

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: run_one(), range(2)))
    with sessions() as db:
        rows = db.query(models.Transaction).filter_by(idempotency_key='synthetic-race-key').count()
        balance = db.get(models.Student, 101).wallet_institute
    engine.dispose()
    print(f'legacy_unique={legacy_unique} rows={rows} balance={balance} results={results}')
    assert rows == 1 and balance == 120
    assert all(isinstance(item, dict) for item in results)
    assert sum(bool(item.get('duplicate')) for item in results) == 1
    assert results[0]['receipt_id'] == results[1]['receipt_id']
