"""Deterministic data for the disposable app-test service; no production credentials."""
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from today_summary import jalali_date_string
from dependencies import hash_password
from models import FinancialAuditLog, ClassDeletionRequest, SessionDeletionRequest, Attendance, SessionLog, Transaction, AutomationRule, Course, Enrollment, Installment, InstituteShare, InstituteSettings, SessionLocal, Student, Teacher, User

path = Path(os.environ['DATABASE_URL'].removeprefix('sqlite:///'))
assert path == Path(os.environ['RUNNER_TEMP']) / 'gap-ui-only.sqlite3' and path.is_absolute()
with SessionLocal() as db:
    branch = db.get(User, 801).branch_id
    db.add(Course(id=611, title='کلاس آزمایشی خوارزمی', branch_id=branch, code='WAVETEST611',
                  teacher_id=901, education_type='حضوری', grade_level='هفتم', gender_type='مختلط',
                  days_of_week='شنبه', class_time='10:00', teacher_session_price=100_000, is_admin_approved=True))
    db.add(Student(id=621, student_code=30621, branch_id=branch, first_name='هنرجو', last_name='آزمایشی',
                   wallet_institute=-150_000, student_mobile='09129999621', parent_mobile='09129999622',
                   gender='پسر', study_status='فعال'))
    db.flush()
    db.add(Enrollment(id=631, student_id=621, course_id=611, branch_id=branch))
    db.flush()
    yesterday = datetime.now(ZoneInfo('Asia/Tehran')).date() - timedelta(days=2)
    # Group 02 distinguishes the installment's face value from the wallet debt.
    installment_amount = 156_790 if os.environ.get('APP_TEST_WAVES') == 'screens02' else 150_000
    db.add(Installment(id=641, enrollment_id=631, amount=installment_amount,
                       due_date=jalali_date_string(yesterday)))
    db.add(AutomationRule(id=651, name='یادآوری آزمایشی قسط', condition_type='installment_overdue', threshold=1,
                          action_type='sms', active=True))
    db.get(Teacher, 901).birth_date = '1375/08/12'
    settings = db.query(InstituteSettings).first() or InstituteSettings(id=1)
    settings.footer_text = 'نمونهٔ آزمایشی چاپ'
    db.add(settings)
    if os.environ.get('APP_TEST_WAVES') == 'screens01':
        today = jalali_date_string(datetime.now(ZoneInfo('Asia/Tehran')).date())
        db.get(Enrollment, 631).register_date = today
        db.add(User(id=802, username='09129999802', password=hash_password('GapDemo1405'),
                    role='admin', sub_role='secretary', branch_id=branch, full_name='منشی آزمایشی'))
        db.add(Transaction(id=661, branch_id=branch, student_id=621, enrollment_id=631,
                           course_id=611, amount=1_234_500, date=today, type='deposit',
                           target_wallet='institute', payment_method='cash'))
        db.add(SessionLog(id=671, course_id=611, date=today, final_teacher_cost=180_000))
        db.flush()
        db.add(Attendance(session_id=671, student_id=621, status='Present', is_billed=False))
    if os.environ.get('APP_TEST_WAVES') == 'screens02':
        db.get(Student, 621).national_code = '0001112228'
        db.add(Student(id=622, student_code=30622, branch_id=branch, first_name='پرونده',
                       last_name='بایگانی آزمایشی', is_deleted=True, student_mobile='09129999623'))
        db.add(Student(id=623, student_code=30623, branch_id=branch, first_name='هنرجوی',
                       last_name='دوم آزمایشی', student_mobile='09129999624'))
    if os.environ.get('APP_TEST_WAVES') == 'screens03':
        db.get(Teacher, 901).national_code = '0001112228'
        db.get(Teacher, 901).teacher_code = 30901
        db.get(Teacher, 902).teacher_code = 30902
        db.add(Teacher(id=903, first_name='معلم', last_name='در انتظار آزمایشی', mobile='09129999903',
                       teacher_code=30903, is_approved=False, branch_id=branch))
        db.add(User(id=802, username='09129999802', password=hash_password('GapDemo1405'),
                    role='admin', sub_role='secretary', branch_id=branch, full_name='منشی آزمایشی'))
        db.add(SessionLog(id=671, course_id=611, date=jalali_date_string(yesterday), final_teacher_cost=180_000))
        db.flush()
        db.add(Attendance(session_id=671, student_id=621, status='Present', is_billed=False))
    if os.environ.get('APP_TEST_WAVES') == 'screens04':
        teacher = db.get(Teacher, 902)
        teacher.first_name, teacher.last_name = 'ScreenTeacher04', 'Fixture'
        db.add(Student(id=623, student_code=30623, branch_id=branch, first_name='هنرجوی',
                       last_name='دوم آزمایشی', national_code='0020000014', student_mobile='09129999624'))
        db.add(Student(id=624, student_code=30624, branch_id=branch, first_name='هنرجوی',
                       last_name='بایگانی آزمایشی', student_mobile='09129999625'))
        db.add_all([
            Course(id=612, title='Screen04Pending', code='WAVETEST612', branch_id=branch,
                   teacher_id=902, teacher_session_price=120_000, is_admin_approved=False,
                   days_of_week='نامشخص', class_time='نامشخص'),
            Course(id=613, title='Screen04Archive', code='100613', branch_id=branch,
                   teacher_id=901, teacher_session_price=100_000, is_admin_approved=True, is_deleted=True),
            Course(id=614, title='Screen04Suspended', code='WAVETEST614', branch_id=branch,
                   teacher_id=902, teacher_session_price=90_000, is_admin_approved=True, is_suspended=True),
        ])
        db.flush()
        date = jalali_date_string(yesterday)
        db.add_all([
            Enrollment(id=633, student_id=624, course_id=613, branch_id=branch, is_deleted=True),
            SessionLog(id=671, course_id=611, date=date, final_teacher_cost=180_000),
            SessionLog(id=673, course_id=613, date=date, final_teacher_cost=100_000, is_deleted=True),
            ClassDeletionRequest(course_id=613, requested_by_role='admin', status='approved',
                                 decided_at=datetime.combine(yesterday, datetime.min.time())),
        ])
        db.flush()
        db.add_all([
            Attendance(session_id=671, student_id=621, status='Present', is_billed=False),
            Attendance(session_id=673, student_id=624, status='Present', is_billed=False),
            Transaction(id=663, branch_id=branch, student_id=624, enrollment_id=633, course_id=613,
                        amount=250_000, date=date, type='tuition', target_wallet='institute'),
        ])
    if os.environ.get('APP_TEST_WAVES') == 'screens08':
        db.add(User(id=802, username='09129999802', password=hash_password('GapDemo1405'),
                    role='admin', sub_role='secretary', branch_id=branch, full_name='منشی آزمایشی'))
        today_g = datetime.now(ZoneInfo('Asia/Tehran')).date()
        screen = os.environ.get('APP_TEST_SCREEN')
        day = jalali_date_string(today_g - timedelta(days=12) if screen == 'screens08-02' else today_g)
        db.get(Student, 621).national_code = '0001112228'
        db.add(Transaction(id=661, branch_id=branch, student_id=621, enrollment_id=631,
                           course_id=611, amount=12_345_670, date=day, type='deposit',
                           target_wallet='institute', payment_method='cash', description='Fixture08 shown payment'))
        db.add(SessionLog(id=671, course_id=611, date=day,
                          time='02:15' if screen == 'screens08-04' else '10:00',
                          attendee_count=1, final_teacher_cost=100_000))
        db.flush()
        db.add(Attendance(session_id=671, student_id=621, status='Present', is_billed=False))
        if screen == 'screens08-05':
            for i, amount in ((681, 45_000), (682, 56_000)):
                db.add(FinancialAuditLog(id=i, timestamp=datetime.utcnow()-timedelta(minutes=683-i),
                           user_id=801, username='09129999801', action='update', entity_type='transaction', entity_id=661,
                           old_values=json.dumps({'amount': amount, 'student_id': 621, 'course_id': 611}),
                           new_values=json.dumps({'amount': amount + 10_000, 'student_id': 621, 'course_id': 611})))
    if os.environ.get('APP_TEST_WAVES') == 'screens07':
        day = jalali_date_string(yesterday)
        share = db.query(InstituteShare).first() or InstituteShare()
        for band in range(1, 16):
            setattr(share, f'count_{band}', 25_000 + 5_000 * (band - 1))
        db.add(share)
        student = db.get(Student, 621)
        student.national_code = '0001112228'
        finance_detail = os.environ.get('APP_TEST_SCREEN') == 'screens07-01'
        second_credit = 270_000 if finance_detail else 70_000
        student.wallet_institute = 170_000 if finance_detail else -100_000
        student.sync_wallet_balance()
        db.add_all([
            Course(id=612, title='FinanceSecondClass', code='100612', branch_id=branch,
                   teacher_id=902, teacher_session_price=100_000, is_admin_approved=True),
            Student(id=622, student_code=30622, branch_id=branch, first_name='هنرجوی بدون شماره', last_name='آزمایشی'),
        ])
        db.flush()
        db.add_all([
            Enrollment(id=632, student_id=621, course_id=612, branch_id=branch, total_paid=second_credit),
            Enrollment(id=633, student_id=622, course_id=611, branch_id=branch),
        ])
        db.flush()
        db.add_all([
            Installment(id=642, enrollment_id=633, amount=80_000, due_date=day),
            Transaction(id=661, branch_id=branch, student_id=621, enrollment_id=631, course_id=611,
                        amount=-150_000, date=day, type='session_charge', share_teacher=0, share_institute=150_000,
                        description='FinanceTargetDebt'),
            Transaction(id=662, branch_id=branch, student_id=621, enrollment_id=631, course_id=611,
                        amount=50_000, date=day, type='deposit', target_wallet='institute',
                        payment_method='cash', description='FinanceTargetPayment'),
            Transaction(id=663, branch_id=branch, student_id=621, enrollment_id=632, course_id=612,
                        amount=second_credit, date=day, type='deposit', target_wallet='institute',
                        remittance_number=700663, payment_method='cash', description='FinanceOtherClass'),
        ])
    if os.environ.get('APP_TEST_WAVES') == 'screens06':
        settings.live_session_max_minutes = 75
        if db.query(InstituteShare).first() is None:
            db.add(InstituteShare(count_1=25_000, count_2=40_000, count_3=55_000))
        db.add(User(id=802, username='09129999802', password=hash_password('GapDemo1405'),
                    role='admin', sub_role='secretary', branch_id=branch, full_name='منشی آزمایشی'))
        db.add_all([
            Student(id=622, student_code=30622, branch_id=branch, first_name='نیلوفر', last_name='نمونهٔ زنده'),
            Student(id=623, student_code=30623, branch_id=branch, first_name='سامان', last_name='نمونهٔ زنده'),
            Student(id=624, student_code=30624, branch_id=branch, first_name='بایگانی', last_name='نمونهٔ زنده', is_deleted=True),
        ])
        db.flush()
        db.add_all(Enrollment(id=610+i, student_id=i, course_id=611, branch_id=branch) for i in (622,623,624))
    if os.environ.get('APP_TEST_WAVES') == 'screens05':
        if db.query(InstituteShare).first() is None:
            db.add(InstituteShare(count_1=25_000, count_2=40_000))
        today = datetime.now(ZoneInfo('Asia/Tehran')).date()
        screen = os.environ.get('APP_TEST_SCREEN')
        if screen == 'screens05-02':
            db.get(Student, 621).first_name, db.get(Student, 621).last_name = 'LookupStudent', 'Fixture'
        db.add(User(id=802, username='09129999802', password=hash_password('GapDemo1405'),
                    role='admin', sub_role='secretary', branch_id=branch, full_name='منشی آزمایشی'))
        db.add_all([
            Course(id=612, title='Screen05Today', code='100612', branch_id=branch, teacher_id=902,
                   teacher_session_price=100_000, is_admin_approved=True),
            Course(id=613, title='Screen05Reject', code='100613', branch_id=branch, teacher_id=902,
                   teacher_session_price=100_000, is_admin_approved=True),
            Course(id=614, title='Screen05Approve', code='100614', branch_id=branch, teacher_id=901,
                   teacher_session_price=100_000, is_admin_approved=True),
            Course(id=615, title='Screen05Missed', code='100615', branch_id=branch, teacher_id=901,
                   teacher_session_price=100_000, is_admin_approved=True),
            Student(id=622, student_code=30622, branch_id=branch, first_name='ScreenStudent',
                    last_name='Fixture', student_mobile='09129999626'),
        ])
        db.flush()
        db.add_all([
            Enrollment(id=632, student_id=621, course_id=612, branch_id=branch),
            Enrollment(id=633, student_id=622, course_id=615, branch_id=branch,
                       register_date=jalali_date_string(today - timedelta(days=10))),
            SessionLog(id=671, session_code=50571, course_id=611, date=jalali_date_string(yesterday),
                       time='10:00', attendee_count=1, final_teacher_cost=100_000, cost_per_student=100_000),
            SessionLog(id=672, session_code=50572, course_id=611, date=jalali_date_string(today - timedelta(days=1)),
                       time='11:00', attendee_count=1, status='Modified', final_teacher_cost=100_000, cost_per_student=100_000),
            SessionLog(id=673, session_code=50573, course_id=612, date=jalali_date_string(today), time='09:00', start_time='09:05',
                       attendee_count=1, final_teacher_cost=100_000, cost_per_student=100_000),
            ClassDeletionRequest(id=681, course_id=613, requested_by_role='teacher', requested_by_teacher_id=902,
                                 status='pending', snapshot_json=json.dumps({'sessions_total': 0, 'students': []})),
            ClassDeletionRequest(id=682, course_id=614, requested_by_role='teacher', requested_by_teacher_id=901,
                                 status='pending', snapshot_json=json.dumps({'sessions_total': 0, 'students': []})),
        ])
        db.flush()
        if screen == 'screens05-06':
            db.add_all(SessionDeletionRequest(id=700 + i, session_id=i, requester_teacher_id=901, status='pending')
                       for i in (671, 672))
            student = db.get(Student, 621)
            student.wallet_teacher = -100_000
            student.wallet_institute = -25_000
            student.sync_wallet_balance()
            db.add_all([
                Transaction(id=661, branch_id=branch, student_id=621, course_id=611, enrollment_id=631,
                            session_id=671, amount=-125_000, type='session_charge', date=jalali_date_string(yesterday),
                            share_teacher=100_000, share_institute=25_000),
                Transaction(id=662, branch_id=branch, student_id=621, course_id=611, enrollment_id=631,
                            amount=50_000, type='tuition', date=jalali_date_string(yesterday)),
            ])
        db.add_all(Attendance(session_id=i, student_id=621, status='Present', is_billed=False)
                   for i in (671, 672, 673))
    db.commit()
