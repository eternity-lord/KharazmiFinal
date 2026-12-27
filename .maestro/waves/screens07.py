"""Native finance journeys with synthetic receipts and no outbound messages."""
import io
import shlex
import zipfile
import time

from openpyxl import load_workbook

from acceptance_helpers import APP, api, back, dom, find, predicate, shell, tap


def cases(a):
    def wait_sql(sql, expected):
        for _ in range(30):
            if a.sql(sql) == expected:
                return
            time.sleep(.4)
        raise AssertionError(f'{sql}: expected {expected!r}, found {a.sql(sql)!r}')

    def visible(target):
        return any(predicate(target)(node) for node in dom())

    def open_class_finance(code):
        tap('مالی و شهریه')
        for up in (True, False):
            for _ in range(8):
                nodes = dom()
                row = next((n for n in nodes if code in n.get('text', '')
                            and n.get('class', '').endswith('Button') and n.get('clickable') == 'true'
                            and a.bounds(n)[3] - a.bounds(n)[1] >= 36), None)
                if row is not None:
                    a.press(row)
                    return
                viewport = find('#profileScroll')
                x1,y1,x2,y2 = a.bounds(viewport)
                x = str(x1+max(20, (x2-x1)//25))
                low, high = str(y1+(y2-y1)*3//4), str(y1+(y2-y1)//2)
                shell('input', 'swipe', x, low if up else high, x, high if up else low, '440')
        raise AssertionError(f'Class finance button missing for {code}')

    def finance():
        a.login('admin')
        a.scroll_tap('#menu_3_students')
        tap(a.STUDENT)
        find('#tvProfileName='+a.STUDENT)
        open_class_finance('WAVETEST611')
        find('~100,000 تومان')
        a.scroll_find('~FinanceTargetPayment')
        assert not visible('~FinanceOtherClass')
        back()
        open_class_finance('100612')
        find('~270,000 تومان')
        key = a.token(a.ADMIN)
        api('/finance/class-credit-refunds', key, {'receipt_id': 663, 'amount': 20_000,
            'reason': 'Fixture partial refund', 'operation_key': 'screens07-refund-fixture'})
        tap('#btnClassFinanceRefresh')
        find('~250,000 تومان')
        wait_sql('SELECT amount FROM class_credit_refunds WHERE receipt_id=663', [(20000,)])
        a.scroll_find('~FinanceOtherClass')
        a.scroll_find('~مبلغ باقی‌ماندهٔ حواله بعد از استرداد: 250,000 تومان')
        assert not visible('~FinanceTargetPayment')
        return a.record(1)

    def invoice():
        a.login('admin')
        a.scroll_tap('#menu_9_quick_invoice')
        a.field('#etSearch', '0001112228')
        tap('~'+a.STUDENT)
        tap('~WAVETEST611')
        # The class-status response selects the institute wallet when only its share is due.
        a.scroll_find('#etAmount=100000')
        a.field('#etAmount', '42000', replace=True)
        a.scroll_tap('#btnSubmit')
        find('#tvInvoiceReviewTotal=مبلغ نهایی: 42,000 تومان')
        find('~'+a.COURSE)
        find('~کیف پول هدف: آموزشگاه')
        tap('#button2')
        query = 'SELECT enrollment_id, amount, target_wallet FROM transactions WHERE student_id=621 AND amount=42000'
        assert a.sql(query) == []
        a.scroll_tap('#btnSubmit')
        tap('#button1')
        wait_sql(query, [(631, 42000, 'institute')])
        find('#tvReceiptSuccessTitle=حواله ثبت شد')
        find('#tvReceiptAmount=42,000 تومان')
        find('#btnClose')
        assert not visible('#tvReceiptDetails')
        pic = a.record(2)
        tap('#btnReceiptDetails')
        a.scroll_find('#tvReceiptDetails', '#receiptScroll')
        find('#btnClose')
        a.scroll_tap('#btnReceiptDetails', '#receiptScroll', up=False)
        assert not visible('#tvReceiptDetails')
        a.scroll_tap('#btnSaveAsPdf', '#receiptScroll')
        for _ in range(30):
            paths = shell('ls', '-1', '/sdcard/Download/*.pdf', '2>/dev/null', '||', 'true').strip().splitlines()
            if paths and paths[0].startswith('/sdcard/Download/'):
                pdf = a.adb('exec-out', 'cat', shlex.quote(paths[0]))
                if pdf.startswith(b'%PDF-') and b'%%EOF' in pdf[-1024:]:
                    break
            time.sleep(.4)
        else:
            raise AssertionError('Receipt PDF was not downloaded')
        assert a.sql(query) == [(631, 42000, 'institute')]
        return pic

    def transactions():
        a.login('admin')
        a.scroll_tap('#menu_remittance_management')
        a.field('#etTransactionSearch', 'FinanceTargetPayment')
        find('~FinanceTargetPayment')
        a.scroll_tap('#btnDelete', '#rvReport')
        find('~انتقال بانکی انجام نمی‌دهد')
        tap('#button2')
        assert a.sql('SELECT wallet_institute FROM students WHERE id=621') == [(-100000,)]
        assert a.sql('SELECT is_deleted FROM transactions WHERE id=662') == [(0,)]
        a.scroll_tap('#btnDelete', '#rvReport')
        pic = a.record(3)
        tap('#button1')
        wait_sql('SELECT is_deleted, is_reversed FROM transactions WHERE id=662', [(0, 1)])
        wait_sql("SELECT amount FROM transactions WHERE type='reversal' AND enrollment_id=631", [(-50000,)])
        wait_sql('SELECT wallet_institute FROM students WHERE id=621', [(-150000,)])
        assert a.sql('SELECT amount, is_deleted FROM transactions WHERE id=663') == [(70000, 0)]
        return pic

    def debtors():
        a.login('admin')
        a.drawer('داشبورد مدیریت')
        a.scroll_tap('#btnDashboardDebtors')
        find('#tvDebtorsSummary')
        a.field('#etDebtorsSearch', '999991')
        tap('#btnDebtorsSearch')
        find('~0 بدهکار')
        a.scroll_tap('#btnDebtorsRefresh', '#debtorsControls', up=False)
        find('~جمع بدهی:')
        assert '170,000' in find('#tvDebtorsSummary').get('text', '')
        assert a.STUDENT in find('#tvDebtorName').get('text', '')
        # The weighted RecyclerView can be short; a long swipe skips the actions.
        for _ in range(8):
            nodes = dom()
            action = next((n for n in nodes if predicate('#btnOpenDebtorProfile')(n)
                           and a.bounds(n)[3] - a.bounds(n)[1] >= 30), None)
            if action is not None:
                a.press(action)
                break
            x1,y1,x2,y2 = a.bounds(find('#rvDebtors'))
            x = str(x1+(x2-x1)//11)
            mid = (y1+y2)//2
            step = max(32, (y2-y1)//12)
            shell('input', 'swipe', x, str(mid+step), x, str(mid-step), '600')
        else:
            raise AssertionError('Debtor profile action not reached inside the result list')
        find('#tvProfileName='+a.STUDENT)
        back()
        old = a.sql('SELECT count(*) FROM sms_logs')
        a.scroll_tap('#btnDebtorsSms', '#debtorsControls')
        tap('~'+a.STUDENT)
        tap('#button1')
        find('~برای پیگیری وضعیت شهریه')
        pic = a.record(4)
        tap('لغو')
        assert a.sql('SELECT count(*) FROM sms_logs') == old
        return pic

    def dunning():
        a.login('admin')
        a.scroll_tap('#menu_15_dunning')
        find('~سررسید:')
        find('#tvDunningSelection=0 انتخاب‌شده از 1 پیش‌نویس')
        old = a.sql('SELECT count(*) FROM sms_logs')
        assert find('#fabSend').get('enabled') == 'false'
        tap('#btnSelectAll')
        find('#fabSend', enabled=True)
        tap('#btnDeselectAll')
        assert find('#fabSend').get('enabled') == 'false'
        a.scroll_tap('#cbSelect', '#rvDunningDrafts')
        tap('#fabSend')
        find('~09129999622')
        pic = a.record(5)
        tap('لغو')
        assert a.sql('SELECT count(*) FROM sms_logs') == old
        return pic

    def share():
        a.login('admin')
        a.drawer('تنظیم سهم آموزشگاه')
        find('#et1=25000')
        a.field('#et1', '0', replace=True)
        a.scroll_tap('#btnSaveShare')
        find('مرور مبلغ قبلی و جدید')
        assert a.sql('SELECT count_1 FROM institute_shares') == [(25000,)]
        tap('#button2')
        a.scroll_find('#et1', up=False)
        a.field('#et1', '26500', replace=True)
        a.scroll_tap('#btnSaveShare')
        find('~26,500')
        pic = a.record(6)
        tap('#button1')
        wait_sql('SELECT count_1, count_2 FROM institute_shares', [(26500, 30000)])
        a.drawer('تنظیم سهم آموزشگاه')
        find('#et1=26500')
        return pic

    def rate():
        wallet_query = 'SELECT wallet_teacher,wallet_institute,wallet_balance FROM students WHERE id=621'
        balance = a.sql(wallet_query)
        a.login('admin')
        a.publish_rate()
        assert a.sql('SELECT branch_id FROM rate_advice') == a.sql('SELECT branch_id FROM users WHERE id=801')
        a.login('teacher')
        find('~KharazmiRateAdvice')
        find('~125,000')
        find('~فقط برای اطلاع‌رسانی')
        pic = a.record(7)
        tap('دیگر نشان نده')
        a.scroll_tap('#btnTeacherRateAdvice', up=False)
        find('~KharazmiRateAdvice')
        assert a.sql(wallet_query) == balance
        assert a.sql('SELECT teacher_session_price FROM courses WHERE id=611') == [(100000,)]
        return pic

    def transaction_actions():
        a.login('admin')
        a.scroll_tap('#menu_remittance_management')
        a.field('#etTransactionSearch', 'FinanceOtherClass')
        find('~FinanceOtherClass')
        receipt_sql = 'SELECT amount, remittance_number, enrollment_id FROM transactions WHERE id=663'
        wallet_sql = 'SELECT wallet_institute FROM students WHERE id=621'
        original_wallet = a.sql(wallet_sql)
        a.scroll_tap('#btnEdit', '#rvReport')
        find('#etTransactionAmount=70000')
        a.field('#etTransactionAmount', '82000', replace=True)
        tap('#button2')
        assert a.sql(receipt_sql) == [(70000, 700663, 632)]
        assert a.sql(wallet_sql) == original_wallet
        a.scroll_tap('#btnEdit', '#rvReport')
        a.field('#etTransactionAmount', '82000', replace=True)
        tap('#button1')
        wait_sql(receipt_sql, [(82000, 700663, 632)])
        wait_sql(wallet_sql, [(original_wallet[0][0] + 12000,)])
        a.scroll_find('#tvReceiptAmount=82,000 تومان', '#receiptScroll')
        a.scroll_find('~700663', '#receiptScroll', up=False)
        a.scroll_tap('#btnClose', '#receiptScroll')
        a.scroll_tap('#btnPrint', '#rvReport')
        a.scroll_find('#tvReceiptAmount=82,000 تومان', '#receiptScroll')
        a.scroll_find('~700663', '#receiptScroll', up=False)
        a.scroll_tap('#btnClose', '#receiptScroll')
        tap('#btnExportExcel')
        files = f'/sdcard/Android/data/{APP}/files'
        for _ in range(30):
            paths = shell('ls', '-1', files + '/transactions_payments_*.xlsx', '2>/dev/null', '||', 'true').splitlines()
            if paths and paths[0].startswith(files + '/'):
                payload = a.adb('exec-out', 'cat', shlex.quote(paths[0]))
                if zipfile.is_zipfile(io.BytesIO(payload)):
                    break
            time.sleep(.5)
        else:
            raise AssertionError('The Export Excel action did not save a complete workbook')
        workbook = load_workbook(io.BytesIO(payload), read_only=True)
        try:
            rows = list(workbook.active.values)[1:]
            assert len(rows) == 1, 'Excel export did not preserve the search filter'
            assert (rows[0][0], rows[0][3], rows[0][-1]) == (663, 82000, 'FinanceOtherClass')
        finally:
            workbook.close()
        if not visible('#btnExportPdf'):
            back()
        tap('#btnExportPdf')
        for _ in range(10):
            if any('printspooler' in node.get('package', '') for node in dom()):
                break
        else:
            raise AssertionError('The PDF export did not open the Android print preview')
        capture = a.record(8)
        back()
        assert a.sql(receipt_sql) == [(82000, 700663, 632)]
        assert a.sql(wallet_sql) == [(original_wallet[0][0] + 12000,)]
        return capture

    return [(1, 'Class finance, class isolation and refresh', finance),
            (2, 'Invoice review cancel, post, and native receipt PDF', invoice),
            (3, 'Transaction filter and confirmed wallet reversal', transactions),
            (4, 'Debtors filter, profile and unsent reminder', debtors),
            (5, 'Overdue drafts, selected recipients and cancellation', dunning),
            (6, 'Share amounts review, cancel, save and reload', share),
            (7, 'Rate publication, teacher display and unchanged ledger', rate),
            (8, 'Receipt edit cancel and save, reprint, filtered Excel and Android PDF preview', transaction_actions)]
