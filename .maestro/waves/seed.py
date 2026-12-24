"""Deterministic data for the disposable app-test service; no production credentials."""
import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from today_summary import jalali_date_string
from models import AutomationRule, Course, Enrollment, Installment, InstituteSettings, SessionLocal, Student, Teacher, User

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
    db.add(Installment(id=641, enrollment_id=631, amount=150_000,
                       due_date=jalali_date_string(yesterday)))
    db.add(AutomationRule(id=651, name='یادآوری آزمایشی قسط', condition_type='installment_overdue', threshold=1,
                          action_type='sms', active=True))
    db.get(Teacher, 901).birth_date = '1375/08/12'
    settings = db.query(InstituteSettings).first() or InstituteSettings(id=1)
    settings.footer_text = 'نمونهٔ آزمایشی چاپ'
    db.add(settings)
    db.commit()
