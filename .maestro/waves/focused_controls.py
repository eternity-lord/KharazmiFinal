"""Exercise just the four requested controls and their actual outcomes."""
import os
from pathlib import Path
import re
from time import sleep

import acceptance as a
from acceptance_helpers import dom, find, predicate, shell, tap

ROOT = Path(os.environ['RUNNER_TEMP'])


def absent(target):
    assert not any(predicate(target)(node) for node in dom()), f'Unexpected UI: {target}'


def persisted(query, expected):
    for _ in range(12):
        actual = a.sql(query)
        if actual == expected:
            return
        sleep(.35)
    raise AssertionError((query, expected, actual))


def classes(search=None):
    a.login('admin')
    a.drawer('#nav_classes')
    find('#etSearchClass')
    if search:
        a.field('#etSearchClass', search)


def bulk_suspend():
    classes('FocusBulk')
    status = 'SELECT id, is_suspended FROM courses WHERE id IN (611,612,613) ORDER BY id'
    before = [(611, 0), (612, 0), (613, 0)]
    assert a.sql(status) == before
    node = find('#tvClassTitle=FocusBulkTwo')
    x1, y1, x2, y2 = a.bounds(node)
    x, y = str((x1+x2)//2), str((y1+y2)//2)
    shell('input', 'swipe', x, y, x, y, '850')
    find('#btnBulkSuspend', enabled=True)
    find('#cbSelectClass', enabled=True)
    for _ in range(7):
        unchecked = next((n for n in dom() if predicate('#cbSelectClass')(n)
                          and n.get('checked') == 'false'), None)
        if unchecked is not None:
            a.press(unchecked)
            break
        swipe_list('#rvClasses')
    else:
        raise AssertionError('Second class checkbox was not reachable')
    tap('#btnBulkSuspend')
    find('تأیید تعلیق گروهی')
    message = find('#message').get('text', '').translate(str.maketrans('۲٢', '22'))
    assert '2 کلاس' in message, message
    tap('#button2')
    assert a.sql(status) == before
    tap('#btnBulkSuspend')
    tap('بله، تعلیق شوند')
    persisted(status, [(611, 0), (612, 1), (613, 1)])
    find('#fabAddClass')
    absent('#btnBulkSuspend')
    verify_request(r'POST /admin/classes/suspend_bulk HTTP/[^" ]+" (\d+)', ['200'])
    # Refresh returns the list to the top; reach the action at the foot of a card.
    activate = '#btnSuspend=فعال کردن'
    for _ in range(7):
        if any(predicate(activate)(node) for node in dom()):
            return a.record(1)
        swipe_list('#rvClasses')
    find(activate, attempts=1)
    return a.record(1)


def add_class():
    classes()
    title = 'FocusClassCreated'
    query = "SELECT teacher_id, teacher_session_price, is_admin_approved FROM courses WHERE title='FocusClassCreated'"
    assert not a.sql(query)
    tap('#fabAddClass')
    find('#etClassTitle')
    a.field('#etClassTitle', title)
    a.scroll_tap('#btnSubmitClass')
    assert not a.sql(query)
    a.scroll_tap('#btnPickClassTeacher', up=False)
    find('#lvClassTeachers')
    tap('FocusTeacher Fixture')
    find('#btnPickClassTeacher=FocusTeacher Fixture')
    a.scroll_find('#etTeacherPrice')
    a.field('#etTeacherPrice', '145000')
    a.scroll_tap('#btnSubmitClass')
    verify_request(r'POST /classes/create\?override=false HTTP/[^" ]+" (\d+)', ['200'])
    persisted(query, [(902, 145000, 0)])
    find('#tvHeaderTitle=راه‌اندازی کلاس: '+title)
    return a.record(2)


def verify_request(pattern, expected):
    for _ in range(12):
        statuses = re.findall(pattern, (ROOT / 'gap-ui-server.log').read_text())
        if statuses == expected:
            return
        sleep(.35)
    raise AssertionError(f'HTTP status sequence for {pattern}: expected {expected}, got {statuses}')


def swipe_list(container):
    left, top, right, bottom = a.bounds(find(container))
    x = str(left + (right-left)*9//10)
    shell('input', 'swipe', x, str(top+(bottom-top)*70//100), x, str(top+(bottom-top)*50//100), '450')


def history_entry():
    target = '#btnEditAttendanceSession'
    for _ in range(9):
        node = next((n for n in dom() if predicate(target)(n)), None)
        if node is not None:
            a.press(node)
            return
        shell('input', 'swipe', '520', '1140', '520', '820', '425')
    tap(target)



def retry_transaction():
    label = 'FocusRetryPayment'
    marker = ROOT / 'focused-transaction-outage'
    receipt = 'SELECT amount, remittance_number, is_deleted FROM transactions WHERE id=661'
    wallet = 'SELECT wallet_institute FROM students WHERE id=621'
    before = (a.sql(receipt), a.sql(wallet))
    assert before[0] == [(70_000, 700661, 0)]
    a.login('admin')
    a.scroll_tap('#menu_remittance_management')
    find('#etTransactionSearch')
    marker.touch()
    try:
        a.field('#etTransactionSearch', label)
        find('#btnTransactionRetry', enabled=True)
        absent('#tvCourseName')
    finally:
        marker.unlink(missing_ok=True)
    tap('#btnTransactionRetry')
    find('#etTransactionSearch='+label)
    assert label in find('#tvCourseName').get('text', '')
    assert '70,000' in find('#tvAmount').get('text', '')
    find('~700661')
    absent('~FocusUnrelatedPayment')
    absent('#btnTransactionRetry')
    verify_request(r'GET /admin/transactions/list\?search=FocusRetryPayment HTTP/[^\" ]+\" (\d+)', ['503', '200'])
    assert (a.sql(receipt), a.sql(wallet)) == before
    return a.record(3)


def retry_history():
    marker = ROOT / 'focused-history-outage'
    sessions = 'SELECT session_code, course_id, attendee_count FROM session_logs ORDER BY id'
    before = a.sql(sessions)
    assert before == [(50571, 611, 1), (50572, 612, 1)]
    shell('input', 'keyevent', 'KEYCODE_WAKEUP')
    shell('wm', 'dismiss-keyguard')
    classes('WAVETEST611')
    tap('#tvClassTitle='+a.COURSE)
    find('#btnOpenClassDashboard')
    history_entry()
    marker.touch()
    try:
        tap('#psSessionReport')
        find('#sessionHistoryRetry', enabled=True)
        absent('#tvHistorySessionCode')
    finally:
        marker.unlink(missing_ok=True)
    tap('#sessionHistoryRetry')
    find('#tvHistorySessionCode=کد جلسه: 50571')
    absent('~50572')
    absent('#sessionHistoryRetry')
    verify_request(r'POST /attendance/get_history HTTP/[^\" ]+\" (\d+)', ['503', '200'])
    assert a.sql(sessions) == before
    return a.record(4)


if __name__ == '__main__':
    bulk = (1, 'Bulk suspend: cancel, then suspend only the two selected classes', bulk_suspend)
    cases = {
        'bulk': [bulk],
        'classes': [bulk,
                    (2, 'Add class: validation, submit, correct persisted teacher and fee', add_class)],
        'retry': [(3, 'Remittance retry: recover the same filter after HTTP 503', retry_transaction)],
        'history': [(4, 'Session history retry: recover the scoped result after HTTP 503', retry_history)],
    }
    for number, label, test in cases[os.environ['APP_TEST_FOCUS_CASE']]:
        a.run(number, label, test)
    raise SystemExit(any(result.startswith('FAIL') for result in a.RESULTS))
