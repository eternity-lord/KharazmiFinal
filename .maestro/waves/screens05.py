"""Isolated attendance and session-management journeys on the Android emulator."""
import io
import os
import re
import shlex
import time
from pathlib import Path

from acceptance_helpers import adb, back, dom, find, predicate, shell, tap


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

    def class_detail(code=base_code, title=None):
        a.drawer('#nav_classes')
        a.field('#etSearchClass', code)
        tap('#tvClassTitle='+(title or a.COURSE))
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
        absent('~حاضر:')
        absent('~غایب:')
        assert not any(n.get('class') == 'android.widget.EditText' for n in dom())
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
        open_editor(50571)
        find('~'+base_code)
        back()
        find('#psQuery')
        search(base_code, replace=True)
        find('~جلسهٔ 50571')
        a.scroll_find('~جلسهٔ 50572', '#psScroll')
        absent('~جلسهٔ 50573')
        a.scroll_find('#psQuery', '#psScroll', up=False)
        search('LookupStudent', replace=True)
        tap('~30621')
        find('~جلسهٔ 50572')
        tap('#psMissed')
        find('~'+a.COURSE)
        a.scroll_tap('~'+base_code, '#psScroll')
        find('#psNext', enabled=True)
        back()
        absent('#btnFinishSession')
        assert a.sql('SELECT count(*) FROM session_logs') == [(3,)]
        assert a.sql('SELECT count(*) FROM missed_session_requests') == [(0,)]
        past()
        tap('#psMissed')
        a.scroll_tap('~100615', '#psScroll')
        tap('#psNext')
        tap('انتخاب تاریخ')
        find('~ScreenStudent Fixture')
        tap('#psNext')
        find('~ScreenStudent Fixture')
        tap('#psNext')  # Missing status: no preview or request yet.
        absent('ارسال برای بررسی مدیر')
        assert a.sql('SELECT count(*) FROM missed_session_requests') == [(0,)]
        a.scroll_tap('تعیین نشده', '#psScroll')
        tap('حاضر')
        tap('#psNext')
        find('~ScreenStudent Fixture')
        tap('#psNext')
        find('درخواست ارسال شد')
        persisted('SELECT status FROM missed_session_requests WHERE course_id=615', [('pending',)])
        assert a.sql('SELECT count(*) FROM session_logs WHERE course_id=615') == [(0,)]
        a.drawer('#nav_notifications')
        a.scroll_tap('~درخواست جلسهٔ جاافتاده')
        find('~Screen05Missed')
        png = a.record(2)
        tap('تأیید تعرفه و ثبت جلسه')
        persisted('SELECT status FROM missed_session_requests WHERE course_id=615', [('approved',)])
        persisted('''SELECT s.attendee_count, a.status, a.student_id
                     FROM session_logs s JOIN attendances a ON a.session_id=s.id WHERE s.course_id=615''',
                  [(1, 'Present', 622)])
        return png

    def saved_file(folder, pattern):
        for _ in range(30):
            # Android creates the external-files directory on the first export.
            paths = shell('ls', '-1', shlex.quote(folder)+'/'+pattern, '2>/dev/null', '||', 'true').strip().splitlines()
            if paths and paths[0].startswith(folder+'/'):
                payload = adb('exec-out', 'cat', shlex.quote(paths[0]))
                if (pattern.endswith('.xlsx') and payload.startswith(b'PK') and b'PK\x05\x06' in payload[-1024:]
                        or pattern.endswith('.pdf') and b'%%EOF' in payload[-1024:]):
                    return payload
            time.sleep(.5)
        log = Path(os.environ['RUNNER_TEMP']) / 'gap-ui-server.log'
        requests = re.findall(r'GET /admin/session_history[^ ]* HTTP/[^"]+" (\d+)', log.read_text())
        labels = [n.get('text') or n.get('content-desc') for n in dom() if n.get('password') != 'true']
        raise AssertionError(f'No saved {pattern}; report request statuses={requests}; '
                             f'UI: {" | ".join(x for x in labels if x)[:220]}')

    def attendance():
        a.login('admin')
        class_detail('100613', 'Screen05Reject')
        class_action('#btnGoToAttendance')
        find('~100613')
        assert find('#btnFinishSession').get('enabled') == 'false'
        absent('#rbPresent')
        persisted('SELECT count(*) FROM session_logs WHERE course_id=613', [(0,)])
        back()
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
        button = find('#button1')
        x1, y1, x2, y2 = map(int, re.findall(r'\d+', button.get('bounds')))
        x, y = (x1+x2)//2, (y1+y2)//2
        shell(f'input tap {x} {y}; input tap {x} {y}')
        persisted('SELECT count(*) FROM session_logs WHERE course_id=611 AND is_deleted=0', [(3,)])
        find('#tvSuccessMessage', attempts=14)
        png = a.record(3)
        a.scroll_tap('#btnSaveAsPdf', '#receiptScroll')
        pdf = saved_file('/sdcard/Download', 'Attendance_Session_100001*.pdf')
        assert pdf.startswith(b'%PDF-') and b'%%EOF' in pdf[-1024:] and re.search(rb'/Type\s*/Page\b', pdf)
        if not any(predicate('#receiptScroll')(n) for n in dom()):
            back()
        a.scroll_tap('#btnClose', '#receiptScroll')
        server_log = Path(os.environ['RUNNER_TEMP']) / 'gap-ui-server.log'
        assert server_log.read_text().count('POST /attendance/submit_session HTTP/') == 1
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

    def filter_control(target, down=True):
        # The bounded filter panel shares the viewport with results. A full-height
        # swipe can skip entirely over the short date fields.
        for _ in range(17):
            nodes = dom()
            if any(predicate(target)(node) for node in nodes):
                return
            panel = next((n for n in nodes if predicate('#adminSessionFilterPanel')(n)), None)
            if panel is None:
                continue
            x1, y1, x2, y2 = map(int, re.findall(r'\d+', panel.get('bounds')))
            x = str((x1+x2)//2)
            distance = max(65, min(120, (y2-y1)//4))
            center = (y1+y2)//2
            low, high = str(center-distance), str(center)
            shell('input', 'swipe', x, high if down else low, x, low if down else high, '400')
        find(target)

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
        tap('#btnReopenSession')
        find('~Screen05Today')
        tap('#button2')
        persisted('SELECT status FROM session_logs WHERE id=673', [('Finished',)])
        tap('#btnToggleSessionFilters')
        # The same panel retains its last scroll position when reopened.
        filter_control('#etSessionSearch', down=False)
        day = a.sql('SELECT date FROM session_logs WHERE id=673')[0][0]
        for field, value in [('DateFrom', day), ('DateTo', day), ('TeacherId', '902'),
                             ('CourseId', '612'), ('Status', 'Finished'), ('Flag', 'started_late')]:
            target = '#etSession'+field
            filter_control(target)
            a.field(target, value)
        a.scroll_tap('#btnFilterSessions', '#adminSessionFilterPanel')
        find('#adminSessionHistoryStatus=تعداد جلسه‌های یافت‌شده: 1')
        find('~started_late')
        png = a.record(5)
        tap('#btnExportSessions')
        from openpyxl import load_workbook
        payload = saved_file('/storage/emulated/0/Android/data/'+a.APP+'/files', 'session_history_*.xlsx')
        workbook = load_workbook(io.BytesIO(payload), read_only=True)
        try:
            header, row = list(workbook['session_history'].values)
            assert header[:4] == ('id', 'course', 'teacher', 'date')
            assert row[:2] == (673, 'Screen05Today') and row[3:4] == (day,), row
        finally:
            workbook.close()
        if not any(predicate('#btnReopenSession')(n) for n in dom()):
            back()
        tap('#btnReopenSession')
        find('~Screen05Today')
        tap('#button1')
        persisted('SELECT status FROM session_logs WHERE id=673', [('Reopened',)])
        find('جلسه‌ای با این فیلترها پیدا نشد.')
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
        tap('#btnSessionDeletionRequests')
        tap('~جلسهٔ 50571')
        find('~کل جلسه و حضور و غیاب')
        png = a.record(6)
        tap('#button2')
        requests = 'SELECT status FROM session_deletion_requests ORDER BY session_id'
        wallet = 'SELECT wallet_teacher,wallet_institute,wallet_balance FROM students WHERE id=621'
        persisted(wallet, [(-100000,-25000,-125000)])
        persisted(requests, [('pending',), ('pending',)])
        tap('#btnSessionDeletionRequests')
        tap('~جلسهٔ 50572')
        tap('#button3')
        persisted(requests, [('pending',), ('rejected',)])
        persisted(wallet, [(-100000,-25000,-125000)])
        tap('#btnSessionDeletionRequests')
        tap('~جلسهٔ 50571')
        tap('#button1')
        persisted(requests, [('approved',), ('rejected',)])
        persisted('SELECT id, is_deleted FROM session_logs WHERE id IN (671,672) ORDER BY id', [(671,1),(672,0)])
        persisted('SELECT session_id FROM attendances WHERE session_id IN (671,672) AND is_deleted=0', [(672,)])
        persisted(wallet, [(0,0,0)])
        persisted('SELECT id, is_deleted FROM transactions WHERE id IN (661,662) ORDER BY id', [(661,1),(662,0)])
        return png

    def attendance_picker():
        picker = '#pickerClasses'
        one = '#pickerStatus=۱ کلاس پیدا شد'
        empty = '#pickerStatus=با این فیلترها کلاسی پیدا نشد.'
        original_sessions = a.sql('SELECT count(*) FROM session_logs')
        a.login('admin')
        a.drawer('#nav_attendance')
        find('#pickerTeacher')
        find('#pickerGrade', enabled=True)
        absent('#pickerStudent')
        a.field('#pickerTeacher', 'PickerTutor')
        find('#pickerStudent')
        a.field('#pickerStudent', 'LookupStudent')
        find(one)
        find('#pickerRowTitle='+a.COURSE)
        tap('#pickerGrade')
        tap('هفتم')
        find('#pickerGrade=پایه: هفتم')
        find(one)
        assert '۲ نفر' in ' '.join(find('#pickerRowMeta').get('text', '').split())
        roster = a.scroll_find('~LookupStudent Fixture (مطابق جست‌وجو)', picker).get('text', '')
        assert 'ScreenStudent Fixture' in roster
        assert 'ScreenStudent Fixture (مطابق جست‌وجو)' not in roster
        png = a.record(7)
        a.scroll_tap('#pickerRowOpen', picker)
        find('~'+base_code)
        find('#btnFinishSession')
        back()
        find(one)
        a.field('#pickerStudent', 'PickerNoMatch', replace=True)
        find(empty)
        absent('#pickerRowOpen')
        tap('#pickerClear')
        find('#pickerGrade=پایه: همهٔ پایه‌ها')
        find('#pickerRowTitle')
        absent('#pickerRowRoster')
        a.login('teacher')
        a.scroll_tap('#cardAttendance')
        tap('~ثبت حضور غیاب جدید')
        find('#pickerGrade', enabled=True)
        absent('#pickerTeacher')
        a.field('#pickerStudent', 'LookupStudent')
        find(one)
        find('#pickerRowTitle='+a.COURSE)
        absent('#pickerRowTitle=Screen05Today')
        assert a.sql('SELECT count(*) FROM session_logs') == original_sessions
        return png

    return [
        (1, 'Today attendance date, matching class, cancel and edit readback', today),
        (2, 'Past session search and missed-session validation, request and approval', past_sessions),
        (3, 'Empty attendance, cancel, double tap, one save and PDF', attendance),
        (4, 'Scoped session history ordering and status, with class edit route', history),
        (5, 'Admin history filters, role, XLSX and reopening', admin_history),
        (6, 'Class and session deletion cancel, decisions and wallet restoration', deletion_queue),
        (7, 'Attendance picker filters, complete roster, role scope and no side effects', attendance_picker),
    ]
