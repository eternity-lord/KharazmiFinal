"""Group 03: isolated Android journeys for staff and teacher accounts."""
import os
import time

from acceptance_helpers import back, dom, find, predicate, shell, tap


def cases(a):
    name = 'معلم آزمایشی یک'
    pending_name = 'معلم در انتظار آزمایشی'

    def persisted(query, expected):
        for _ in range(24):
            value = a.sql(query)
            if value == expected:
                return
            time.sleep(.35)
        raise AssertionError(f'Unexpected fixture state: {value!r}; expected {expected!r}')

    def teacher_list():
        a.root()
        a.scroll_tap('#menu_4_teachers')
        find('#tvHeaderTitle=لیست معلمان')

    def profile():
        teacher_list()
        tap(name)
        find('~'+name, attempts=10)
        find('#tvTeacherPhone=09129999901')

    def register():
        a.login('admin')
        a.scroll_tap('#menu_2_register')
        tap('ثبت نام مربی جدید')
        find('#etTFirstName')
        a.field('#etTFirstName', 'ScreenTeacher03')
        a.field('#etTLastName', 'FixtureRegistration')
        a.field('#etTNationalCode', '0000000000')
        tap('#btnNext')
        find('#etTNationalCode=0000000000')
        a.field('#etTNationalCode', '0020000014', replace=True)
        tap('#btnNext')
        a.field('#etTMobile', '091299999040')
        tap('#btnNext')
        find('#etTMobile=091299999040')
        a.field('#etTMobile', '09129999904', replace=True)
        tap('#btnNext')
        a.field('#etTCardNumber', '123')
        tap('#btnNext')
        find('#etTCardNumber=123')
        a.field('#etTCardNumber', '0000000000000001', replace=True)
        tap('#btnNext')
        find('تایید صحت اطلاعات')
        tap('#button2')
        assert not a.sql("SELECT id FROM teachers WHERE mobile='09129999904'")
        tap('#btnNext')
        find('~ScreenTeacher03')
        png = a.record(1)  # Do not capture the post-registration password screen.
        tap('#button1')
        find('عملیات موفق', attempts=10)
        tap('#button1')
        expected_branch = a.sql('SELECT branch_id FROM users WHERE id=801')[0][0]
        persisted("SELECT national_code, branch_id, is_approved FROM teachers WHERE mobile='09129999904'",
                  [('0020000014', expected_branch, 0)])
        a.drawer('تایید معلمان')
        find('ScreenTeacher03 FixtureRegistration')
        return png

    def teacher_profile():
        a.login('admin')
        profile()
        find('#tvStudentCount=1', attempts=10)
        count = '#tvClassCount=1'
        if os.environ.get('APP_TEST_EXPECTED_SIZE'):
            for _ in range(12):
                if any(predicate(count)(node) for node in dom()):
                    break
                x1, y1, x2, y2 = a.bounds(find('#teacherProfileScroll'))
                x = str(x1 + max(12, (x2-x1)//20))
                low, high = str(y1+(y2-y1)*58//100), str(y1+(y2-y1)*45//100)
                shell('input', 'swipe', x, low, x, high, '620')
        find(count)
        try:
            find('#tvClassName='+a.COURSE, attempts=4)
        except AssertionError:
            try:
                a.scroll_find('#tvClassName='+a.COURSE, '#teacherProfileScroll', attempts=5)
            except AssertionError:
                a.scroll_find('#tvClassName='+a.COURSE, '#teacherProfileScroll', up=False, attempts=5)
        tap('ارتباطات')
        find('#tvTeacherCommunicationEmpty', attempts=9)
        tap('تسویه‌حساب')
        pending = a.scroll_find('#tvPendingSettlementSum', '#teacherProfileScroll', up=False, attempts=5)
        if '180,000' not in pending.get('text', ''):
            for _ in range(8):
                pending = find('#tvPendingSettlementSum')
                if '180,000' in pending.get('text', ''):
                    break
            else:
                raise AssertionError(f'Incorrect pending amount: {pending.get("text")}')
        assert not a.sql('SELECT id FROM settlements WHERE teacher_id=901')
        try:
            tap('#btnSubmitSettlement', attempts=2)
        except AssertionError:
            a.scroll_tap('#btnSubmitSettlement', '#teacherProfileScroll', up=False)
        find('تأیید تسویه‌حساب نهایی')
        tap('#button2')
        assert not a.sql('SELECT id FROM settlements WHERE teacher_id=901')
        png = a.record(2)
        tap('#btnSubmitSettlement'); tap('#button1')
        persisted('SELECT total_amount, session_count FROM settlements WHERE teacher_id=901', [(180000, 1)])
        find('تسویه‌حساب معلم ثبت شد', attempts=12)
        a.scroll_tap('#btnClose', '#receiptScroll')
        a.scroll_find('#tvSettledAmount', '#teacherProfileScroll', attempts=11)
        return png

    def edit():
        a.login('admin')
        profile()
        tap('#fabEditTeacher')
        find('#etEditTFirstName=معلم', attempts=12)
        find('#etEditTNationalCode=0001112228')
        a.field('#etEditTFirstName', 'DiscardEdit03', replace=True)
        back()
        find('#fabEditTeacher', attempts=10)
        assert a.sql('SELECT first_name FROM teachers WHERE id=901') == [('معلم',)]
        tap('#fabEditTeacher')
        find('#etEditTFirstName=معلم', attempts=12)
        a.field('#etEditTFirstName', 'ScreenEdit03', replace=True)
        png = a.record(3)
        a.scroll_tap('#btnSaveParams')
        persisted('SELECT first_name, national_code FROM teachers WHERE id=901', [('ScreenEdit03','0001112228')])
        find('#tvTeacherPhone=09129999901', attempts=12)
        find('~ScreenEdit03')
        return png

    def settings():
        a.drawer('تنظیمات')

    def credentials():
        a.login('admin')
        settings()
        a.scroll_tap('#btnTeacherCredentials')
        a.field('#etSearchTeacher', '0001112228')
        tap('~'+name)
        find('#etTeacherMobile=09129999901', attempts=10)
        assert not any(predicate('#tvCurrentPassword')(n) for n in dom())
        a.scroll_tap('#btnResetPassword')
        tap('#button2')  # No password is revealed, changed or captured.
        a.scroll_find('#etTeacherCardNumber', up=False)
        a.field('#etTeacherCardNumber', '0000000000000002')
        a.scroll_tap('#btnSaveCredentials')
        find('~'+name)
        tap('#button1')
        persisted('SELECT mobile, card_number FROM teachers WHERE id=901',
                  [('09129999901','0000000000000002')])
        find('#etTeacherCardNumber=0000000000000002', attempts=10)
        png = a.record(4)
        a.login('secretary')
        settings()
        find('#btnChangePass')
        assert not any(predicate('#btnTeacherCredentials')(n) for n in dom())
        return png

    def pending():
        a.login('admin')
        a.drawer('تایید معلمان')
        find(pending_name, attempts=10)
        find('#tvMobile=09129999903')
        tap('#btnApprove')
        find('~'+pending_name)
        tap('#button2')
        assert a.sql('SELECT is_approved FROM teachers WHERE id=903') == [(0,)]
        png = a.record(5)
        tap('#btnApprove'); tap('#button1')
        persisted('SELECT is_approved FROM teachers WHERE id=903', [(1,)])
        find('هیچ درخواستی وجود ندارد', attempts=10)
        back()
        teacher_list()
        find('#tvPersonResultCount', attempts=10)
        a.scroll_find(pending_name, '#rvList', attempts=8)
        return png

    def self_profile():
        a.login('teacher')
        if any(predicate('دیگر نشان نده')(n) for n in dom()):
            tap('دیگر نشان نده')
        a.scroll_tap('#btnTeacherSelfProfile', up=False)
        find('~'+name, attempts=10)
        find('~09129999901')
        assert not any('09129999902' in n.get('text','') for n in dom())
        tap('#btnSelfTeacherChangePhoto')
        a.choose_fixture()
        find('ذخیرهٔ این عکس')
        tap('#button2')
        assert a.sql('SELECT id FROM teachers WHERE profile_image IS NOT NULL') == []
        tap('#btnSelfTeacherChangePhoto')
        a.choose_fixture()
        tap('ذخیرهٔ این عکس')
        find('عکس پروفایل ذخیره شد.', attempts=10)
        persisted('SELECT id FROM teachers WHERE profile_image IS NOT NULL', [(901,)])
        back()
        a.scroll_tap('#btnTeacherSelfProfile', up=False)
        find('~'+name)
        find('#selfTeacherPhoto')
        return a.record(6)

    return [(1,'03.01 Teacher registration, review cancellation and pending branch state',register),
            (2,'03.02 Teacher profile, metrics, communications, and settlement cancellation and commit',teacher_profile),
            (3,'03.03 Teacher edit, cancel and persisted profile reload',edit),
            (4,'03.04 Teacher credentials selection, role gating and masked secret',credentials),
            (5,'03.05 Pending teacher confirmation and transition to active list',pending),
            (6,'03.06 Self profile photo picker, cancellation and scoped persisted upload',self_profile)]
