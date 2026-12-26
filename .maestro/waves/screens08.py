"""Android reporting, chart and read-only audit journeys on synthetic data."""
import io
import shlex
import time
import zipfile
from urllib.error import HTTPError

from acceptance_helpers import APP, api, back, dom, find, predicate, shell, tap


def cases(a):
    ascii_digits = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٬٫', '01234567890123456789,.')

    def number_text(node):
        return node.get('text', '').translate(ascii_digits)

    def download(pattern, folder='/sdcard/Download'):
        for _ in range(30):
            paths = shell('ls','-1',shlex.quote(folder)+'/'+pattern,'2>/dev/null','||','true').splitlines()
            if paths and paths[0].startswith(folder+'/'):
                data = a.adb('exec-out','cat',shlex.quote(paths[0]))
                if (pattern.endswith('.pdf') and data.startswith(b'%PDF-') and b'%%EOF' in data[-1024:]
                    or pattern.endswith('.xlsx') and data.startswith(b'PK') and b'PK\x05\x06' in data[-1024:]):
                    return data
            time.sleep(.5)
        raise AssertionError(f'No verified {pattern} in {folder}')

    def save_picker():
        try:
            tap('@Show roots', attempts=1)
            tap('Downloads', attempts=2)
        except AssertionError:
            pass
        for _ in range(12):
            node = next((n for n in dom() if n.get('enabled') == 'true' and
                         (n.get('text', '').casefold() == 'save' or
                          n.get('resource-id', '').endswith(':id/action_menu_save'))), None)
            if node is not None:
                a.press(node)
                return
        raise AssertionError('No Save action in DocumentsUI')

    def workbook(data):
        with zipfile.ZipFile(io.BytesIO(data)) as book:
            assert book.testzip() is None and 'xl/workbook.xml' in book.namelist()
            return b' '.join(book.read(n) for n in book.namelist() if n.endswith('.xml'))

    def report():
        a.login('admin')
        a.scroll_tap('#menu_6_reports')
        a.scroll_tap('#rbScopeTeacher')
        a.scroll_tap('#btnFetchFinancialSummary')
        a.scroll_find('لطفاً یک مربی را انتخاب کنید')
        a.scroll_tap('#rbScopeInstitute', up=False)
        a.scroll_tap('#btnFetchFinancialSummary')
        key = a.token(a.ADMIN)
        day = a.sql('SELECT date FROM transactions WHERE id=661')[0][0]
        year, month, _ = day.split('/')
        expected = api(f'/reports/financial_summary?user_type=institute&year={year}&month={month}', key)['monthly']
        assert expected == {'total': 0, 'collected': 12_345_670, 'uncollected': 0}
        for selector, metric in (('tvMonthlyTotal','total'),('tvMonthlyCollected','collected'),('tvMonthlyUncollected','uncollected')):
            a.scroll_find(f'#{selector}={expected[metric]:,} تومان')
        a.scroll_tap('#btnExportFinancial')
        find('~'+year+'/'+month)
        tap('#button1')
        data = download('financial_report_*.xlsx', f'/sdcard/Android/data/{APP}/files')
        assert b'12345670' in workbook(data)
        # Do not select a share target. Return from the Android chooser if it opened.
        for _ in range(5):
            if any(n.get('package', '') not in (APP, 'com.android.systemui') for n in dom()):
                back()
                break
        a.scroll_find('#etStudentSearchName')
        a.field('#etStudentSearchName', '0001112228')
        a.scroll_tap('#btnSearchStudentStatement')
        a.scroll_find('~'+a.STUDENT)
        a.scroll_find('#tvStatementPaid=12,345,670 تومان')
        pic = a.record(1)
        a.scroll_tap('#btnStatementPay')
        find('#tvInvoicePageTitle')
        assert a.sql('SELECT count(*) FROM transactions WHERE student_id=621') == [(1,)]
        return pic

    def chart_series(a):
        label = find('#tvChartRange').get('text', '')
        start, end = label.split(': ', 1)[1].split(' تا ')
        return api(f'/reports/chart-data?start_date={start}&end_date={end}', a.token(a.ADMIN))

    def charts():
        a.login('admin')
        a.drawer('آمار نموداری')
        a.scroll_tap('#btnFilterWeek', up=False)
        find('#btnChartTextDetails', attempts=12)
        find('#tvChartIncomeNote=مبلغ وصولی گزارش‌شده برای این بازه صفر است.')
        weekly = chart_series(a)
        assert weekly['income_chart'] and all(x['amount'] == 0 for x in weekly['income_chart'])
        assert weekly['attendance_trend'] == []
        a.scroll_tap('#btnChartTextDetails', up=False)
        tap('حضور و غیاب')
        find('~داده‌ای برای نمایش در این بازه وجود ندارد')
        tap('#button1')
        a.scroll_tap('#btnFilterQuarter', up=False)
        quarter = chart_series(a)
        receipts, = [x for x in quarter['income_chart'] if x['amount']]
        assert receipts['amount'] == 12_345_670
        find('#btnChartTextDetails', attempts=12)
        find('~محور مبلغ: تومان')
        tap('#btnChartTextDetails')
        tap('روند وصول نقدی')
        find('~12,345,670')
        find('~'+receipts['day'])
        pic = a.record(2)
        tap('نوع داده')
        tap('حضور و غیاب')
        find('~100.0')
        return pic

    def analytics_node(target, toward_bottom=True):
        for direction in (toward_bottom, not toward_bottom):
            previous = None
            for _ in range(20):
                nodes = dom()
                match = next((n for n in nodes if predicate(target)(n) and n.get('enabled') == 'true'), None)
                if match is not None:
                    return match
                view = next(n for n in nodes if n.get('class') == 'android.widget.ScrollView' and n.get('package') == APP)
                labels = tuple((n.get('text'), n.get('bounds')) for n in nodes if n.get('text'))
                if labels == previous:
                    break
                previous = labels
                x1, y1, x2, y2 = a.bounds(view)
                x = str((x1 + x2) // 2)
                center = (y1 + y2) // 2
                step = (y2 - y1) // 9
                start, end = (center + step, center - step) if direction else (center - step, center + step)
                shell('input', 'swipe', x, str(start), x, str(end), '570')
        return find(target, attempts=2, enabled=True)

    def analytics():
        a.login('admin')
        a.scroll_tap('#menu_6_reports')
        tap('#btnOpenAnalyticalReports')
        find('~زمان تهیه')
        day = a.sql('SELECT date FROM transactions WHERE id=661')[0][0]
        key = a.token(a.ADMIN)
        query = f'start={day}&end={day}'
        reports = {tab: api(f'/analytics/reports/{tab}?{query}', key) for tab in ('class', 'teacher', 'finance')}
        for selector in ('#analyticsStart', '#analyticsEnd'):
            analytics_node(selector, toward_bottom=False)
            a.field(selector, day, replace=True)
        a.press(analytics_node('#analyticsApply', toward_bottom=False))
        scope = day + ' تا ' + day
        find('~'+scope)
        for tab, title in (('class', None), ('teacher', 'معلم'), ('finance', 'مالی')):
            if title:
                a.press(analytics_node(title, toward_bottom=False))
                find('~'+scope)
            first_metric = reports[tab]['metrics'][0]
            analytics_node('#analyticsMetricTitle='+first_metric['title'], toward_bottom=False)
        metrics = {m['key']: m for m in reports['finance']['metrics']}
        assert metrics['receipts']['total'] == 12_345_670 and metrics['closing_debt']['total'] == 0
        a.press(analytics_node('#analyticsMetricDetails=ردیف‌ها: 1'))
        witness = find('#message')
        visible = number_text(witness)
        assert scope in visible and 'رسید 661' in visible and '12,345,670' in visible, visible
        pic = a.record(3)
        back()
        a.press(analytics_node('#analyticsExcel'))
        save_picker()
        assert b'12345670' in workbook(download('analytics-finance-*.xlsx'))
        a.press(analytics_node('#analyticsPdf'))
        save_picker()
        download('analytics-finance-*.pdf')
        return pic

    def alerts():
        a.login('admin')
        key = a.token(a.ADMIN)
        alerts = api('/audit/suspicious_patterns', key)
        alert, = [x for x in alerts if x['entity_id'] == 671]
        a.scroll_tap('#menu_14_audit')
        find(f'~{len(alerts)} هشدار')
        a.scroll_tap('#btnAuditAlertDetails')
        find('~02:15')
        find('~00:00 تا 05:00')
        find('~'+a.COURSE)
        pic = a.record(4)
        tap('#button1')
        tap('#btnAuditRefresh')
        find(f'~{len(alerts)} هشدار')
        assert len(api('/audit/suspicious_patterns', key)) == len(alerts)
        assert ('02:15' in alert['description'] and
                a.sql('SELECT time FROM session_logs WHERE id=671') == [('02:15',)])
        restricted = a.token('09129999802')
        for path in ('/audit/suspicious_patterns', '/audit-trail/logs'):
            try:
                api(path, restricted)
            except HTTPError as error:
                assert error.code == 403
            else:
                raise AssertionError(f'Secretary was able to access {path}')
        a.login('secretary')
        for target in ('#menu_14_audit', '#menu_16_dashboard'):
            assert not any(predicate(target)(node) for node in dom())
        return pic

    def trail():
        a.login('admin')
        a.drawer('داشبورد مدیریت')
        a.scroll_tap('#btnDashboardAuditTrail')
        tap('#btnAuditToggleFilters')
        find('#etAuditEntityId')
        a.field('#etAuditEntityId', '661')
        tap('#btnAuditTrailRefresh')
        rows = api('/audit-trail/logs?entity_id=661', a.token(a.ADMIN))['logs']
        assert [row['id'] for row in rows] == [682, 681]
        assert rows[0]['actor_source'] == 'audit_context'
        a.scroll_tap('#cardAuditLog', '#rvAuditTrail')
        find('#tvAuditDiffBefore')
        assert '56000' in number_text(find('#tvAuditDiffBefore')).replace(',', '')
        assert '66000' in number_text(find('#tvAuditDiffAfter')).replace(',', '')
        find('~09129999801')
        pic = a.record(5)
        tap('#button1')
        tap('#btnAuditToggleFilters')
        find('#etAuditEntityId')
        a.field('#etAuditEntityId', '999991', replace=True)
        tap('#btnAuditTrailRefresh')
        find('#tvAuditTrailEmpty')
        return pic

    return [(1,'Financial report scope, totals, workbook, and statement handoff',report),
            (2,'Chart zero and large data across date ranges, with textual series',charts),
            (3,'Three analytical tabs, Jalali range, detail, XLSX and PDF',analytics),
            (4,'Read-only audit alert details and refresh',alerts),
            (5,'Audit trail filtered provenance, latest diff and empty state',trail)]
