"""Round 10 UI, isolated messaging data; never send a real SMS or push."""
from acceptance_helpers import APP, _bridge as gap, back, dom, find, predicate, shell, tap, text


def cases(a):
    def has(target):
        return any(predicate(target)(node) for node in dom())

    def chat():
        a.drawer('خوارزمی‌گپ')
        gap.admin_chat()
        a.field('#etComposeMessage', 'Fixture10Draft')
        gap.inbox()
        gap.search('GapAdminHello')
        tap('#tvConvLastMessage=GapAdminHello')
        find('#etComposeMessage=Fixture10Draft')
        assert a.sql("SELECT COUNT(*) FROM messages WHERE body='Fixture10Draft'") == [(0,)]
        gap.inbox()
        gap.clear_search()
        gap.group()
        gap.attach_png()
        gap.inbox()
        gap.admin_broadcast()
        find('#tvGapReadOnly')
        assert not any(has(control) for control in ('#etComposeMessage', '#btnGapAttach', '#btnSendMessage'))
        picture = a.record(1)
        admin = a.token(a.ADMIN)
        teacher = a.token(a.TEACHER)
        rows = a.api('/messages/conversations?gap=true', admin)
        assert sorted(row['type'] for row in rows) == ['broadcast', 'group', 'private']
        group, = [row for row in rows if row['type'] == 'group']
        direct, = [row for row in rows if row['type'] == 'private']
        history = a.api(f"/messages/conversations/{group['id']}/history?gap=true", teacher)
        assert len(history) == 2 and history[0]['body'] == 'GapGroupHello' and history[1]['attachment'], history
        assert a.sql('SELECT COUNT(*) FROM conversation_participants WHERE conversation_id=' + str(group['id'])) == [(3,)]
        teacher_rows = a.api('/messages/conversations?gap=true', teacher)
        assert next(row for row in teacher_rows if row['id'] == direct['id'])['unread_count'] == 1
        assert all(contact['role'] == 'admin' for contact in a.api('/messages/contacts', teacher))
        assert a.sql("SELECT COUNT(*) FROM messages WHERE body='GapSyntheticBroadcast'") == [(1,)]
        return picture

    def notifications():
        a.drawer('اعلان‌ها')
        find('خوانده‌نشده: 2')
        assert not has('Fixture10OtherAccount')
        tap('#btnFilterNotifs')
        tap('خوانده‌نشده')
        assert not has('Fixture10AlreadyRead')
        tap('#tvNotifTitle=Fixture10PaymentNotice')
        tap('علامت‌گذاری به‌عنوان خوانده‌شده')
        find('خوانده‌نشده: 1', attempts=10)
        assert a.sql('SELECT is_read FROM notifications WHERE id=732') == [(1,)]
        assert not has('Fixture10PaymentNotice')
        tap('#tvNotifTitle=Fixture10GapNotice')
        tap('خوارزمی‌گپ')
        find('Fixture10NoticeDestination', attempts=12)
        gap.inbox()
        back()
        find('#btnGapPush', attempts=12)
        tap('#btnGapPush')
        find('~تحویل اعلان به گوشی را تأیید نمی‌کند')
        tap('اجازهٔ اعلان گوشی')
        tap('Allow')
        find('#btnGapPush')
        assert 'android.permission.POST_NOTIFICATIONS: granted=true' in shell('dumpsys', 'package', APP)
        if has('خوانده‌نشده: 1'):
            tap('#btnMarkAllRead')
            tap('لغو')
            find('خوانده‌نشده: 1')
            tap('#btnMarkAllRead')
            tap('علامت‌گذاری همه')
        find('خوانده‌نشده: 0', attempts=10)
        find('اعلانی با این فیلتر وجود ندارد')
        assert a.sql('SELECT id,is_read FROM notifications WHERE id BETWEEN 731 AND 734 ORDER BY id') == [
            (731, 1), (732, 1), (733, 1), (734, 0)]
        assert a.sql('SELECT COUNT(*) FROM device_tokens') == [(0,)]
        return a.record(2)

    def sms():
        before = a.sql('SELECT id,message_text,sent_count FROM sms_logs ORDER BY id')
        a.drawer('پیامک')
        tap('#acTarget')
        tap('لغو')
        find('#acTarget=شمارهٔ دلخواه')
        tap('#acTarget')
        tap('همهٔ دانش‌آموزان')
        find('#acTarget=همهٔ دانش‌آموزان')
        a.field('#etMessage', 'Fixture10SmsPreview')
        # Swiping the center of the screen can gesture-type into the native
        # keyboard. Keep the gesture in the compose scroll view's edge gutter.
        for _ in range(8):
            if has('#btnSendSms'):
                break
            a.close_ime()
            x1, y1, x2, y2 = a.bounds(find('#llSendSmsContainer'))
            x = str(x1+12)
            shell('input', 'swipe', x, str(y1+(y2-y1)*3//4), x, str(y1+(y2-y1)//3), '500')
        tap('#btnSendSms')
        find('~2 قابل انتخاب، 0 بدون شمارهٔ معتبر')
        tap('~هنرجو آزمایشی')
        tap('~هنرجوی دوم آزمایشی')
        tap('#button1')
        find('پیش‌نویس‌های بازشده: 0 از 2')
        tap('~هنرجو آزمایشی')
        preview = find('~Fixture10SmsPreview').get('text', '')
        assert 'Fixture10SmsPreview' in preview.split('\n'), preview
        find('~09129999621')
        picture = a.record(3)
        tap('باز کردن پیش‌نویس')
        for _ in range(8):
            if any(n.get('package') != APP and ('messag' in n.get('package', '') or
                   n.get('package') in ('android', 'com.android.intentresolver')) for n in dom()):
                break
        else:
            raise AssertionError('No system SMS composer or chooser opened')
        # Never tap a send action in the native app. Google Messages may
        # return to its inbox (with a Draft) before returning to Kharazmi.
        queue = 'پیش‌نویس‌های بازشده: 1 از 2'
        for _ in range(6):
            nodes = dom()
            if any(predicate(queue)(node) for node in nodes):
                break
            if any(node.get('package') == APP for node in nodes):
                break
            external = {'com.android.systemui', 'com.google.android.inputmethod.latin'}
            assert any(node.get('package') not in external and not node.get('package', '').endswith('launcher')
                       for node in nodes), 'The emulator left the SMS composer before returning to Kharazmi'
            back()
        find(queue, attempts=5)
        tap('لغو')
        tap('تاریخچه', attempts=10)
        a.scroll_find('~Fixture10HistoricalSms', '#rvSmsHistory')
        a.scroll_find('~مخاطبان گزارش‌شده: 2', '#rvSmsHistory')
        assert a.sql('SELECT id,message_text,sent_count FROM sms_logs ORDER BY id') == before
        return picture

    def automation():
        a.drawer('قوانین و یادآورها')
        tap('#btnAutomationCreate')
        tap('قسط معوق')
        a.press(next(node for node in dom() if node.get('class') == 'android.widget.EditText'))
        text('Fixture10Rule')
        find('Fixture10Rule')
        a.close_ime()
        # Overdue installments are a fixed condition; there is no threshold
        # editor and the app saves the default value of one.
        tap('ذخیره قانون')
        find('~Fixture10Rule')
        assert a.sql("SELECT condition_type,threshold,active FROM automation_rules WHERE name='Fixture10Rule'") == [
            ('installment_overdue', 1.0, 0)]
        tap('~Fixture10Rule')
        tap('فعال کردن')
        tap('#button1')
        find('~Fixture10Rule')
        assert a.sql("SELECT active FROM automation_rules WHERE name='Fixture10Rule'") == [(1,)]
        original = 'یادآوری آزمایشی قسط'
        counts = 'SELECT (SELECT COUNT(*) FROM automation_logs), (SELECT COUNT(*) FROM sms_logs), (SELECT COUNT(*) FROM notifications)'
        snapshot = a.sql(counts)
        tap('~'+original)
        tap('پیش‌نمایش اثر')
        find('~تعداد موارد فعلی: 1')
        find('~پیش‌نمایش هیچ اقدامی ثبت نکرد')
        assert a.sql(counts) == snapshot
        picture = a.record(4)
        tap('لغو')
        tap('~'+original)
        tap('۳۰ رخداد آخر قانون')
        find('~هنوز رخدادی')
        assert a.sql(counts) == snapshot == [(0, 0, 0)]
        tap('#button1')
        tap('~'+original)
        tap('پیش‌نمایش اثر')
        tap('اجرای همین قانون')
        find('~تعداد اقدامات ثبت‌شده: 1')
        assert a.sql(counts) == [(2, 0, 0)]  # draft plus explicit-run audit row
        draft, summary = a.sql('SELECT details FROM automation_logs WHERE rule_id=651 ORDER BY id')
        assert 'پیش‌نویس پیامک؛ ارسال نشده' in draft[0]
        assert 'اجرای دستی' in summary[0]
        tap('#button1')
        tap('~'+original)
        tap('۳۰ رخداد آخر قانون')
        find('~پیش‌نویس پیامک؛ ارسال نشده')
        return picture

    return [(1, 'Gap private draft, group attachment, search, and broadcast', chat),
            (2, 'Notification filters, read counts, chat destination and native permission', notifications),
            (3, 'SMS group count, native draft without sending, and legacy history', sms),
            (4, 'Automation rule form, activation, dry run and empty history', automation)]
