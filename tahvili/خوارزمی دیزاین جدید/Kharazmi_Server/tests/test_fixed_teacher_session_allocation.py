"""Use only synthetic roster IDs; allocation must never touch a wallet."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from financial_calculations import allocate_fixed_teacher_session, compute_session_shares, round_session_share


@pytest.fixture(autouse=True)
def rounded_deployment(monkeypatch):
    monkeypatch.setenv('KHARAZMI_SESSION_ROUNDING', 'nearest_1000')


def test_fixed_amount_is_split_over_present_and_only_selected_absences():
    assert allocate_fixed_teacher_session(600_000, [1, 2, 3], [4, 5], []) == {1: 200_000, 2: 200_000, 3: 200_000}
    assert allocate_fixed_teacher_session(600_000, [1, 2, 3], [4, 5], [5]) == {1: 150_000, 2: 150_000, 3: 150_000, 5: 150_000}


@pytest.mark.parametrize('amount, rounded', [(0, 0), (499, 0), (500, 1000),
                                               (66_499, 66_000), (66_500, 67_000),
                                               (233_334, 233_000), (66_667, 67_000),
                                               (216_500, 217_000)])
def test_hundreds_digit_rounds_half_up(amount, rounded):
    assert round_session_share(amount) == rounded


def test_fixed_amount_rounds_for_each_student_and_is_stable_on_retry():
    allocation = allocate_fixed_teacher_session(200_000, [3, 1], [2], [2])
    assert allocation == {1: 67_000, 2: 67_000, 3: 67_000}
    assert allocate_fixed_teacher_session(199_499, [1, 3], [2], [2]) == dict.fromkeys([1, 2, 3], 66_000)
    assert allocate_fixed_teacher_session(199_500, [1, 3], [2], [2]) == allocation


def test_quote_sums_rounded_teacher_and_institute_shares():
    course = SimpleNamespace(grade_level='پنجم', rule_prepay_teacher=False, rule_prepay_institute=False,
                             teacher_session_price=0)
    db = MagicMock()
    db.query.return_value.first.return_value = SimpleNamespace(count_3=200_000)
    quote = compute_session_shares(db, course, 3, 1, fixed_teacher_total=700_000,
                                   present_ids=[1, 2, 3], absent_ids=[4], selected_absence_ids=[])
    assert quote['teacher_share_distribution'] == [233_000] * 3
    assert quote['institute_share_distribution'] == [67_000] * 3
    assert (quote['T_total'], quote['I_total']) == (699_000, 201_000)
    assert (quote['penalty_teacher_total'], quote['penalty_institute_total']) == (0, 67_000)
    assert quote['total_cost_per_student'] == 300_000


def test_prepayment_and_all_absent_respect_selected_students_and_wallets():
    course = SimpleNamespace(grade_level='پنجم', rule_prepay_teacher=False, rule_prepay_institute=True,
                             teacher_session_price=0)
    db = MagicMock()
    quote = compute_session_shares(db, course, 0, 3, fixed_teacher_total=200_000,
                                   present_ids=[], absent_ids=[1, 2, 3], selected_absence_ids=[1, 2, 3])
    assert quote['fixed_teacher_by_student'] == dict.fromkeys([1, 2, 3], 67_000)
    assert quote['T_total'] == 201_000
    assert quote['I_total'] == quote['penalty_teacher_total'] == quote['penalty_institute_total'] == 0
    course.rule_prepay_teacher = True
    quote = compute_session_shares(db, course, 0, 3, fixed_teacher_total=200_000,
                                   present_ids=[], absent_ids=[1, 2, 3], selected_absence_ids=[1, 2, 3])
    assert quote['T_total'] == 0
    db.query.assert_not_called()


def test_fixed_amount_with_all_absent_never_charges_without_a_selection():
    assert allocate_fixed_teacher_session(600_000, [], [1, 2], []) == {}
    assert allocate_fixed_teacher_session(600_000, [], [1, 2], [1, 2]) == {1: 300_000, 2: 300_000}


@pytest.mark.parametrize('amount,present,absent,selected', [
    (-1, [1], [], []), (100, [1, 1], [], []), (100, [1], [1], []),
    (100, [1], [2, 2], []), (100, [1], [2], [2, 2]),
    (100, [1], [2], [1]), (100, [1], [2], [3]),
])
def test_fixed_amount_rejects_inconsistent_rosters(amount, present, absent, selected):
    with pytest.raises(ValueError):
        allocate_fixed_teacher_session(amount, present, absent, selected)
