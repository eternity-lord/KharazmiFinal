"""Isolated attendance and session-management journeys on the Android emulator."""
import re
import time

from acceptance_helpers import back, dom, find, predicate, shell, tap


def cases(a):
    base_code = 'WAVETEST611'
    status_sql = 'SELECT status FROM attendances WHERE session_id=673 AND student_id=621 AND is_deleted=0'

    def persisted(query, expected):
        for _ in range(30):
            result = a.sql(query)
            if result == expected:
                return
            time.sleep(.4)
        raise AssertionError(f'{query}: expected {expected!r}, found {result!r}')

    def absent(selector):
        assert not any(predicate(selector)(node) for node in dom()), f'Unexpected {selector}'

    def past():
        a.root()
        a.scroll_tap('#menu_12_sessions')
        find('#psQuery')

    def search(value, replace=False):
        a.field('#psQuery', value, replace=replace)
        tap('#psSearch')

    def class_action(target):
        find('#btnOpenClassDashboard')
        # The summary above the buttons is filled asynchronously. Use overlapping
        # scroll windows rather than jumping past the attendance controls.
        for _ in range(9):
            if any(predicate(target)(node) for node in dom()):
                tap(target)
                return
            shell('input', 'swipe', '520', '1140', '520', '820', '425')
        tap(target)

    def class_detail():
        a.drawer('#nav_classes')
        a.field('#etSearchClass', base_code)
        tap('#tvClassTitle='+a.COURSE)
        find('#btnOpenClassDashboard')

    def open_editor(code):
        find('~جلسهٔ '+str(code))
        a.scroll_tap('@اصلاح حضور و غیاب — جلسهٔ '+str(code), '#psScroll')
        find('#tvPageTitle')
        find('#btnFinishSession', enabled=True)

    def today():
        a.login('admin')
        a.scroll_tap('#menu_today_attendance')
        date = a.sql('SELECT date FROM session_logs WHERE id=673')[0][0]
        find('#todayAttendanceDate=تاریخ جلسه‌ها: '+date)
        find('#todayAttendanceClassTitle=Screen05Today')
        absent('#todayAttendanceClassTitle='+a.COURSE)
        tap('#todayAttendanceRefresh')
        find('#todayAttendanceClassTitle=Screen05Today')
        png = a.record(1)
        tap('#todayAttendanceClassTitle=Screen05Today')
        find('~100612')
        class_action('#btnEditAttendanceSession')
        open_editor(50573)
        assert find('#rbPresent').get('checked') == 'true'
        tap('#rbAbsent')
        tap('#btnFinishSession')
        find('تأیید اصلاح حضور و غیاب')
        tap('#button2')
        persisted(status_sql, [('Present',)])
        tap('#btnFinishSession')
        tap('#button1')
        persisted(status_sql, [('Absent',)])
        persisted('SELECT attendee_count FROM session_logs WHERE id=673', [(0,)])
        a.scroll_tap('#btnClose', '#receiptScroll')
        open_editor(50573)
        assert find('#rbAbsent').get('checked') == 'true'
        return png

    def past_sessions():
        a.login('admin')
        past()
        search('NoSessionMatch05')
        find('با این عبارت، دانش‌آموز یا جلسه‌ای پیدا نشد.')
        search('50571', replace=True)
        find('~جلسهٔ 50571')
        absent('~جلسهٔ 50573')
        png = a.record(2)
        open_editor(50571)
        find('~'+base_code)
        back()
        find('#psQuery')
        tap('#psMissed')
        find('~'+a.COURSE)
        a.scroll_tap('~'+base_code, '#psScroll')
        find('#psNext', enabled=True)
        back()
        absent('#btnFinishSession')
        assert a.sql('SELECT count(*) FROM session_logs') == [(3,)]
        assert a.sql('SELECT count(*) FROM missed_session_requests') == [(0,)]
        return png

    def attendance():
        a.login('admin')
        class_detail()
        class_action('#btnGoToAttendance')
        find('~'+base_code)
        find('#rbPresent')
        tap('#rbPresent')
        tap('#btnFinishSession')
        find('تأیید ثبت حضور و غیاب')
        tap('#button2')
        persisted('SELECT count(*) FROM session_logs WHERE course_id=611 AND is_deleted=0', [(2,)])
        tap('#btnFinishSession')
        tap('#button1')
        persisted('SELECT count(*) FROM session_logs WHERE course_id=611 AND is_deleted=0', [(3,)])
        find('#tvSuccessMessage', attempts=14)
        png = a.record(3)
        a.scroll_tap('#btnClose', '#receiptScroll')
        assert a.sql('''SELECT s.attendee_count, a.status, a.student_id
                       FROM session_logs s JOIN attendances a ON a.session_id=s.id
                       WHERE s.course_id=611 AND s.id NOT IN (671,672) AND s.is_deleted=0''') == [(1,'Present',621)]
        return png

    def history():
        a.login('admin')
        class_detail()
        class_action('#btnEditAttendanceSession')
        tap('#psSessionReport')
        find('#rvHistory')
        find('#tvHistorySessionCode=کد جلسه: 50572')
        find('#tvHistorySessionCode=کد جلسه: 50571')
        nums = [n.get('text') for n in dom() if predicate('#tvHistorySessionCode')(n)]
        assert nums == ['کد جلسه: 50572', 'کد جلسه: 50571'], nums
        find('#tvStatus=اصلاح شده')
        find('#tvStatus=برگزار شده')
        png = a.record(4)
        absent('~50573')
        back()
        open_editor(50572)
        find('~'+base_code)
        return png

    def admin_history():
        a.login('secretary')
        past()
        absent('#psSessionReport')
        a.login('admin')
        past()
        tap('#psSessionReport')
        find('#adminSessionHistoryStatus=تعداد جلسه‌های یافت‌شده: 3')
        tap('#btnToggleSessionFilters')
        find('#etSessionSearch')
        a.field('#etSessionSearch', 'Screen05Today')
        a.scroll_tap('#btnFilterSessions', '#adminSessionFilterPanel')
        find('#adminSessionHistoryStatus=تعداد جلسه‌های یافت‌شده: 1')
        find('~Screen05Today')
        find('~هنرجو آزمایشی=Present')
        png = a.record(5)
        tap('#btnReopenSession')
        find('~Screen05Today')
        tap('#button2')
        persisted('SELECT status FROM session_logs WHERE id=673', [('Finished',)])
        return png

    def deletion_action(target):
        for _ in range(10):
            nodes = dom()
            if any(predicate(target)(node) for node in nodes):
                tap(target)
                return
            region = next((n for n in nodes if predicate('#rvPendingClasses')(n)), None)
            if region is not None:
                x1, y1, x2, y2 = map(int, re.findall(r'\d+', region.get('bounds')))
                x = str((x1 + x2) // 2)
                length = y2 - y1
                shell('input', 'swipe', x, str(y1 + length * 3 // 4), x,
                      str(y1 + length // 2), '450')
        tap(target)

    def deletion_queue():
        a.login('admin')
        a.drawer('#nav_deletion_requests')
        deletion_action('@مشاهدهٔ جزئیات درخواست — Screen05Approve')
        find('~Screen05Approve')
        find('~تعداد جلسات برگزار شده: 0')
        png = a.record(6)
        tap('#button1')
        approval = '@تأیید حذف — Screen05Approve'
        deletion_action(approval)
        find('~Screen05Approve')
        tap('#button2')
        persisted('SELECT status FROM class_deletion_requests ORDER BY id', [('pending',), ('pending',)])
        tap(approval)
        tap('#button1')
        persisted('SELECT status FROM class_deletion_requests WHERE id=682', [('approved',)])
        find('#tvTitle=Screen05Reject')
        deletion_action('@رد درخواست — Screen05Reject')
        find('~Screen05Reject')
        tap('#button1')
        persisted('SELECT status FROM class_deletion_requests ORDER BY id', [('rejected',), ('approved',)])
        persisted('SELECT id, is_deleted FROM courses WHERE id IN (613,614) ORDER BY id', [(613,0),(614,1)])
        find('#deletionQueueStatus=درخواست حذف بازی وجود ندارد')
        return png

    return [
        (1, 'Today attendance date, matching class, cancel and edit readback', today),
        (2, 'Past sessions exact lookup, empty search and missed-session wizard without writes', past_sessions),
        (3, 'New attendance cancel, one save and roster totals', attendance),
        (4, 'Scoped session history ordering and status, with class edit route', history),
        (5, 'Admin history counts, filter, inline details and secretary gating', admin_history),
        (6, 'Deletion queue snapshot, cancel, approval and rejection', deletion_queue),
    ]
