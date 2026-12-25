"""Group 02: student/parent and admissions screens on separate disposable fixtures."""
import time

from acceptance_helpers import back, dom, find, predicate, shell, tap


def cases(a):
    def reveal(selector, up=True, steps=12):
        for _ in range(steps):
            nodes = dom()
            hit = next((n for n in nodes if predicate(selector)(n) and n.get('enabled') == 'true'
                        and a.bounds(n)[3] - a.bounds(n)[1] >= 35), None)
            if hit is not None:
                return hit
            region = next((n for n in nodes if n.get('scrollable') == 'true'
                           and 'ScrollView' in n.get('class', '')), None)
            x1,y1,x2,y2 = a.bounds(region) if region is not None else (20, 220, 1060, 1640)
            x, lo, hi = str(x1+(x2-x1)//3), str(y1+(y2-y1)*72//100), str(y1+(y2-y1)*34//100)
            shell('input','swipe', x, lo if up else hi, x, hi if up else lo, '490')
        return find(selector, attempts=2, enabled=True)

    def click(selector, up=True):
        a.press(reveal(selector, up))

    def enter(selector, value, replace=False):
        reveal(selector)
        a.field(selector, value, replace=replace)

    def await_state(query, expected):
        for _ in range(24):
            if a.sql(query) == expected:
                return
            time.sleep(.35)
        raise AssertionError(f'Fixture state differs: {a.sql(query)!r} != {expected!r}')

    def students():
        a.root()
        click('#menu_3_students')
        find('#tvHeaderTitle=لیست دانش‌آموزان', attempts=7)
        find(a.STUDENT, attempts=9)

    def open_profile():
        students()
        tap(a.STUDENT)
        find('#tvProfileName=' + a.STUDENT, attempts=9)

    def person_list():
        a.login('admin')
        click('#menu_4_teachers')
        find('#tvHeaderTitle=لیست معلمان')
        find('~معلم آزمایشی یک', attempts=10)
        find('~معلم آزمایشی دو')
        back()
        students()
        find('هنرجوی دوم آزمایشی')
        find('~09129999621')
        assert not any('بایگانی آزمایشی' in n.get('text','') for n in dom())
        a.field('#etSearch','NoPersonFind02')
        find('موردی مطابق جست‌وجو پیدا نشد.')
        a.field('#etSearch','0001112228', replace=True)
        find(a.STUDENT)
        assert not any('هنرجوی دوم' in n.get('text','') for n in dom())
        result = find('#tvPersonResultCount').get('text','')
        assert any(digit in result for digit in ('1','۱')), result
        png = a.record(1)
        tap(a.STUDENT)
        find('#tvProfileName=' + a.STUDENT)
        return png

    def register():
        a.login('admin')
        a.drawer('ثبت نام')
        tap('ثبت نام دانش‌آموز جدید')
        find('#etFirstName')
        tap('#btnNext')
        find('#etFirstName')
        assert not a.sql("SELECT id FROM students WHERE first_name='ScreenStudent02'")
        enter('#etFirstName','ScreenStudent02')
        enter('#etLastName','FixtureRegistration')
        enter('#etNationalCode','0020000014')
        enter('#etStudentMobile','09129999625')
        enter('#etParentMobile','09129999626')
        click('#btnChooseEnrollClass=عدم ثبت‌نام در کلاس')
        tap('~WAVETEST611')
        enter('#etRegBaseTuition','50000000',replace=True)
        click('#btnChooseDiscountType')
        tap('درصدی')
        enter('#etRegDiscountValue','50',replace=True)
        reveal('~25,000,000')
        # Return upward within the same form to change the amount, then verify the odd remainder split.
        click('#etRegBaseTuition', up=False)
        a.field('#etRegBaseTuition','300001',replace=True)
        reveal('~150,001')
        click('#cbRegSplitInstallments')
        tap('#btnNext')
        find('~ScreenStudent02')
        tap('#btnPrevious')
        click('#btnNext')
        find('~ScreenStudent02')
        review = reveal('#tvReviewTuition').get('text', '')
        assert all(amount in review for amount in ('150,001', '75,000', '75,001')), review
        png = a.record(2)
        tap('#btnNext')
        await_state("SELECT national_code,student_mobile FROM students WHERE first_name='ScreenStudent02'", [('0020000014','09129999625')])
        await_state("SELECT i.amount FROM installments i JOIN enrollments e ON e.id=i.enrollment_id JOIN students s ON s.id=e.student_id WHERE s.first_name='ScreenStudent02' AND e.course_id=611 ORDER BY i.amount", [(75000,),(75001,)])
        find('#imgHeaderDashboardIcon',attempts=8)
        students()
        find('ScreenStudent02 FixtureRegistration')
        return png

    def select_tab(label):
        for direction in (-1, 1):
            for _ in range(4):
                nodes=dom()
                match=next((n for n in nodes if n.get('text')==label and a.bounds(n)[2]-a.bounds(n)[0]>=40),None)
                if match is not None:
                    a.press(match)
                    return
                x1,y1,x2,y2=a.bounds(find('#tabLayoutProfile', attempts=1))
                y=str((y1+y2)//2)
                xs=[str(x1+(x2-x1)//5),str(x2-(x2-x1)//5)]
                shell('input','swipe',*([xs[0],y,xs[1],y] if direction<0 else [xs[1],y,xs[0],y]),'410')
        raise AssertionError(f'Could not reach profile tab: {label}')

    def profile():
        a.login('admin')
        open_profile()
        find('~09129999621')
        select_tab('مالی و شهریه'); assert '150,000' in reveal('#tvTotalDebt', up=False).get('text', '')
        select_tab('کارنامه'); find('#tvContent')
        select_tab('اقساط'); find('~150,000')
        assert not any(predicate('#fabEditProfile')(n) for n in dom())
        reveal('#btnAddInstallment=افزودن قسط جدید')
        assert a.sql('SELECT amount FROM installments WHERE id=641') == [(156790,)]
        for _ in range(7):
            nodes = dom()
            row = next((n for n in nodes if predicate('#tvInstallmentAmount')(n)), None)
            if row is not None and a.bounds(row)[3] - a.bounds(row)[1] >= 20:
                assert '156,790' in row.get('text', ''), row.get('text')
                break
            # Swipe in the body gutter rather than over the action buttons or tabs.
            scroll = next((n for n in nodes if predicate('#profileScroll')(n)), None)
            x1, y1, x2, y2 = a.bounds(scroll) if scroll is not None else (0, 450, 1080, 1830)
            x = str(x1 + (x2 - x1) // 24)
            shell('input', 'swipe', x, str(y1+(y2-y1)*4//5), x, str(y1+(y2-y1)//2), '440')
        else:
            controls = [(n.get('resource-id', '').split('/')[-1], n.get('text'), n.get('bounds'))
                        for n in nodes if 'Installment' in n.get('resource-id', '') or predicate('#profileScroll')(n)]
            raise AssertionError(f'Installment row not reached: {controls!r}')
        png = a.record(3)
        select_tab('ارتباطات')
        find('#llStudentCommunicationContainer')
        select_tab('تایم‌لاین'); find('#btnTimelineFilter')
        tap('#btnTimelineFilter'); tap('لغو')
        select_tab('مشخصات'); find('#tvContent'); find('#fabEditProfile')
        return png

    def edit():
        a.login('admin')
        open_profile()
        click('#fabEditProfile')
        find('#etEditFirstName=هنرجو', attempts=9)
        enter('#etEditFirstName','DiscardEdit02',replace=True)
        tap('#btnCancelEdit'); tap('بله')
        find('#tvProfileName=' + a.STUDENT, attempts=9)
        assert a.sql('SELECT first_name FROM students WHERE id=621') == [('هنرجو',)]
        click('#fabEditProfile')
        find('#etEditFirstName=هنرجو', attempts=9)
        enter('#etEditFirstName','ScreenEdit02',replace=True)
        tap('#btnSaveParams')
        tap('خیر')
        assert a.sql('SELECT first_name FROM students WHERE id=621') == [('هنرجو',)]
        tap('#btnSaveParams'); tap('بله')
        find('تغییرات با موفقیت ذخیره شد', attempts=10)
        await_state('SELECT first_name,national_code FROM students WHERE id=621',[('ScreenEdit02','0001112228')])
        png = a.record(4)
        tap('بستن')
        find('#tvProfileName=ScreenEdit02 آزمایشی',attempts=10)
        return png

    def parents():
        a.login('admin')
        a.drawer('دفترچه تلفن اولیا')
        find('~09129999622',attempts=10)
        a.field('#etSearch','NoParentFind02')
        find('موردی یافت نشد')
        a.field('#etSearch','09129999622',replace=True)
        find(a.STUDENT); find('~09129999622'); find('~'+a.COURSE)
        png=a.record(5)
        tap('#btnCallParent')
        find('~09129999622', attempts=5)
        # Never place a call or send a message from the Android composer.
        for _ in range(3):
            back()
            if any(predicate('#etSearch')(n) for n in dom()):
                break
        find('#etSearch', attempts=8)
        tap(a.STUDENT); find('#tvProfileName='+a.STUDENT)
        return png

    def archive():
        a.login('admin')
        click('#menu_people_archive')
        find('پرونده بایگانی آزمایشی',attempts=10)
        tap('#rbPeopleArchiveTeachers'); find('پرونده‌ای در آرشیو پیدا نشد.')
        tap('دانش‌آموزان'); find('پرونده بایگانی آزمایشی')
        a.field('#etPeopleArchiveSearch','30622')
        find('~30622'); find('~پرونده در فهرست')
        png=a.record(6)
        tap('#btnArchivedPersonActions'); tap('بازگردانی پرونده'); tap('لغو')
        assert a.sql('SELECT is_deleted FROM students WHERE id=622') == [(1,)]
        tap('#btnArchivedPersonActions'); tap('بازگردانی پرونده'); tap('#button1=بازگردانی پرونده')
        await_state('SELECT is_deleted FROM students WHERE id=622',[(0,)])
        find('پرونده‌ای در آرشیو پیدا نشد.')
        return png

    def crm():
        a.login('admin')
        click('#menu_5_management')
        tap('~داشبورد جذب و مدیریت سرنخ‌ها')
        tap('#btnSubmitLead'); tap('لغو')
        assert not a.sql("SELECT id FROM crm_leads WHERE mobile='09129999627'")
        tap('#btnSubmitLead')
        enter('#etLeadName','ScreenLead02')
        enter('#etLeadMobile','09129999627')
        enter('#etLeadCourse','FixtureCourse02')
        tap('ذخیره'); find('~ScreenLead02',attempts=10)
        tap('~ScreenLead02')
        enter('#etLeadNotesInput','ScreenFollowUp02')
        click('#btnSaveLeadNotes'); find('~ScreenFollowUp02'); tap('لغو')
        assert a.sql("SELECT status, notes FROM crm_leads WHERE mobile='09129999627'") == [('NEW',None)]
        click('#btnSaveLeadNotes'); tap('ذخیره')
        await_state("SELECT status, notes FROM crm_leads WHERE mobile='09129999627'", [('CONTACTED','ScreenFollowUp02')])
        find('~ScreenLead02'); tap('~ScreenLead02'); click('#btnConvertLead'); tap('بله، تبدیل شود')
        for _ in range(24):
            if a.sql("SELECT converted_student_id FROM crm_leads WHERE status='REGISTERED' AND mobile='09129999627'"):
                break
            time.sleep(.3)
        else:
            raise AssertionError('Conversion not persisted')
        assert a.sql("SELECT COUNT(*) FROM enrollments e JOIN crm_leads l ON l.converted_student_id=e.student_id WHERE l.mobile='09129999627'")==[(0,)]
        tap('#btnCrmFilter'); tap('تبدیل‌شده به دانش‌آموز'); find('~ScreenLead02')
        return a.record(7)

    return [(1,'02.01 Person list modes, search and scoped result count',person_list),
            (2,'02.02 Registration review, high-value discount and persisted installments',register),
            (3,'02.03 Student profile tabs and server-backed installment',profile),
            (4,'02.04 Student edit, cancel and persisted profile refresh',edit),
            (5,'02.05 Parent contact search, dial handoff and student destination',parents),
            (6,'02.06 Archive filters, cancel and confirmed restore',archive),
            (7,'02.07 Lead add, follow-up, conversion and status filter',crm)]
