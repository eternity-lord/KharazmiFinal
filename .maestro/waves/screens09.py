"""Educational journeys against the disposable emulator fixture only."""
import os
import re
import time

from acceptance_helpers import APP, back, dom, find, predicate, shell, tap, text


STUDENT_MOBILE = '09129999621'
PARENT_MOBILE = '09129999622'


def cases(a):
    def has(target):
        return any(predicate(target)(n) for n in dom())

    def reveal(target):
        for down in (True, False):
            previous = None
            for _ in range(10):
                nodes = dom()
                match = next((n for n in nodes if predicate(target)(n) and n.get('enabled') == 'true'), None)
                if match is not None:
                    return match
                region = next((n for n in nodes if n.get('scrollable') == 'true' and n.get('package') == APP), None)
                if region is None and not os.environ.get('APP_TEST_EXPECTED_SIZE'):
                    break
                witness = tuple((n.get('text'), n.get('bounds')) for n in nodes if n.get('text'))
                if witness == previous:
                    break
                previous = witness
                if region is None:
                    a.swipe(down)
                    continue
                x1, y1, x2, y2 = a.bounds(region)
                x, middle, step = str((x1+x2)//2), (y1+y2)//2, (y2-y1)//7
                start, end = (middle+step, middle-step) if down else (middle-step, middle+step)
                shell('input', 'swipe', x, str(start), x, str(end), '550')
        return find(target, attempts=3, enabled=True)

    def press(target):
        a.press(reveal(target))

    def request_code(role, first=True):
        mobile = STUDENT_MOBILE if role == 'student' else PARENT_MOBILE
        entry = '#btnStudentPortal' if role == 'student' else '#btnParentPortal'
        field = '#etStudentMobile' if role == 'student' else '#etParentMobile'
        # Read only the simulated SMS for this synthetic mobile from the isolated test DB.
        group = ('student_otp_' if role == 'student' else 'otp_') + mobile
        query = f"SELECT id,message_text FROM sms_logs WHERE target_group='{group}' ORDER BY id DESC LIMIT 1"
        old = a.sql(query)
        if first:
            a.open_login()
            press(entry)
        a.field(field, mobile, replace=True)
        requested = time.monotonic()
        press('#btnRequestOtp')
        reveal('#etOtpCode')
        row, = a.sql(query)
        assert not old or row[0] > old[0][0], 'No new simulated SMS logged'
        digits, = re.findall(r'\b[0-9]{6}\b', row[1])
        return digits, requested

    def use_code(code):
        press('#etOtpCode')
        shell('input', 'keycombination', 'KEYCODE_CTRL_LEFT', 'KEYCODE_A')
        shell('input', 'keyevent', 'KEYCODE_DEL')
        text(code)
        shell('input', 'keyevent', 'KEYCODE_ENTER')

    def student_login():
        code, _ = request_code('student')
        use_code(code)
        find('#tvStudentName', attempts=12)

    def details(button, expected):
        press(button)
        find('#tvPortalDetailIdentity')
        find('~'+expected)

    def student():
        code, _ = request_code('student')
        use_code('000000')
        find('~کد نامعتبر یا منقضی است')
        use_code(code)
        find('#tvStudentName', attempts=12)
        assert a.STUDENT in find('#tvStudentName').get('text', '')
        pic = a.record(1)
        for button, expected in (('#btnViewClasses', a.COURSE), ('#btnViewAttendance', 'حاضر'),
                                 ('#btnViewGrades', 'Fixture09Baseline'), ('#btnViewHomework', 'Fixture09Practice'),
                                 ('#btnViewExams', 'Fixture09Exam'), ('#btnViewInstallments', '150,000'),
                                 ('#btnViewNotifications', 'اعلان')):
            details(button, expected)
            tap('#button1')
        press('#btnPortalLogout')
        tap('#button1')
        find('#etStudentMobile', attempts=10)
        assert a.sql("SELECT count(*) FROM user_sessions WHERE sub_role='student'") == [(0,)]
        return pic

    def parent():
        code, requested = request_code('parent')
        use_code(code)
        tap(a.STUDENT, attempts=14)
        details('#btnViewGrades', 'Fixture09Baseline')
        assert not has('~Fixture09Sibling')
        tap('#button1')
        details('#btnViewClasses', a.COURSE)
        assert not has('~کلاس دوم آزمایشی')
        tap('#button1')
        details('#btnViewExams', 'Fixture09Exam')
        tap('باز کردن آزمون‌ها')
        tap('#tvExamEntryTitle=Fixture09Exam', attempts=12)
        find('~شروع نشده')
        assert not has('شروع آزمون')
        assert a.sql('SELECT id FROM exam_attempts WHERE exam_id=691') == []
        tap('#button1')
        # Confirm the dialog window is gone before Back; otherwise Back can be
        # consumed by its dismissal and leave us on the exams list.
        for _ in range(6):
            if has('#rvExams') and not has('#button1'):
                back()
                try:
                    find('#rvExams', attempts=1)
                except AssertionError:
                    break
        press('#btnSwitchChild')
        find('#etParentMobile')
        assert not has('#tvChildName')
        # The normal resend interval still applies; no test-only server override.
        time.sleep(max(0, 62 - (time.monotonic() - requested)))
        code, _ = request_code('parent', first=False)
        use_code(code)
        tap('نیما آزمایشی', attempts=14)
        details('#btnViewClasses', 'کلاس دوم آزمایشی')
        assert not has('~'+a.COURSE)
        tap('#button1')
        details('#btnViewExams', 'آزمونی یافت نشد.')
        tap('#button1')
        details('#btnViewGrades', 'Fixture09Sibling')
        assert not has('~Fixture09Baseline') and not has('~'+a.STUDENT)
        return a.record(2)

    def grade():
        a.login('admin')
        a.drawer('مدیریت کلاس‌ها')
        a.field('#etSearchClass', 'WAVETEST611')
        tap(a.COURSE, attempts=10)
        tap('دانش‌آموزان')
        press('~'+a.STUDENT)
        tap('ثبت نمره')
        find('~'+a.STUDENT)
        a.field('#etExamTitle', 'Fixture09NewMark')
        reveal('#etMaxScore')
        a.field('#etMaxScore', '20', replace=True)
        reveal('#etScore')
        a.field('#etScore', '21')
        press('#btnSubmitGradeFinal')
        reveal('~نمره باید بین صفر')
        query = "SELECT student_id,course_id,score,max_score FROM grades WHERE exam_title='Fixture09NewMark'"
        assert a.sql(query) == []
        reveal('#etScore')
        a.field('#etScore', '19', replace=True)
        press('#btnSubmitGradeFinal')
        find('بازبینی نمره')
        tap('#button2')
        assert a.sql(query) == []
        press('#btnSubmitGradeFinal')
        find('بازبینی نمره')
        pic = a.record(3)
        tap('#button1')
        for _ in range(20):
            if a.sql(query) == [(621, 611, 19.0, 20.0)]:
                break
            time.sleep(.4)
        else:
            raise AssertionError('The grade was not saved once for the selected enrollment')
        student_login()
        details('#btnViewGrades', 'Fixture09NewMark')
        return pic

    def homework():
        student_login()
        details('#btnViewHomework', 'Fixture09Practice')
        tap('باز کردن تکالیف')
        tap('#tvHwTitle=Fixture09Returned', attempts=12)
        find('~Fixture09Feedback')
        assert not has('#btnUploadFile') or find('#btnUploadFile').get('enabled') == 'false'
        press('#btnBackToList')
        tap('#tvHwTitle=Fixture09Practice', attempts=12)
        (due,), = a.sql('SELECT due_date FROM homeworks WHERE id=681')
        assert due in find('#tvHwDetailDueDate').get('text', '')
        query = 'SELECT homework_id,student_id,status FROM homework_submissions ORDER BY id'
        old = a.sql(query)

        def review_attachment():
            press('#btnUploadFile')
            try:
                tap('GapFixture.png', attempts=3)
            except AssertionError:
                try:
                    tap('@Show roots', attempts=2)
                except AssertionError:
                    tap('#toolbar', attempts=2)
                tap('Downloads')
                tap('GapFixture.png', attempts=8)
            find('بازبینی پاسخ تکلیف')
            find('~GapFixture.png')

        review_attachment()
        tap('#button2')
        find('#tvHwDetailTitle=Fixture09Practice')
        assert a.sql(query) == old
        review_attachment()
        tap('#button1')
        tap('#tvHwTitle=Fixture09Practice', attempts=12)
        find('~تحویل داده شده', attempts=10)
        assert a.sql(query) == old + [(681, 621, 'submitted')]
        return a.record(4)

    def exam():
        student_login()
        details('#btnViewExams', 'Fixture09Exam')
        tap('باز کردن آزمون‌ها')
        tap('#tvExamEntryTitle=Fixture09Exam', attempts=12)
        (duration,), = a.sql('SELECT duration FROM exams WHERE id=691')
        find(f'~{duration} دقیقه')
        find('~شروع نشده')
        tap('شروع آزمون')
        find('#tvQuestionText=Fixture09QuestionOne', attempts=12)
        assert str(duration) in find('#tvExamTimer').get('text', '')
        tap('AnswerOne')
        press('#btnSubmitExam')
        find('#tvQuestionText=Fixture09QuestionTwo')
        tap('AnswerTwo')
        press('#btnExamPrevious')
        assert find('AnswerOne').get('checked') == 'true'
        press('#btnSubmitExam')
        assert find('AnswerTwo').get('checked') == 'true'
        press('#btnSubmitExam')
        find('بازبینی پاسخ‌برگ')
        assert a.sql('SELECT submitted_at FROM exam_attempts WHERE exam_id=691') == [(None,)]
        tap('#button1')
        find('~آزمون به پایان رسید', attempts=14)
        find('~20')
        pic = a.record(5)
        assert a.sql('SELECT student_id,score,graded_by_teacher FROM exam_attempts WHERE exam_id=691') == [(621, 20.0, 1)]
        tap('#button1')
        press('#btnViewReportCard')
        find('#tvExamReportIdentity')
        return pic

    def calendar():
        student_login()
        details('#btnViewClasses', a.COURSE)
        tap('باز کردن تقویم')
        find('~'+a.COURSE, attempts=12)
        assert not has('~کلاس دوم آزمایشی')
        (date, score, maximum), = a.sql('SELECT date,score,max_score FROM grades WHERE id=671')
        (bill_due,), = a.sql('SELECT due_date FROM installments WHERE id=641')
        labels = sorted((('سررسید قسط شهریه', bill_due), ('Fixture09Baseline', date)), key=lambda item: item[1])
        events = []
        for _ in range(9):
            nodes = dom()
            for node in nodes:
                title = node.get('text', '')
                if predicate('#tvEventTitle')(node) and title and title not in events:
                    events.append(title)
            if all(any(label in title for title in events) for label, _ in labels):
                break
            viewport = next((node for node in nodes if predicate('#rvEvents')(node)), None)
            a.swipe(True, viewport)
        assert events and a.COURSE in events[0], events
        assert all(any(label in title for title in events) for label, _ in labels), events
        positions = [next(i for i, title in enumerate(events) if label in title) for label, _ in labels]
        assert positions == sorted(positions), events
        press('~Fixture09Baseline')
        find('~'+date)
        find(f'~{score} از {maximum}')
        pic = a.record(6)
        tap('#button1')
        tap('#btnCalendarDate')
        tap('امروز')
        if has('تأیید'):
            tap('تأیید')
        find('رویداد تاریخ‌داری برای این روز ثبت نشده است.')
        tap('#btnCalendarAll')
        find('~'+a.COURSE)
        return pic

    return [(1, 'Student OTP error, all sections and logout', student),
            (2, 'Parent OTP and child switch with isolated grades', parent),
            (3, 'Grade validation, review and student portal persistence', grade),
            (4, 'Homework detail, file cancellation and successful submission', homework),
            (5, 'Student exam question navigation, submission and report card', exam),
            (6, 'Student calendar, scoped events and empty date filter', calendar)]
