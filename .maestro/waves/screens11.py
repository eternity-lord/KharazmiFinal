"""Settings, institute configuration, help and catalog on synthetic accounts."""
from io import BytesIO
from xml.etree import ElementTree

from PIL import Image

from acceptance_helpers import APP, OUT, back, dom, find, predicate, shell, tap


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

    def appearance():
        scroll = '#appearanceScroll'
        title, body, card = ('#appearancePreviewTitle', '#appearancePreviewBody', '#appearancePreviewCard')
        title_size, body_size = '#appearanceTitleSize', '#appearanceBodySize'
        saved = {'fontPercentage': '110', 'titlePercentage': '120', 'titlePalette': 'TEAL',
                 'textPalette': 'INDIGO', 'cardPalette': 'AMBER'}
        defaults = {'fontPercentage': '100', 'titlePercentage': '100', 'titlePalette': 'DEFAULT',
                    'textPalette': 'DEFAULT', 'cardPalette': 'DEFAULT'}

        def prefs():
            result = shell('run-as', APP, 'sh', '-c', "'test ! -f shared_prefs/RedesignAppearance.xml || cat shared_prefs/RedesignAppearance.xml'")
            return {node.get('name'): node.get('value') or node.text
                    for node in ElementTree.fromstring(result)} if result.strip() else {}

        def from_settings():
            open_entry()
            find(title)

        def open_entry():
            control = '#btnOpenAppearance'
            try:
                a.press(a.scroll_find(control, attempts=5, enabled=True))
            except AssertionError:
                a.scroll_tap(control, up=False)

        def press(target, up=True):
            a.scroll_tap(target, scroll, up=up)

        def choose(target, value):
            press(target)
            label = value.rstrip('٪')
            tap('~' + label)
            selected = find(target).get('text', '')
            assert label in selected, (target, value, selected)

        def top():
            a.scroll_find('#appearanceBack', scroll, up=False)

        def size(node):
            _, top, _, bottom = a.bounds(find(node))
            return bottom - top

        def default_labels():
            for control in (title_size, body_size):
                assert '۱۰۰' in a.scroll_find(control, scroll).get('text', '')

        def verify_ink(png, target, expected):
            with Image.open(BytesIO(png)) as frame:
                region = frame.convert('RGB').crop(a.bounds(find(target)))
            rgb = tuple(bytes.fromhex(expected))
            assert sum(pixel == rgb for pixel in region.getdata()) >= 10, (target, expected)

        shell('cmd', 'uimode', 'night', 'no')
        try:
            a.login('admin')
            a.drawer('تنظیمات')
            from_settings()
            baseline = (size(title), size(body))
            default_labels()
            assert not prefs()
            choose(title_size, '۱۲۰٪')
            top()
            title_only = (size(title), size(body))
            assert title_only[0] > baseline[0] and title_only[1] == baseline[1], (baseline, title_only)
            choose('#appearanceTitleColor', 'سبزآبی')
            choose(body_size, '۱۱۰٪')
            choose('#appearanceBodyColor', 'نیلی')
            choose('#appearanceBorder', 'کهربایی')
            press('#appearanceBack', up=False)
            assert not prefs()
            from_settings()
            default_labels()

            for control, value in ((title_size, '۱۲۰٪'), ('#appearanceTitleColor', 'سبزآبی'),
                                   (body_size, '۱۱۰٪'), ('#appearanceBodyColor', 'نیلی'),
                                   ('#appearanceBorder', 'کهربایی')):
                choose(control, value)
            top()
            combined = (size(title), size(body))
            assert combined[0] > title_only[0] and combined[1] > baseline[1], (baseline, title_only, combined)
            preview = a.record(5)
            for target, color in ((title, '006054'), (body, '344895'), (card, '744810')):
                verify_ink(preview, target, color)
            assert not prefs()
            press('#appearanceSave')
            a.scroll_find('تنظیمات', up=False)
            verify_ink(a.record(5), 'تنظیمات', '006054')
            assert prefs() == saved
            from_settings()
            assert '۱۲۰' in a.scroll_find(title_size, scroll).get('text', '')

            shell('am', 'force-stop', APP)
            shell('cmd', 'uimode', 'night', 'yes')
            shell('am', 'start', '-n', f'{APP}/.LoginActivity')
            open_entry()
            find(title)
            assert prefs() == saved
            night = a.record(5)
            for target, color in ((title, '8EE5D0'), (body, 'BCCAFF'), (card, 'FFD487')):
                verify_ink(night, target, color)
            press('#appearanceReset')
            assert prefs() == saved
            press('#appearanceBack', up=False)
            open_entry()
            press('#appearanceReset')
            top()
            reset = (size(title), size(body))
            assert reset == baseline, (baseline, reset)
            default_labels()
            press('#appearanceSave')
            a.scroll_find('#etMobile', up=False)
            assert prefs() == defaults
            (OUT / 'verified' / '05-light.png').write_bytes(preview)
            return night
        finally:
            shell('cmd', 'uimode', 'night', 'auto')

    return [(1, 'Settings: account cancel, about, remember, logout, role destinations', settings),
            (2, 'Institute: five section links, preview and section-only save', institute),
            (3, 'Guide: search, role navigation, cancel and unsent support draft', guide),
            (4, 'Catalog: typography, buttons, validation, sample states and theme', catalog),
            (5, 'Appearance: live sizes and colors, discard, save, restart, night and reset', appearance)]
