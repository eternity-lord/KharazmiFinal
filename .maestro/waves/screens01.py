"""Group 01: real Android entry points, role separation and dashboard server numbers."""
import csv
import re
import sqlite3
import time
from urllib.error import HTTPError

from acceptance_helpers import APP, api, back, dom, find, predicate, shell, tap, text


def cases(a):
    def activity(name):
        for _ in range(9):
            dump = shell('dumpsys', 'activity', 'activities')
            if any(f'{APP}/.{name}' in line for line in dump.splitlines()
                   if re.search(r'(mResumedActivity|topResumedActivity)', line)):
                return
            time.sleep(.5)
        raise AssertionError(f'Expected active page {name}')

    def reveal(selector, *, up=True, steps=12):
        for _ in range(steps):
            nodes = dom()
            hit = next((n for n in nodes if predicate(selector)(n) and n.get('enabled') == 'true'
                        and a.bounds(n)[3] - a.bounds(n)[1] > 30), None)
            if hit is not None:
                return hit
            root = next((n for n in nodes if n.get('scrollable') == 'true' and n.get('package') == APP), None)
            x1, y1, x2, y2 = a.bounds(root) if root is not None else (20, 170, 1060, 1740)
            x, low, high = str((x1 + x2)//2), str(y1 + (y2-y1)*77//100), str(y1 + (y2-y1)*39//100)
            shell('input', 'swipe', x, low if up else high, x, high if up else low, '490')
        return find(selector, attempts=2, enabled=True)

    def click(selector, *, up=True):
        a.press(reveal(selector, up=up))

    def visit(selector, destination, home, *, scroll=True):
        (click if scroll else tap)(selector)
        activity(destination)
        back()
        activity(home)

    def small(fn):
        shell('wm', 'density', '500')
        shell('settings', 'put', 'system', 'font_scale', '1.25')
        try:
            fn()
        finally:
            shell('settings', 'put', 'system', 'font_scale', '1.0')
            shell('wm', 'density', '420')

    def get(path, mobile):
        # Reuse the session just created by the Android login in this disposable DB.
        # The oracle never logs credentials or creates a second sign-in request.
        account = {a.ADMIN: 801, '09129999802': 802, a.TEACHER: 851}[mobile]
        rows = a.sql(f'SELECT token FROM user_sessions WHERE user_id={account} ORDER BY id DESC LIMIT 1')
        assert len(rows) == 1, 'Missing session after Android sign-in'
        return api(path, token=rows[0][0])

    def entry():
        a.open_login()
        tap('#btnLogin')
        find('~شماره موبایل را وارد کنید')
        a.close_ime()
        tap('#btnIpSettings')
        find('#etIpInput=http://10.0.2.2:18765/')
        tap('لغو')
        tap('#cbRememberMe')
        assert find('#cbRememberMe').get('checked') == 'true'
        tap('#cbRememberMe')
        assert find('#cbRememberMe').get('checked') == 'false'
        tap('#etMobile'); text(a.ADMIN)
        tap('#etPassword'); text('WrongDemo1405')
        toggle = find('#text_input_end_icon')
        a.press(toggle)
        assert find('#etPassword=WrongDemo1405').get('password') == 'false'
        tap('#text_input_end_icon')
        assert find('#etPassword').get('password') == 'true'
        a.close_ime()
        tap('#btnLogin')
        for _ in range(14):
            if a.sql(f"SELECT COUNT(*) FROM login_attempts WHERE mobile='{a.ADMIN}'") == [(1,)]:
                break
            time.sleep(.25)
        else:
            raise AssertionError('Wrong synthetic password was not rejected by the test server')
        activity('LoginActivity')
        def compact():
            a.open_login()
            visit('#btnParentPortal', 'ParentPortalActivity', 'LoginActivity')
            visit('#btnStudentPortal', 'StudentPortalActivity', 'LoginActivity')
            visit('#tvRegisterLink', 'TeacherRegisterActivity', 'LoginActivity')
            reveal('#btnLogin', up=False)
        small(compact)
        a.open_login()
        find('#etMobile')
        find('رمز حساب مدیر، منشی یا معلم را وارد کنید.')
        # Keep the safety warning in the app, but wait for its transient toast before evidence.
        time.sleep(3.8)
        return a.record(1)

    def home():
        a.login('secretary')
        sec = get('/admin/today_summary', '09129999802')
        assert sec['payment_visible'] is False and sec['today_payments'] is None
        find('#tvTodayPaymentsValue=عدم دسترسی', attempts=10)
        tap('#imgHeaderDashboardIcon')
        allowed = set()
        for _ in range(7):
            nodes = dom()
            allowed.update(n.get('text') for n in nodes if n.get('text'))
            root = next((n for n in nodes if n.get('scrollable') == 'true'), None)
            if root is None:
                break
            a.swipe(True, root)
        assert 'مدیریت کلاس‌ها' in allowed and 'تنظیمات آموزشگاه' not in allowed
        assert 'گزارش‌های تحلیلی' not in allowed and 'نرخ پیشنهادی مدیر' not in allowed
        back()
        try:
            get('/dashboard/kpis', '09129999802')
        except HTTPError as exc:
            assert exc.code == 403
        else:
            raise AssertionError('Restricted dashboard API accepted the secretary')
        a.login('admin')
        summary = get('/admin/today_summary', a.ADMIN)
        assert summary['today_payments'] == 1_234_500 and summary['today_enrollments'] == 1
        find('#tvTodayPaymentsValue=1,234,500', attempts=10)
        find('#tvTodayEnrollmentsValue=1')
        find(f"#tvTodayClassesValue={summary['scheduled_classes']}")
        tap('#tvTodaySummaryTitle')
        a.drawer('مدیریت کلاس‌ها')
        activity('ClassManagementActivity')
        back()
        activity('MainActivity')
        a.drawer('تایید کلاس‌های جدید')
        activity('PendingClassesActivity')
        back()
        activity('MainActivity')
        find('#tvTodayPaymentsValue=1,234,500')
        return a.record(2)

    def teacher():
        a.login('teacher')
        summary = get('/teachers/901/today_summary', a.TEACHER)['week_summary']
        assert summary['sessions_taught'] == 1 and summary['unsettled_amount'] == 180_000
        reveal('#tvTeacherWeekSessions=1')
        reveal('#tvTeacherWeekUnsettled=180,000')
        tap('#btnRefresh')
        visit('#btnTeacherSelfProfile', 'TeacherSelfProfileActivity', 'TeacherDashboardActivity', scroll=False)
        visit('#btnTeacherGuide', 'GuideActivity', 'TeacherDashboardActivity')
        visit('#btnTeacherGap', 'MessageActivity', 'TeacherDashboardActivity', scroll=False)
        visit('#btnTeacherPhoneSms', 'SmsActivity', 'TeacherDashboardActivity')
        reveal('#tvTeacherWeekUnsettled=180,000', up=False)
        png = a.record(3)
        before = a.sql('SELECT COUNT(*) FROM user_sessions WHERE teacher_id=901')[0][0]
        tap('#btnLogout')
        tap('لغو')
        activity('TeacherDashboardActivity')
        assert a.sql('SELECT COUNT(*) FROM user_sessions WHERE teacher_id=901') == [(before,)]
        tap('#btnLogout')
        tap('خروج از حساب')
        activity('LoginActivity')
        assert a.sql('SELECT COUNT(*) FROM user_sessions WHERE teacher_id=901') == [(before-1,)]
        return png

    def dashboard():
        a.login('admin')
        from_header = '#imgHeaderDashboardIcon'
        tap(from_header)
        # The dashboard is the second drawer item; resource IDs of navigation rows are optional.
        tap('داشبورد مدیریت')
        activity('AdminDashboardActivity')
        kpis = get('/dashboard/kpis', a.ADMIN)
        assert (kpis['today_revenue'], kpis['total_overdue_amount'], kpis['active_students_count']) == (1_234_500, 150_000, 1)
        reveal('#tvKpiRevenueValue=1,234,500 تومان')
        assert not any(predicate('#cardKpiRevenue')(n) and n.get('clickable') == 'true' for n in dom())
        reveal('#tvKpiOverdueAmount=150,000 تومان')
        reveal('#tvKpiStudentsValue=1')
        reveal(f"#tvKpiAlertsValue={kpis['suspicious_alerts_count']}")
        visit('#cardKpiStudents', 'PersonListActivity', 'AdminDashboardActivity', scroll=False)
        visit('#cardKpiAlerts', 'AuditDashboardActivity', 'AdminDashboardActivity', scroll=False)
        visit('#cardKpiOverdue', 'DunningActivity', 'AdminDashboardActivity', scroll=False)
        visit('#btnDashboardDunning', 'DunningActivity', 'AdminDashboardActivity')
        visit('#btnDashboardAudit', 'AuditDashboardActivity', 'AdminDashboardActivity')
        visit('#btnDashboardDebtors', 'DebtorsActivity', 'AdminDashboardActivity')
        visit('#btnDashboardAuditTrail', 'AuditTrailActivity', 'AdminDashboardActivity')
        for button, filename, has_rows in (
            ('#btnExportDebtors', 'debtors.csv', True),
            ('#btnExportOverdue', 'overdue_installments.csv', True),
            ('#btnExportAlerts', 'audit_alerts.csv', False),
        ):
            click(button)
            path = f'/storage/emulated/0/Android/data/{APP}/files/{filename}'
            problem = ''
            for _ in range(18):
                # ADB shell can read external app files on the test emulator; run-as
                # processes do not share the app process's emulated-storage mount.
                data = shell('cat', path, '2>&1', '||', 'true')
                rows = list(csv.reader(data.lstrip('\ufeff').splitlines()))
                if rows and len(rows[0]) > 1 and (not has_rows or len(rows) > 1):
                    if filename == 'debtors.csv':
                        assert any(row[0] == '621' for row in rows[1:])
                    if filename == 'overdue_installments.csv':
                        assert any(row[0] == '641' and row[4] == '150000' for row in rows[1:])
                    break
                problem = f'CSV rows={len(rows)}; ' + (data.splitlines()[0][:180] if data.startswith('cat:') else 'no usable header')
                time.sleep(.6)
            else:
                visible = ' | '.join(n.get('text', '') for n in dom() if n.get('text', ''))[-260:]
                raise AssertionError(f'CSV validation failed for {filename}: {problem}; UI: {visible}')
            time.sleep(1)
            foreground = shell('dumpsys', 'activity', 'activities')
            if not any(f'{APP}/.AdminDashboardActivity' in line for line in foreground.splitlines()
                       if re.search(r'(mResumedActivity|topResumedActivity)', line)):
                back()
            activity('AdminDashboardActivity')
        with sqlite3.connect(a.DB) as fixture:
            fixture.execute('UPDATE installments SET amount = 275000 WHERE id = 641')
        click('#btnDashboardRefresh', up=False)
        find('#tvKpiOverdueAmount=275,000 تومان', attempts=10)
        png = a.record(4)
        tap('#btnDashboardBack')
        activity('MainActivity')
        return png

    return [(1, '01.01 Login, password validation and role entry points', entry),
            (2, '01.02 Admin and secretary home, allowed navigation and server totals', home),
            (3, '01.03 Teacher home, weekly server values, actions and sign-out', teacher),
            (4, '01.04 Admin dashboard cards and live refresh from updated server data', dashboard)]
