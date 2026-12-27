"""End-to-end app journeys on the disposable server; one verified capture per wave."""
import io
import os
from pathlib import Path
import re
import shlex
import sqlite3
import struct
import time
import traceback
import urllib.request
import zipfile

from acceptance_helpers import APP, BASE, OUT, adb, api, back, dom, find, hide_keyboard, predicate, send, shell, tap, text

VERIFIED = OUT / 'verified'
DIAG = OUT / 'diagnostics'
VERIFIED.mkdir(exist_ok=True)
DIAG.mkdir(exist_ok=True)
DB = OUT.parent / 'gap-ui-only.sqlite3'
RESULTS = []
ADMIN = '09129999801'
TEACHER = '09129999901'
PASSWORD = 'GapDemo1405'
COURSE = 'کلاس آزمایشی خوارزمی'
STUDENT = 'هنرجو آزمایشی'


def sql(query):
    # The test oracle is read-only and independent of the app and API response.
    with sqlite3.connect(DB.as_uri() + '?mode=ro', uri=True) as db:
        return db.execute(query).fetchall()


def record(wave):
    time.sleep(.4)
    png = adb('exec-out', 'screencap', '-p')
    assert png.startswith(b'\x89PNG') and len(png) > 5000
    if requested := os.environ.get('APP_TEST_EXPECTED_SIZE'):
        expected_size = tuple(map(int, requested.split('x')))
        actual_size = struct.unpack('>II', png[16:24])
        assert actual_size == expected_size, f'Screenshot has {actual_size}, expected {expected_size}'
    return png


def run(wave, label, action):
    try:
        png = action()
        assert isinstance(png, bytes), 'No verified capture returned'
        (VERIFIED / f'{wave:02}.png').write_bytes(png)
        line = f'PASS {wave:02} {label}'
    except Exception as exc:
        stack = traceback.extract_tb(exc.__traceback__)
        failure = str(exc) or (stack[-1].line if stack else type(exc).__name__)
        source = next((row for row in reversed(stack) if Path(row.filename).name.startswith('screens')), None)
        location = f' [{Path(source.filename).name}:{source.lineno}]' if source else ''
        line = f'FAIL {wave:02} {label}{location}: {failure}'
        (DIAG / f'{wave:02}.txt').write_text(traceback.format_exc())
        try:
            crash = shell('logcat', '-d', '-b', 'crash', '-v', 'raw').strip()
            if crash:
                (DIAG / f'{wave:02}-runtime.txt').write_text(crash)
                lines = crash.splitlines()
                tail = lines[-60:]
                important = [line.strip() for line in lines if 'Caused by:' in line or APP in line or 'Exception:' in line]
                raw = '\n'.join(important[-15:] or tail)[:3200]
                info = raw.replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')
                print(f'::warning title=App Test runtime {wave:02}::{info}', flush=True)
        except Exception:
            pass
        try:
            (DIAG / f'{wave:02}.png').write_bytes(adb('exec-out', 'screencap', '-p'))
            dom()
            (DIAG / f'{wave:02}.xml').write_bytes(adb('exec-out', 'cat', '/sdcard/gap-screen.xml'))
        except Exception:
            pass
    RESULTS.append(line.replace('\n', ' ')[:700])
    print('::notice title=App Test progress::' + RESULTS[-1].replace('%', '%25'), flush=True)
    (OUT / 'waves-results.txt').write_text('\n'.join(RESULTS) + '\n')


def root(role='admin'):
    marker = '#imgHeaderDashboardIcon' if role == 'admin' else '#btnTeacherSelfProfile'
    if not shell('pidof', APP, '||', 'true').strip():
        login(role)
        return
    for _ in range(6):
        if any(predicate(marker)(node) for node in dom()):
            return
        back()
    login(role)


def open_login():
    shell('pm', 'clear', APP)
    xml = '<map><string name="SERVER_IP">http://10.0.2.2:18765/</string></map>'
    adb('shell', 'run-as', APP, 'sh', '-c', shlex.quote('mkdir -p shared_prefs && cat > shared_prefs/AppConfig.xml'), data=xml.encode())
    assert 'http://10.0.2.2:18765/' in shell('run-as', APP, 'cat', 'shared_prefs/AppConfig.xml')
    shell('am', 'start', '-n', f'{APP}/.LoginActivity')


def login(role, *, remember=False, compact_form=False):
    compact_form = compact_form or bool(os.environ.get('APP_TEST_EXPECTED_SIZE'))
    open_login()
    mobile = {'admin': ADMIN, 'secretary': '09129999802', 'teacher': TEACHER}[role]
    tap('#etMobile')
    time.sleep(.35)
    text(mobile)
    try:
        find(f'#etMobile={mobile}', attempts=2)
    except AssertionError:
        # An overloaded emulator can drop part of the first typing burst as IME opens.
        tap('#etMobile')
        shell('input', 'keycombination', 'KEYCODE_CTRL_LEFT', 'KEYCODE_A')
        shell('input', 'keyevent', 'KEYCODE_DEL')
        for char in mobile:
            shell('input', 'keyevent', f'KEYCODE_{char}')
        find(f'#etMobile={mobile}', attempts=3)
    if compact_form:
        close_ime()  # The original login form can place the password below the open IME.
        if os.environ.get('APP_TEST_EXPECTED_SIZE'):
            try:
                press(scroll_find('#etPassword', attempts=8, enabled=True))
            except AssertionError:
                press(scroll_find('#etPassword', up=False, attempts=8, enabled=True))
        else:
            scroll_tap('#etPassword')
    else:
        tap('#etPassword')
    time.sleep(.35)
    text(PASSWORD)
    close_ime()
    if remember:
        tap('#cbRememberMe')
        assert find('#cbRememberMe').get('checked') == 'true'
    if compact_form:
        scroll_tap('#btnLogin')
    else:
        tap('#btnLogin')
    if role != 'teacher':
        find('#imgHeaderDashboardIcon', 9)
    else:
        # The advisory prompt may cover the dashboard immediately after authentication.
        for _ in range(9):
            if any(predicate('#btnTeacherSelfProfile')(n) or predicate('دیگر نشان نده')(n) for n in dom()):
                break
        else:
            find('#btnTeacherSelfProfile')


def token(mobile):
    return api('/auth/login', body={'mobile': mobile, 'password': PASSWORD})['token']


def close_ime():
    # Both API 33 AOSP and Google IMEs expose this value through input_method.
    hide_keyboard()


def bounds(node):
    return tuple(map(int, re.findall(r'\d+', node.get('bounds', ''))))


def press(node):
    x1, y1, x2, y2 = bounds(node)
    assert x1 < x2 and y1 < y2
    shell('input', 'tap', str((x1+x2)//2), str((y1+y2)//2))


def swipe(up=True, region=None):
    if region is not None:
        x1, y1, x2, y2 = bounds(region)
    elif dimensions := os.environ.get('APP_TEST_EXPECTED_SIZE'):
        width, height = map(int, dimensions.split('x'))
        x1, y1, x2, y2 = width//25, height//9, width*24//25, height*9//10
    else:
        x1, y1, x2, y2 = 25, 195, 1055, 1740
    x = str((x1+x2)//2)
    if os.environ.get('APP_TEST_EXPECTED_SIZE'):
        high, low = str(y1 + (y2-y1)*39//100), str(y1 + (y2-y1)*66//100)
        duration = '550'
    else:
        high, low = str(y1 + (y2-y1)//6), str(y2 - (y2-y1)//6)
        duration = '340'
    shell('input', 'swipe', x, low if up else high, x, high if up else low, duration)


def scroll_find(target, container=None, up=True, attempts=6, enabled=False):
    for _ in range(attempts):
        nodes = dom()
        if match := next((n for n in nodes if predicate(target)(n) and (not enabled or n.get('enabled') == 'true')), None):
            return match
        region = next((n for n in nodes if container and predicate(container)(n)), None)
        swipe(up, region)
    return find(target, 2, enabled=enabled)


def scroll_tap(target, container=None, up=True):
    press(scroll_find(target, container, up, enabled=True))


def drawer(target):
    root()
    tap('#imgHeaderDashboardIcon')
    try:
        scroll_tap(target, '#nav_view')
    except AssertionError:
        scroll_tap(target, '#nav_view', up=False)


def field(target, value, replace=False):
    tap(target)
    if replace:
        find(target)
        shell('input', 'keycombination', 'KEYCODE_CTRL_LEFT', 'KEYCODE_A')
        shell('input', 'keyevent', 'KEYCODE_DEL')
    text(value)
    if target.startswith('#'):
        find(f'{target}={value}', attempts=3)
    close_ime()


def class_detail():
    drawer('مدیریت کلاس‌ها')
    tap(COURSE)
    find('دانش‌آموزان')


def wave1():
    drawer('تایید کلاس‌های جدید')
    find('#btnPendingRefresh')
    root()
    class_detail()
    tap('دانش‌آموزان')
    find('~' + STUDENT)
    return record(1)


def wave2():
    old_logs = sql('SELECT COUNT(*) FROM sms_logs')
    drawer('پیامک')
    tap('#acTarget')
    tap('شمارهٔ دلخواه')
    field('#etPhoneSmsNumber', '09129999622')
    field('#etMessage', 'KharazmiSmsPreview')
    for _ in range(8):
        if any(predicate('#btnSendSms')(node) for node in dom()):
            break
        close_ime()
        x1, y1, _, y2 = bounds(find('#llSendSmsContainer'))
        x = str(x1+12)
        shell('input', 'swipe', x, str(y1+(y2-y1)*3//4), x, str(y1+(y2-y1)//3), '500')
    tap('#btnSendSms')
    find('~KharazmiSmsPreview')
    pic = record(2)
    tap('باز کردن پیش‌نویس')
    for _ in range(6):
        nodes = dom()
        if any(n.get('package') not in (APP, 'com.android.systemui', 'com.google.android.inputmethod.latin')
               and ('messag' in n.get('package', '') or n.get('package') in ('android', 'com.android.intentresolver')) for n in nodes):
            break
    else:
        raise AssertionError('No SMS composer or Android chooser opened')
    drawer('داشبورد مدیریت')
    scroll_tap('#btnDashboardDebtors')
    scroll_tap('#btnDebtorsSms', '#debtorsControls')
    tap('~' + STUDENT)
    press(next(n for n in dom() if n.get('resource-id', '').endswith(':id/button1')))
    find('~برای پیگیری وضعیت شهریه')
    tap('لغو')
    recorded = sql('SELECT COUNT(*) FROM sms_logs')
    assert recorded == old_logs, f'Opening SMS unexpectedly changed server SMS logs: {old_logs} → {recorded}'
    return pic


def wave3():
    drawer('خوارزمی‌گپ')
    tap('#btnConversationCreate')
    tap('گفت‌وگوی خصوصی')
    tap('~آزمایشی یک')
    tap('ایجاد گفتگو')
    send('KharazmiGapTest')
    find('KharazmiGapTest')
    admin = token(ADMIN)
    teacher = token(TEACHER)
    direct, = [row for row in api('/messages/conversations?gap=true', admin) if row['type'] == 'private']
    history = api(f"/messages/conversations/{direct['id']}/history?gap=true", teacher)
    assert [row['body'] for row in history] == ['KharazmiGapTest'], history
    assert any(row.get('conversation_id') == direct['id'] for row in api('/notifications?gap=true', teacher))
    return record(3)


def wave4():
    drawer('قوانین و یادآورها')
    tap('~یادآوری آزمایشی قسط')
    tap('پیش‌نمایش اثر')
    find('~پیش‌نمایش هیچ اقدامی ثبت نکرد')
    assert sql('SELECT COUNT(*) FROM automation_logs') == [(0,)]
    pic = record(4)
    # The established server suite covers committed actions. This test isolates the dry-run boundary.
    tap('لغو')
    tap('~یادآوری آزمایشی قسط')
    tap('۳۰ رخداد آخر قانون')
    find('~هنوز رخدادی')
    return pic


def profile_tab(label):
    for direction in (1, 1, -1, -1, -1):
        nodes = dom()
        if match := next((node for node in nodes if predicate(label)(node) and node.get('class') == 'android.widget.TextView'), None):
            x1, _, x2, _ = bounds(match)
            if x2-x1 > 35:
                press(match)
                return
        view = find('#tabLayoutProfile', attempts=1)
        x1, y1, x2, y2 = bounds(view)
        left, right = x1 + (x2-x1)//6, x2 - (x2-x1)//6
        y = str((y1+y2)//2)
        shell('input', 'swipe', str(left if direction == 1 else right), y,
              str(right if direction == 1 else left), y, '330')
    tap(label)


def wave5():
    drawer('داشبورد مدیریت')
    scroll_tap('#btnDashboardDebtors')
    for _ in range(8):
        action = next((node for node in dom() if predicate('#btnOpenDebtorProfile')(node)
                       and bounds(node)[3] - bounds(node)[1] >= 30), None)
        if action is not None:
            press(action)
            break
        x1, y1, x2, y2 = bounds(find('#rvDebtors'))
        x = str(x1+(x2-x1)//11)
        middle, step = (y1+y2)//2, max(32, (y2-y1)//12)
        shell('input', 'swipe', x, str(middle+step), x, str(middle-step), '600')
    else:
        raise AssertionError('Debtor profile action not reached inside the result list')
    profile_tab('اقساط')
    scroll_tap('#btnInstallmentManage')
    tap('ویرایش مبلغ و سررسید')
    field('#etInstallmentAmount', '160000', replace=True)
    tap('ذخیره')
    find('بازبینی تغییر قسط')
    pic = record(5)
    tap('ذخیره')
    for _ in range(14):
        if sql('SELECT amount, paid_amount, is_deleted FROM installments WHERE id=641') == [(160000, 0, 0)]:
            break
        time.sleep(.3)
    else:
        raise AssertionError('Reviewed installment update was not persisted')
    profile_tab('تایم‌لاین')
    find('#btnTimelineFilter')
    find('~قسط معوق')
    return pic


def print_control(target, *, up=True):
    # Read section landmarks and reverse if the target slipped past the viewport.
    section_labels = ('هشدار تسویه', 'لوگوی آموزشگاه', 'نمونهٔ سربرگ', 'پیش‌نمایش متنی چاپ')
    report = []
    for attempt in range(16):
        nodes = dom()
        def target_node(node):
            return predicate(target)(node) or (target == '#btnInstitutePrintPreview' and
                                               node.get('text') == 'پیش‌نمایش متنی چاپ')
        match = next((node for node in nodes if target_node(node) and bounds(node)[3] - bounds(node)[1] >= 20), None)
        # A matching XML node without children is false in a boolean context.
        if match is not None:
            return match
        visible = [n.get('text', '') for n in nodes if n.get('text')]
        report.append(' '.join(visible[:6])[:170])
        beyond = any(label in visible for label in section_labels[:2])
        before = any(predicate('#etName')(n) for n in nodes)
        if beyond:
            up = False
        elif before:
            up = True
        region = next((node for node in nodes if node.get('class') == 'android.widget.ScrollView'
                       and node.get('scrollable') == 'true'), None)
        x1, y1, x2, y2 = bounds(region) if region is not None else (10, 220, 1070, 1740)
        if y2-y1 < 350:
            x1, y1, x2, y2 = (10, 220, 1070, 1740)
        # Swipe in the card margin rather than over inputs that can consume gestures.
        x = str(x1 + max(15, (x2-x1)//35))
        high, low = str(y1 + (y2-y1)*46//100), str(y1 + (y2-y1)*66//100)
        shell('input', 'swipe', x, low if up else high, x, high if up else low, '620')
    raise AssertionError(f'{target} not reached; ordered viewports: ' + ' / '.join(report[-7:]))


def wave6():
    drawer('تنظیمات آموزشگاه')
    find('#etName', attempts=3)
    tap('#btnInstituteSectionJump')
    tap('اطلاعات چاپی صورت‌حساب')
    press(print_control('#btnInstitutePrintPreview'))
    find('~نمونهٔ آزمایشی چاپ')
    back()
    print_control('#etInstituteFooter', up=False)
    field('#etInstituteFooter', 'KharazmiPrintPreview', replace=True)
    press(print_control('#btnSaveInstitutePrint'))
    find('~بازبینی:')
    find('~KharazmiPrintPreview')
    assert sql('SELECT footer_text FROM institute_settings ORDER BY id LIMIT 1') == [('نمونهٔ آزمایشی چاپ',)]
    pic = record(6)
    # Confirm the review and verify the persisted section.
    tap('ذخیره')
    for _ in range(14):
        if sql('SELECT footer_text FROM institute_settings ORDER BY id LIMIT 1') == [('KharazmiPrintPreview',)]:
            break
        time.sleep(.3)
    else:
        raise AssertionError('Reviewed footer was not persisted')
    return pic


def publish_rate():
    drawer('نرخ پیشنهادی مدیر')
    field('#rateAdviceDescription', 'KharazmiRateAdvice')
    scroll_find('شمار حاضرین')
    field('شمار حاضرین', '3')
    field('مبلغ هر جلسه (تومان)', '125000')
    scroll_tap('#btnRateAdviceReview')
    tap('انتشار برای معلمان شعبه')
    for _ in range(14):
        if sql('SELECT COUNT(*) FROM rate_advice') == [(1,)]:
            break
        time.sleep(.3)
    else:
        raise AssertionError('Reviewed rate was not published')


def wave7():
    publish_rate()
    login('teacher')
    find('~KharazmiRateAdvice')
    find('~فقط برای اطلاع‌رسانی')
    pic = record(7)
    tap('دیگر نشان نده')
    scroll_tap('#btnTeacherRateAdvice', up=False)
    find('~KharazmiRateAdvice')
    back()
    assert sql('SELECT teacher_session_price FROM courses WHERE id=611') == [(100000,)]
    return pic


def choose_fixture():
    # PickVisualMedia on API 33 uses the system Photo Picker, not always DocumentsUI.
    for _ in range(5):
        nodes = dom()
        if photo := next((n for n in nodes if predicate('GapFixture.png')(n) or
                         n.get('resource-id', '').endswith(':id/icon_thumbnail') or
                         (n.get('content-desc', '') or n.get('text', '')).startswith(('Photo taken', 'Image taken'))), None):
            press(photo)
            return
        if roots := next((n for n in nodes if predicate('@Show roots')(n)), None):
            press(roots)
            tap('Downloads')
            tap('GapFixture.png')
            return
    raise AssertionError('The only seeded photo was not visible in the system picker')


def wave8():
    root('teacher')
    scroll_tap('#btnTeacherSelfProfile', up=False)
    find('~آزمایشی یک')
    tap('#btnSelfTeacherChangePhoto')
    choose_fixture()
    find('ذخیرهٔ این عکس')
    pic = record(8)
    tap('ذخیرهٔ این عکس')
    teacher = token(TEACHER)
    find('عکس پروفایل ذخیره شد.')
    with urllib.request.urlopen(urllib.request.Request(BASE + '/teachers/901/photo', headers={'Authorization': f'Bearer {teacher}'}), timeout=12) as response:
        assert response.headers.get_content_type() == 'image/jpeg'
        assert response.read(3) == b'\xff\xd8\xff'
    return pic


def wave9():
    drawer('گزارش‌های تحلیلی')
    find('~زمان تهیه')
    tap('معلم')
    find('~زمان تهیه')
    tap('مالی')
    find('~زمان تهیه')
    pic = record(9)
    scroll_tap('#analyticsExcel')
    # Android DocumentsUI chooses a test-only export destination; validate the resulting archive.
    try:
        tap('@Show roots', attempts=1)
        tap('Downloads', attempts=2)
    except AssertionError:
        pass
    # The native button can use all-caps styling or appear late after selecting a root.
    for _ in range(12):
        save = next((node for node in dom() if node.get('enabled') == 'true' and
                     (node.get('text', '').casefold() == 'save' or
                      node.get('resource-id', '').endswith(':id/action_menu_save'))), None)
        if save is not None:
            press(save)
            break
    else:
        raise AssertionError('Enabled save action did not appear in Android DocumentsUI')
    for _ in range(12):
        paths = shell('find', '/sdcard/Download', '-name', '*.xlsx').strip().splitlines()
        if paths:
            payload = adb('exec-out', 'cat', shlex.quote(paths[0]))
            if payload.startswith(b'PK'):
                with zipfile.ZipFile(io.BytesIO(payload)) as xlsx:
                    assert 'xl/workbook.xml' in xlsx.namelist()
                return pic
        time.sleep(.4)
    raise AssertionError('No saved XLSX in the emulator Downloads folder')


def wave10():
    root('teacher')
    scroll_tap('#btnTeacherGuide', up=False)
    question = 'چطور کلاس زنده را شروع کنم؟'
    scroll_tap(question, '#guideScroll')
    find('~پس از شروع')
    scroll_tap('درخواست پشتیبانی برای این سؤال', '#guideScroll')
    tap('~مدیر آزمایشی')
    find('~مخاطب:')
    assert not any(question in n.get('text', '') for n in dom())
    tap('انتقال سؤال به پیش‌نویس گفتگو')
    find(question)
    count = sql('SELECT COUNT(*) FROM messages')
    tap('باز کردن گفتگو')
    find('#etComposeMessage=' + question)
    assert sql('SELECT COUNT(*) FROM messages') == count
    return record(10)


if __name__ == '__main__':
    scenarios = {
        'desk': [(1, 'Safe navigation to the real class and students', wave1),
                 (2, 'SMS review, handoff and debtor reminder without sending', wave2),
                 (5, 'Installment edit and student timeline', wave5)],
        'messages': [(3, 'Gap private message and recipient-side notification', wave3),
                     (10, 'Guide answer and explicit unsent support handoff', wave10)],
        'settings': [(4, 'Automation preview and history without side effects', wave4),
                     (6, 'Institute print preview and section-only save', wave6)],
        'teacher': [(7, 'Rate publication and display without financial changes', wave7),
                    (8, 'Teacher self profile and photo replacement', wave8)],
        'reports': [(9, 'Three analytics tabs and XLSX export', wave9)],
    }
    group = os.environ['APP_TEST_WAVES']
    if group in {'screens01', 'screens02', 'screens03', 'screens04', 'screens05', 'screens06', 'screens07', 'screens08', 'screens09', 'screens10', 'screens11'}:
        import sys
        from importlib import import_module
        screen = int(os.environ['APP_TEST_SCREEN'].removeprefix(f'{group}-'))
        scenarios[group] = [case for case in import_module(group).cases(sys.modules[__name__]) if case[0] == screen]
        assert len(scenarios[group]) == 1
    for number, name, test in scenarios[group]:
        run(number, name, test)
    raise SystemExit(any(result.startswith('FAIL') for result in RESULTS))
