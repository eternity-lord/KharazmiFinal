"""Group 04: admin class screens, using an isolated synthetic database per case."""
import time

from acceptance_helpers import back, dom, find, predicate, tap


def cases(a):
    pending_name = 'Screen04Pending'
    archive_name = 'Screen04Archive'
    archived_student = 'هنرجوی بایگانی آزمایشی'
    second = 'هنرجوی دوم آزمایشی'
    roster_sql = 'SELECT student_id FROM enrollments WHERE course_id=611 AND is_deleted=0 ORDER BY student_id'
    approval_sql = 'SELECT is_admin_approved, is_deleted FROM courses WHERE id=612'

    def persisted(query, expected):
        for _ in range(24):
            actual = a.sql(query)
            if actual == expected:
                return
            time.sleep(.35)
        raise AssertionError(f'{query}: expected {expected!r}, got {actual!r}')

    def absent(selector):
        assert not any(predicate(selector)(node) for node in dom()), f'Unexpected {selector}'

    def class_list():
        a.drawer('#nav_classes')
        find('#etSearchClass')

    def detail():
        class_list()
        a.field('#etSearchClass', 'WAVETEST611')
        tap('#tvClassTitle='+a.COURSE)
        find('#btnOpenClassDashboard')
        find('~WAVETEST611')

    def management():
        a.login('admin')
        class_list()
        a.field('#etSearchClass', 'Screen04Archive')
        find('#tvClassSearchStatus=کلاسی پیدا نشد.')
        absent('#tvClassTitle='+archive_name)
        a.field('#etSearchClass', 'Screen04Suspended', replace=True)
        find('#tvClassTitle=Screen04Suspended')
        a.scroll_find('#btnSuspend=فعال کردن', '#rvClasses')
        absent('#tvClassTitle='+a.COURSE)
        a.field('#etSearchClass', 'WAVETEST611', replace=True)
        find('#tvClassTitle='+a.COURSE)
        find('#chipSessionCount=1 جلسه')
        absent('#tvClassTitle=Screen04Suspended')
        png = a.record(1)
        tap('#tvClassTitle='+a.COURSE)
        find('#btnOpenClassDashboard')
        find('~WAVETEST611')
        assert a.sql('SELECT is_suspended FROM courses WHERE id=614') == [(1,)]
        return png

    def registration():
        a.login('admin')
        a.scroll_tap('#menu_class_registration')
        find('#etClassTitle')
        title = 'Screen04New'
        query = "SELECT teacher_id, teacher_session_price, is_admin_approved FROM courses WHERE title='Screen04New'"
        a.field('#etClassTitle', title)
        a.scroll_tap('#btnSubmitClass')  # A typed title alone must not create a class.
        assert not a.sql(query)
        a.scroll_tap('#btnPickClassTeacher', up=False)
        find('#lvClassTeachers')
        tap('ScreenTeacher04 Fixture')
        find('#btnPickClassTeacher=ScreenTeacher04 Fixture')
        a.scroll_find('#etTeacherPrice')
        a.field('#etTeacherPrice', '145000')
        png = a.record(2)
        a.scroll_tap('#btnSubmitClass')
        find('#tvHeaderTitle=راه‌اندازی کلاس: '+title)
        persisted(query, [(902, 145000, 0)])
        queue()
        a.scroll_find('#tvTitle='+title, '#rvPendingClasses')
        return png

    def dashboard():
        a.login('admin')
        detail()
        tap('#btnOpenClassDashboard')
        find('#tvClassDashboardStatus=وضعیت کلاس: فعال')
        find('#tvSessionPrice=1 دانش‌آموز · 1 جلسه')
        png = a.record(3)
        a.scroll_tap('#btnNewSession')
        find('~'+a.COURSE)
        find('#btnFinishSession')
        back()
        a.scroll_tap('#btnSessionHistory')
        find('#psToolbar')
        find('~'+a.COURSE)
        back()
        a.scroll_tap('#btnStudentList')
        find('#tvHeaderTitle=راه‌اندازی کلاس: '+a.COURSE)
        find('#tvStudentName=1. '+a.STUDENT)
        back()
        a.scroll_tap('#btnFinancial')
        find('#tvInvoicePageTitle')
        find('~WAVETEST611')
        assert a.sql('SELECT count(*) FROM session_logs WHERE course_id=611') == [(1,)]
        assert not a.sql('SELECT id FROM transactions WHERE course_id=611')
        return png

    def open_setup():
        a.scroll_tap('#btnClassSetupAction', '#scrollViewContent')
        find('#tvHeaderTitle=راه‌اندازی کلاس: '+a.COURSE)
        find('#tvStudentName=1. '+a.STUDENT)

    def select_second():
        tap('#btnAddStudent')
        a.field('#etClassStudentSearch', '0020000014')
        tap('~'+second)
        tap('#button3')
        find('~'+second)

    def setup():
        a.login('admin')
        detail()
        open_setup()
        select_second()
        tap('#button2')
        persisted(roster_sql, [(621,)])
        select_second()
        tap('#button1')
        persisted(roster_sql, [(621,), (623,)])
        find('#tvStudentName=2. '+second)
        png = a.record(4)
        back()
        find('#tabLayoutClass')
        open_setup()
        find('#tvStudentName=2. '+second)
        tap('#btnFinalizeClass')
        find('تأیید تشکیل کلاس')
        tap('#button2')
        persisted(roster_sql, [(621,), (623,)])
        return png

    def overview_count():
        # The overview's report and operation cards share one scroll area.
        node = a.scroll_find('#tvClassContent', '#scrollViewContent', up=False)
        if 'تعداد کل دانش‌آموزان: 1' not in node.get('text', ''):
            a.scroll_find('~تعداد کل دانش‌آموزان: 1', '#scrollViewContent', up=False)

    def class_report():
        a.login('admin')
        detail()
        overview_count()
        tap('دانش‌آموزان')
        find('~'+a.STUDENT)
        tap('تاریخچهٔ جلسات')
        a.scroll_find('~180,000', '#scrollViewContent', up=False)
        find('~'+a.STUDENT)
        png = a.record(5)
        tap('اطلاعات کلی')
        open_setup()
        select_second()
        tap('#button1')
        persisted(roster_sql, [(621,), (623,)])
        find('#tvStudentName=2. '+second)
        tap('#btnRemoveStudent', index=1)
        find('~'+second)
        tap('#button1')
        persisted(roster_sql, [(621,)])
        back()
        overview_count()
        a.scroll_tap('#btnChangeTeacherRate', '#scrollViewContent')
        find('#etClassRatePerStudent')
        a.field('#etClassRatePerStudent', '160000', replace=True)
        tap('#button2')
        persisted('SELECT teacher_session_price FROM courses WHERE id=611', [(100000,)])
        a.scroll_tap('#btnChangeTeacherRate', '#scrollViewContent')
        a.field('#etClassRatePerStudent', '160000', replace=True)
        tap('#button1')
        persisted('SELECT teacher_session_price FROM courses WHERE id=611', [(160000,)])
        assert a.sql('SELECT final_teacher_cost FROM session_logs WHERE id=671') == [(180000,)]
        a.scroll_tap('#btnChangeTeacherRate', '#scrollViewContent')
        find('#etClassRatePerStudent=160000')
        tap('#button2')
        a.scroll_tap('#btnEditClassInfoAction', '#scrollViewContent')
        a.field('#etIpInput', 'Screen04Renamed', replace=True)
        tap('#button1')
        persisted('SELECT title, grade_level FROM courses WHERE id=611', [('Screen04Renamed', 'هفتم')])
        find('~Screen04Renamed')
        return png

    def queue():
        a.drawer('#nav_approve_class')
        find('#rvPendingClasses')

    def review():
        a.scroll_tap('#tvTitle='+pending_name, '#rvPendingClasses')
        find('#tvHeaderTitle=بررسی کلاس: '+pending_name)
        find('#tvStudentCount')
        find('~120,000')

    def pending_list():
        a.login('admin')
        queue()
        find('#tvTitle='+pending_name)
        absent('#tvTitle='+a.COURSE)
        absent('#tvTitle='+archive_name)
        png = a.record(6)
        review()
        back()
        find('#tvTitle='+pending_name)
        persisted(approval_sql, [(0, 0)])
        return png

    def pending_review():
        a.login('admin')
        queue()
        review()
        png = a.record(7)
        tap('#btnConfirmClass')
        find('تأیید بدون برنامه مشخص')
        find('~'+pending_name)
        tap('#button2')
        persisted(approval_sql, [(0, 0)])
        tap('#btnConfirmClass')
        tap('#button1')
        persisted(approval_sql, [(1, 0)])
        find('#pendingQueueStatus=هیچ کلاسی منتظر تایید نیست', attempts=12)
        absent('#tvTitle='+pending_name)
        class_list()
        a.field('#etSearchClass', 'WAVETEST612')
        find('#tvClassTitle='+pending_name)
        return png

    def archives():
        a.root()
        a.scroll_tap('#menu_5_management')
        tap('~مدیریت کلاس‌های حذفی / آرشیو')
        find('#tvArchivedTitle='+archive_name)

    def archive_list():
        a.login('admin')
        archives()
        absent('#tvArchivedTitle='+a.COURSE)
        absent('#tvArchivedTitle='+pending_name)
        tap('#btnToggleArchiveFilters')
        a.field('#etArchiveCode', '999990')
        find('#tvArchiveEmpty')
        absent('#tvArchivedTitle='+archive_name)
        a.field('#etArchiveCode', '100613', replace=True)
        find('#tvArchivedTitle='+archive_name)
        png = a.record(8)
        tap('#tvArchivedTitle='+archive_name)
        find('#tvDetailTitle='+archive_name)
        assert a.sql('SELECT id FROM courses WHERE is_deleted=1') == [(613,)]
        return png

    def archive_report():
        a.login('admin')
        archives()
        tap('#tvArchivedTitle='+archive_name)
        find('#tvDetailTitle='+archive_name)
        find('~100613')
        png = a.record(9)
        a.scroll_find('~250,000', '#scrollArchivedDetail')
        a.scroll_find('~'+archived_student, '#scrollArchivedDetail')
        assert a.sql('SELECT student_id, is_deleted FROM enrollments WHERE course_id=613') == [(624, 1)]
        assert a.sql('SELECT final_teacher_cost, is_deleted FROM session_logs WHERE course_id=613') == [(100000, 1)]
        return png

    return [
        (1, 'Class management search, status, count and matching row', management),
        (2, 'Create class validation, teacher choice and one pending write', registration),
        (3, 'Class dashboard counts and four class-scoped destinations', dashboard),
        (4, 'Class setup selection review, cancel and persisted enrollment', setup),
        (5, 'Class detail tabs, enrollment changes, title edit and future-only rate', class_report),
        (6, 'Pending list and correct review destination', pending_list),
        (7, 'Pending review cancel, approval and empty queue', pending_review),
        (8, 'Archived list isolation, no-match filter and detail link', archive_list),
        (9, 'Archived report financial total, roster and retained history', archive_report),
    ]
