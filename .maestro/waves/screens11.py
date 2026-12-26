"""Settings, institute configuration, help and catalog on synthetic accounts."""
from xml.etree import ElementTree

from acceptance_helpers import APP, back, dom, find, predicate, shell, tap


def cases(a):
    def has(target):
        return any(predicate(target)(node) for node in dom())

    def settings():
        a.login('admin', remember=True)
        assert a.api('/updates/status?channel=redesign')['android'] is None

        def stored_entries():
            xml = shell('run-as', APP, 'cat', 'shared_prefs/SecureLoginCreds.xml')
            assert a.PASSWORD not in xml and a.ADMIN not in xml
            return {node.get('name') for node in ElementTree.fromstring(xml)
                    if not (node.get('name') or '').startswith('__androidx_security_')}

        logged_in = stored_entries()
        assert len(logged_in) == 3  # remembered mobile, remembered password, session token
        a.drawer('تنظیمات')
        find('#tvAppVersion')
        picture = a.record(1)
        tap('#btnTeacherCredentials')
        find('#etSearchTeacher')
        back()
        tap('#btnChangePass')
        find('#etNewPass')
        tap('#button2')
        tap('#btnChangeMobile')
        find('#etNewMobile')
        tap('#button2')
        tap('#btnSettingsInstitute')
        find('#btnInstituteSectionJump')
        back()
        a.scroll_tap('#btnAbout')
        find('~سیستم مدیریت آموزشگاه خوارزمی')
        tap('#button1')
        query = "SELECT COUNT(*) FROM user_sessions WHERE user_id=801"
        sessions = a.sql(query)
        a.scroll_tap('#btnLogout')
        tap('#button2')
        assert a.sql(query) == sessions and sessions == [(1,)]
        a.scroll_tap('#btnLogout')
        tap('#button1')
        # After finishAffinity, relaunch without clearing storage.
        for _ in range(10):
            if a.sql(query) == [(0,)]:
                break
            dom()
        assert a.sql(query) == [(0,)]
        shell('am', 'start', '-n', f'{APP}/.LoginActivity')
        find('#etMobile', attempts=10)
        remembered = stored_entries()
        assert len(remembered) == 2 and remembered < logged_in
        a.login('secretary')
        a.drawer('تنظیمات')
        find('#btnChangePass')
        assert not has('#btnTeacherCredentials') and not has('#btnSettingsInstitute')
        return picture

    def institute():
        a.drawer('تنظیمات آموزشگاه')

        def jump(label, control):
            tap('#btnInstituteSectionJump')
            tap(label)
            return find(control, attempts=8)

        for label, control in [('هویت و راه‌های تماس', '#etName'),
                               ('کلاس زنده و دسترسی معلمان', '#switchInstituteTeachers'),
                               ('هشدار تسویه', '#etTeacherSettlementAlertDays'),
                               ('لوگوی آموزشگاه', '#btnInstituteLogo')]:
            jump(label, control)
        tap('#btnInstituteLogo')
        find('انتخاب از گالری')
        back()
        baseline = a.sql('SELECT * FROM institute_settings ORDER BY id LIMIT 1')
        jump('اطلاعات چاپی صورت‌حساب', '#etInstituteFooter')
        a.press(a.print_control('#btnInstitutePrintPreview'))
        find('~نمونهٔ آزمایشی چاپ')
        back()
        a.print_control('#etInstituteFooter', up=False)
        a.field('#etInstituteFooter', 'Fixture11PrintFooter', replace=True)
        a.press(a.print_control('#btnSaveInstitutePrint'))
        find('~Fixture11PrintFooter')
        tap('لغو')
        assert a.sql('SELECT * FROM institute_settings ORDER BY id LIMIT 1') == baseline
        a.press(a.print_control('#btnSaveInstitutePrint'))
        find('~بازبینی:')
        picture = a.record(2)
        tap('ذخیره')
        for _ in range(10):
            row, = a.sql('SELECT * FROM institute_settings ORDER BY id LIMIT 1')
            if 'Fixture11PrintFooter' in row:
                break
            dom()
        assert row == tuple('Fixture11PrintFooter' if val == 'نمونهٔ آزمایشی چاپ' else val for val in baseline[0])
        return picture

    def guide():
        a.drawer('خوارزمی‌یار و پشتیبانی')
        a.field('#guideSearch', 'SMS')
        a.scroll_find('چطور یادآوری بدهی را با سیم‌کارت گوشی بفرستم؟', '#guideScroll')
        a.field('#guideSearch', 'Fixture11NoSuchTopic', replace=True)
        find('#guideNoResults')
        assert a.sql('SELECT COUNT(*) FROM conversations') == [(0,)]
        a.login('teacher')
        a.scroll_tap('#btnTeacherGuide', up=False)
        a.field('#guideSearch', 'SMS')
        find('#guideNoResults')
        tap('#guideSearch')
        shell('input', 'keycombination', 'KEYCODE_CTRL_LEFT', 'KEYCODE_A')
        shell('input', 'keyevent', 'KEYCODE_DEL')
        a.close_ime()
        question = 'چطور کلاس زنده را شروع کنم؟'
        a.scroll_tap(question, '#guideScroll')
        find('~پس از شروع')
        support = 'درخواست پشتیبانی برای این سؤال'
        fault = a.OUT.parent / 'screens11-contacts-unavailable'
        fault.touch()
        try:
            a.scroll_tap(support, '#guideScroll')
            find('دریافت فهرست مدیران ممکن نشد.')
            find('#peopleLoadRetry')
            assert a.sql('SELECT COUNT(*) FROM conversations') == [(0,)]
        finally:
            fault.unlink(missing_ok=True)
        tap('#peopleLoadRetry')
        tap('~مدیر آزمایشی')
        find('#guideSupportTarget')
        assert find('#guideTransfer').get('checked') == 'false'
        tap('لغو')
        assert a.sql('SELECT COUNT(*) FROM conversations') == [(0,)]
        a.scroll_tap(support, '#guideScroll')
        tap('~مدیر آزمایشی')
        tap('#guideTransfer')
        find('#guideDraftPreview=' + question)
        picture = a.record(3)
        tap('باز کردن گفتگو')
        find('#etComposeMessage=' + question)
        assert a.sql('SELECT COUNT(*) FROM messages') == [(0,)]
        assert a.sql("SELECT COUNT(*) FROM conversations WHERE type='private'") == [(1,)]
        return picture

    def catalog():
        a.drawer('تنظیمات')
        a.scroll_tap('#btnSettingsCatalog')
        tap('#btnCatalogSection')
        tap('۲. تایپوگرافی')
        find('#catalogTypography')
        tap('#btnCatalogSection')
        tap('۳. دکمه‌ها')
        find('#catalogButtons')
        def preview():
            tap('#btnCatalogSection')
            tap('پیش‌نمایش تعاملی')
            find('#catalogPreview')

        def control(target):
            # Start at this compact sample every time. Large generic swipes can
            # skip the live result, especially when a long value changes layout.
            preview()
            for _ in range(8):
                nodes = dom()
                scroll = next(node for node in nodes if predicate('#catalogScroll')(node))
                x1, y1, x2, y2 = a.bounds(scroll)
                node = next((node for node in nodes if predicate(target)(node)), None)
                if node is not None:
                    _, top, _, bottom = a.bounds(node)
                    if bottom - top >= 12 and y1 + 8 < (top + bottom) / 2 < y2 - 12:
                        return node
                x = str(x1 + (x2-x1)//30)
                shell('input', 'swipe', x, str(y1+(y2-y1)*66//100), x, str(y1+(y2-y1)*47//100), '620')
            return find(target, attempts=1)

        def press(target):
            a.press(control(target))

        press('#btnCatalogValidate')
        control('#tvCatalogResult=برای نمونه یک متن وارد کنید.')
        press('#btnCatalogLongSample')
        control('#tvCatalogResult=متن بلند در ورودی آزمایشی قرار گرفت.')
        press('#btnCatalogValidate')
        control('#tvCatalogResult=متن آزمایشی معتبر است.')
        press('#btnCatalogState')
        tap('نمونهٔ خطا؛ تلاش دوباره را بزنید.')
        press('#peopleLoadRetry')
        control('#peopleLoadMessage=نمونهٔ حالت خالی؛ ردیفی برای نمایش نیست.')
        press('#btnCatalogDialog')
        find('~چیزی ذخیره نمی‌کند')
        tap('#button2')
        control('#tvCatalogResult=متن آزمایشی معتبر است.')
        press('#btnCatalogDialog')
        tap('#button1')
        control('#tvCatalogResult=پنجرهٔ نمونه تأیید شد.')
        press('#btnCatalogTheme')
        tap('تاریک')
        find('#btnCatalogTheme=نمای رنگ: تاریک', attempts=10)
        picture = a.record(4)
        tap('#btnCatalogTheme')
        tap('روشن')
        find('#btnCatalogTheme=نمای رنگ: روشن', attempts=10)
        tap('#btnCatalogTheme')
        tap('همانند دستگاه')
        find('#btnCatalogTheme=نمای رنگ: همانند دستگاه')
        back()
        find('#tvAppVersion')
        return picture

    return [(1, 'Settings: account cancel, about, remember, logout, role destinations', settings),
            (2, 'Institute: five section links, preview and section-only save', institute),
            (3, 'Guide: search, role navigation, cancel and unsent support draft', guide),
            (4, 'Catalog: typography, buttons, validation, sample states and theme', catalog)]
