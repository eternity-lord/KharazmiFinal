"""Use only synthetic roster IDs; allocation must never touch a wallet."""
import pytest

from financial_calculations import allocate_fixed_teacher_session


def test_fixed_amount_is_split_over_present_and_only_selected_absences():
    assert allocate_fixed_teacher_session(600_000, [1, 2, 3], [4, 5], []) == {1: 200_000, 2: 200_000, 3: 200_000}
    assert allocate_fixed_teacher_session(600_000, [1, 2, 3], [4, 5], [5]) == {1: 150_000, 2: 150_000, 3: 150_000, 5: 150_000}


def test_fixed_amount_rounds_to_whole_toman_and_is_stable_on_retry():
    allocation = allocate_fixed_teacher_session(10, [3, 1], [2], [2], 'fixed-fixture')
    assert sum(allocation.values()) == 10
    assert sorted(allocation.values()) == [3, 3, 4]
    assert allocation == allocate_fixed_teacher_session(10, [1, 3], [2], [2], 'fixed-fixture')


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
