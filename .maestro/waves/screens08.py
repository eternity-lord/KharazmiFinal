"""Android reporting, chart and read-only audit journeys on synthetic data."""
import io
import shlex
import time
import zipfile

from acceptance_helpers import APP, api, back, dom, find, predicate, shell, tap


def cases(a):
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
        a.drawer('گزارش‌گیری')
        a.scroll_tap('#rbScopeTeacher')
        a.scroll_tap('#btnFetchFinancialSummary')
        a.scroll_find('لطفاً یک مربی را انتخاب کنید')
        a.scroll_tap('#rbScopeInstitute', up=False)
        a.scroll_tap('#btnFetchFinancialSummary')
        key = a.token(a.ADMIN)
        day = a.sql('SELECT date FROM transactions WHERE id=661')[0][0]
        year, month, _ = day.split('/')
        expected = api(f'/reports/financial_summary?user_type=institute&year={year}&month={month}', key)['monthly']
        for selector, metric in (('tvMonthlyTotal','total'),('tvMonthlyCollected','collected'),('tvMonthlyUncollected','uncollected')):
            a.scroll_find(f'#{selector}={expected[metric]:,} تومان')
        a.scroll_tap('#btnExportFinancial', up=False)
        find('~'+year+'/'+month)
        tap('#button1')
        data = download('financial_report_*.xlsx', f'/sdcard/Android/data/{APP}/files')
        workbook(data)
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

    def charts():
        a.login('admin')
        a.drawer('آمار نموداری')
        a.scroll_tap('#btnFilterWeek', up=False)
        a.scroll_find('#tvChartIncomeNote=مبلغ وصولی گزارش‌شده برای این بازه صفر است.')
        assert not any(predicate('#barChart')(n) for n in dom())
        a.scroll_tap('#btnFilterMonth', up=False)
        a.scroll_find('~محور مبلغ: تومان')
        a.scroll_tap('#btnChartTextDetails', up=False)
        tap('روند وصول نقدی')
        find('~12,345,670')
        pic = a.record(2)
        tap('نوع داده')
        tap('حضور و غیاب')
        find('~100.0')
        return pic

    def analytics():
        a.login('admin')
        a.drawer('گزارش‌های تحلیلی')
        find('~زمان تهیه')
        day = a.sql('SELECT date FROM transactions WHERE id=661')[0][0]
        a.field('#analyticsStart', day, replace=True)
        a.scroll_tap('#analyticsApply')
        a.scroll_find('~'+day, up=False)
        a.scroll_tap('#analyticsMetricDetails')
        find('~زمان تهیه')
        back()
        for tab in ('معلم', 'مالی'):
            a.scroll_tap(tab, up=False)
            find('~زمان تهیه')
        pic = a.record(3)
        a.scroll_tap('#analyticsExcel')
        save_picker()
        workbook(download('analytics-finance-*.xlsx'))
        a.scroll_tap('#analyticsPdf')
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
        find('~'+a.COURSE)
        pic = a.record(4)
        tap('#button1')
        tap('#btnAuditRefresh')
        find(f'~{len(alerts)} هشدار')
        assert len(api('/audit/suspicious_patterns', key)) == len(alerts)
        assert a.sql('SELECT time FROM session_logs WHERE id=671') == [(alert['description'].split('ساعت ثبت جلسه ')[1].split()[0],)]
        return pic

    def trail():
        a.login('admin')
        a.drawer('داشبورد مدیریت')
        a.scroll_tap('#btnDashboardAuditTrail')
        tap('#btnAuditToggleFilters')
        a.scroll_find('#etAuditEntityId')
        a.field('#etAuditEntityId', '661')
        a.scroll_tap('#btnAuditTrailRefresh')
        a.scroll_tap('#tvAuditLogAction', '#rvAuditTrail')
        find('#tvAuditDiffBefore')
        assert '56000' in find('#tvAuditDiffBefore').get('text','').replace(',', '')
        assert '66000' in find('#tvAuditDiffAfter').get('text','').replace(',', '')
        pic = a.record(5)
        tap('#button1')
        tap('#btnAuditToggleFilters')
        a.scroll_find('#etAuditEntityId')
        a.field('#etAuditEntityId', '999991', replace=True)
        a.scroll_tap('#btnAuditTrailRefresh')
        find('#tvAuditTrailEmpty')
        return pic

    return [(1,'Financial report scope, totals, workbook, and statement handoff',report),
            (2,'Chart zero and large data across date ranges, with textual series',charts),
            (3,'Three analytical tabs, Jalali range, detail, XLSX and PDF',analytics),
            (4,'Read-only audit alert details and refresh',alerts),
            (5,'Audit trail filtered provenance, latest diff and empty state',trail)]
