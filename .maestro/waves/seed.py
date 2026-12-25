"""Deterministic data for the disposable app-test service; no production credentials."""
import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from today_summary import jalali_date_string
from dependencies import hash_password
from models import ClassDeletionRequest, Attendance, SessionLog, Transaction, AutomationRule, Course, Enrollment, Installment, InstituteSettings, SessionLocal, Student, Teacher, User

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
                   days_of_week='دوشنبه', class_time='15:00 تا 16:00'),
            Course(id=613, title='Screen04Archive', code='WAVETEST613', branch_id=branch,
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
    db.commit()
