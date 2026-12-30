import datetime
import unittest

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from models import Base, Branch, Course, Enrollment, SequenceCounter, Student, Teacher, User, UserSession
from routers.classes import (
    ClassUpdateInfoModel,
    DeletionRequestCreate,
    add_enrollment,
    approve_class_deletion,
    create_class,
    delete_class_endpoint,
    get_all_classes,
    get_class_details,
    list_class_deletion_requests,
    request_class_deletion,
    suspend_class,
    update_class_info,
)
from schemas import CourseCreate, EnrollmentCreate


class TestClassesRouter(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.db = self.Session()

        self.db.add(Branch(id=1, name="مرکزی", active=True))
        # Seed sequence counter high to avoid collision with manual course code
        self.db.add(SequenceCounter(name="class", current_value=300000))

        self.admin = User(
            username="admin",
            password="x",
            full_name="مدیر",
            role="admin",
            sub_role="admin",
            branch_id=1,
        )
        self.teacher_user = User(
            username="09120000001",
            password="x",
            full_name="معلم الف",
            role="teacher",
            sub_role="teacher",
        )
        self.other_teacher_user = User(
            username="09120000002",
            password="x",
            full_name="معلم ب",
            role="teacher",
            sub_role="teacher",
        )
        self.db.add_all([self.admin, self.teacher_user, self.other_teacher_user])
        self.db.flush()

        self.teacher_a = Teacher(
            first_name="مریم",
            last_name="الف",
            mobile="09120000001",
            national_code="0012345678",
            is_approved=True,
            teacher_code=101,
        )
        self.teacher_b = Teacher(
            first_name="سارا",
            last_name="ب",
            mobile="09120000002",
            national_code="0012345679",
            is_approved=True,
            teacher_code=102,
        )
        self.student = Student(
            first_name="علی",
            last_name="دانش‌آموز",
            national_code="0012345680",
            student_mobile="09121111111",
            wallet_teacher=0,
            wallet_institute=0,
            wallet_balance=0,
        )
        self.db.add_all([self.teacher_a, self.teacher_b, self.student])
        self.db.flush()

        self.db.add_all(
            [
                UserSession(
                    token="admin-token",
                    user_id=self.admin.id,
                    sub_role="admin",
                    created_at=datetime.datetime.now(),
                ),
                UserSession(
                    token="teacher-a-token",
                    user_id=self.teacher_user.id,
                    sub_role="teacher",
                    created_at=datetime.datetime.now(),
                ),
                UserSession(
                    token="teacher-b-token",
                    user_id=self.other_teacher_user.id,
                    sub_role="teacher",
                    created_at=datetime.datetime.now(),
                ),
            ]
        )
        self.db.commit()

        # Create a class for teacher A with manual code not colliding with sequence
        self.course = Course(
            title="ریاضی",
            code="200001",
            teacher_id=self.teacher_a.id,
            is_admin_approved=True,
            is_deleted=False,
            is_suspended=False,
            days_of_week="شنبه",
            class_time="16:00-17:30",
            grade_level="دهم",
            teacher_session_price=100000,
        )
        self.db.add(self.course)
        self.db.commit()

    def tearDown(self):
        self.db.close()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def test_create_class_and_conflict_detection(self):
        new_course_data = CourseCreate(
            title="فیزیک",
            code="tmp",
            teacher_id=self.teacher_a.id,
            education_type="کنکور",
            grade_level="دهم",
            gender_type="مختلط",
            class_time="18:00-19:30",
            days_of_week="یکشنبه",
            teacher_session_price=100000,
        )
        result = create_class(course=new_course_data, override=False, db=self.db, authorization="Bearer admin-token", sub_role="admin")
        self.assertEqual(result["status"], "success")
        self.assertIn("code", result)

        conflict_data = CourseCreate(
            title="شیمی",
            code="tmp2",
            teacher_id=self.teacher_a.id,
            education_type="کنکور",
            grade_level="دهم",
            gender_type="مختلط",
            class_time="16:00-17:00",
            days_of_week="شنبه",
            teacher_session_price=100000,
        )
        result_conflict = create_class(course=conflict_data, override=False, db=self.db, authorization="Bearer admin-token", sub_role="admin")
        self.assertEqual(result_conflict["status"], "warning")
        self.assertIn("تداخل", result_conflict["message"])

    def test_get_all_classes_and_details(self):
        classes = get_all_classes(db=self.db, _="admin")
        self.assertTrue(len(classes) >= 1)
        # Find our course
        found = [c for c in classes if c["id"] == self.course.id]
        self.assertTrue(len(found) == 1)

        details = get_class_details(course_id=self.course.id, db=self.db, authorization="Bearer admin-token", sub_role="admin")
        self.assertEqual(details["course_info"].id, self.course.id)
        self.assertEqual(details["students"], [])

    def test_edit_class_name_gender_and_grade(self):
        update_class_info(self.course.id, ClassUpdateInfoModel(
            title="  ریاضی نمونه  ", gender_type="دخترانه", grade_level="یازدهم",
        ), db=self.db, sub_role="admin")
        self.db.refresh(self.course)
        details = get_class_details(self.course.id, db=self.db, sub_role="admin")
        self.assertTrue(details["class_gender_editable"])
        saved = details["course_info"]
        self.assertEqual((saved.title, saved.gender_type, saved.grade_level), ("ریاضی نمونه", "دخترانه", "یازدهم"))
        self.assertEqual((saved.code, saved.teacher_id, saved.teacher_session_price), ("200001", self.teacher_a.id, 100000))

        update_class_info(self.course.id, ClassUpdateInfoModel(title="نام جدید"), db=self.db, sub_role="secretary")
        self.db.refresh(self.course)
        self.assertEqual((saved.title, saved.gender_type, saved.grade_level), ("نام جدید", "دخترانه", "یازدهم"))

    def test_invalid_gender_or_grade_rejects_entire_edit(self):
        for change in (
            ClassUpdateInfoModel(title="نباید ثبت شود", gender_type="نامعتبر", grade_level="یازدهم"),
            ClassUpdateInfoModel(title="نباید ثبت شود", gender_type="پسرانه", grade_level="نامعتبر"),
        ):
            with self.subTest(change=change), self.assertRaises(HTTPException) as error:
                update_class_info(self.course.id, change, db=self.db, sub_role="admin")
            self.assertEqual(error.exception.status_code, 400)
            self.assertEqual((self.course.title, self.course.gender_type, self.course.grade_level), ("ریاضی", None, "دهم"))

    def test_class_gender_is_not_editable_by_teacher(self):
        auth = {"db": self.db, "authorization": "Bearer teacher-a-token", "sub_role": "teacher"}
        self.assertFalse(get_class_details(self.course.id, **auth)["class_gender_editable"])
        with self.assertRaises(HTTPException) as error:
            update_class_info(self.course.id, ClassUpdateInfoModel(gender_type="مختلط"), **auth)
        self.assertEqual(error.exception.status_code, 403)
        self.assertIsNone(self.course.gender_type)
        update_class_info(self.course.id, ClassUpdateInfoModel(title="نام معلم"), **auth)
        self.assertEqual(self.course.title, "نام معلم")

    def test_class_search_includes_surnames_beyond_the_preview_without_archived_members(self):
        self.student.last_name = "ملكی"
        self.db.add_all(Student(first_name=f"پیش‌نمایش {idx}", last_name="نمونه") for idx in range(10))
        other = Course(title="فیزیک", code="200002", teacher_id=self.teacher_a.id)
        archived_class = Course(title="آرشیو", code="200003", teacher_id=self.teacher_a.id, is_deleted=True)
        past_class = Course(title="شیمی", code="200004", teacher_id=self.teacher_a.id)
        self.db.add_all([other, archived_class, past_class])
        archived_student = Student(last_name="ملکی", is_deleted=True)
        namesake = Student(last_name="ملکی")
        self.db.add_all([archived_student, namesake])
        self.db.flush()
        for student in self.db.query(Student).filter_by(last_name="نمونه").order_by(Student.id):
            self.db.add(Enrollment(student_id=student.id, course_id=self.course.id, total_tuition=0))
        for course in (self.course, other, archived_class):
            self.db.add(Enrollment(student_id=self.student.id, course_id=course.id, total_tuition=0))
        self.db.add_all([
            Enrollment(student_id=namesake.id, course_id=other.id, total_tuition=0),
            Enrollment(student_id=archived_student.id, course_id=past_class.id, total_tuition=0),
            Enrollment(student_id=self.student.id, course_id=past_class.id, total_tuition=0, is_deleted=True),
        ])
        self.db.commit()

        def search(value, **filters):
            return get_all_classes(db=self.db, _="admin", q=value, **filters)

        result = search("  ملكي ")
        self.assertEqual([row["id"] for row in result], [other.id, self.course.id])
        self.assertEqual(len(result[1]["students_preview"]), 10)
        self.assertFalse(any("ملكی" in name for name in result[1]["students_preview"]))
        self.assertEqual([row["id"] for row in search("ملکی", course_name="فیزیک")], [other.id])
        self.assertEqual([row["id"] for row in search("ریاضی")], [self.course.id])
        self.assertEqual([row["id"] for row in search("۲۰۰۰۰۴")], [past_class.id])
        self.assertEqual(search("%_"), [])
        self.assertEqual(search("  "), get_all_classes(db=self.db, _="admin"))

    def test_add_enrollment_and_duplicate_prevention(self):
        enroll_data = EnrollmentCreate(
            student_id=self.student.id,
            course_id=self.course.id,
            register_date="1405/06/01",
            shift="عصر",
            total_tuition=1000000,
            paid_amount=0,
            payment_method="نقد",
            receiver="مدیر",
        )
        result = add_enrollment(data=enroll_data, db=self.db, sub_role="admin")
        self.assertIn("enrollment_id", result)

        with self.assertRaises(HTTPException) as e:
            add_enrollment(data=enroll_data, db=self.db, sub_role="admin")
        self.assertEqual(e.exception.status_code, 400)

    def test_suspend_toggle(self):
        result = suspend_class(course_id=self.course.id, db=self.db, _="admin")
        self.assertTrue(result["is_suspended"])

        result2 = suspend_class(course_id=self.course.id, db=self.db, _="admin")
        self.assertFalse(result2["is_suspended"])

    def test_delete_class_idor_teacher_cannot_delete_others(self):
        # Ensure no debt and enrollment exists
        self.student.wallet_teacher = 0
        self.student.wallet_institute = 0
        self.db.commit()

        if not self.db.query(Enrollment).filter(Enrollment.course_id == self.course.id, Enrollment.student_id == self.student.id).first():
            self.db.add(
                Enrollment(
                    student_id=self.student.id,
                    course_id=self.course.id,
                    register_date="1405/06/01",
                    shift="عصر",
                    total_tuition=1000000,
                    # FIX: Bug 16 - a no-debt fixture must pay tuition, not merely zero wallets.
                    total_paid=1000000,
                )
            )
            self.db.commit()

        # Teacher A can request deletion of own class -> pending (not applied yet)
        result = request_class_deletion(
            course_id=self.course.id,
            data=DeletionRequestCreate(forgive_session_charges=True),
            authorization="Bearer teacher-a-token",
            db=self.db,
            sub_role="teacher",
        )
        self.assertEqual(result["status"], "pending")
        self.assertFalse(self.db.query(Course).filter(Course.id == self.course.id).first().is_deleted)

        # Admin approves -> class deleted
        approved = approve_class_deletion(request_id=result["request_id"], db=self.db, _="admin")
        self.assertIn("تایید", approved["message"])
        self.assertTrue(self.db.query(Course).filter(Course.id == self.course.id).first().is_deleted)

        self.course.is_deleted = False
        self.db.commit()

        # Teacher B cannot request for A's class -> IDOR
        with self.assertRaises(HTTPException) as e:
            request_class_deletion(
                course_id=self.course.id,
                data=DeletionRequestCreate(forgive_session_charges=True),
                authorization="Bearer teacher-b-token",
                db=self.db,
                sub_role="teacher",
            )
        self.assertEqual(e.exception.status_code, 403)

    def test_delete_class_with_debt_requires_admin_approval(self):
        # Create enrollment linking debt student to course
        self.db.query(Enrollment).filter(Enrollment.course_id == self.course.id).delete()
        self.db.commit()
        self.db.add(
            Enrollment(
                student_id=self.student.id,
                course_id=self.course.id,
                register_date="1405/06/01",
                shift="عصر",
                total_tuition=1000000,
                total_paid=0,
            )
        )
        self.student.wallet_teacher = -500000
        self.student.wallet_institute = 0
        self.student.wallet_balance = -500000
        self.db.commit()

        # Teacher CAN request even with debt (request_free) -> pending, debt visible in snapshot
        result = request_class_deletion(
            course_id=self.course.id,
            data=DeletionRequestCreate(forgive_session_charges=False),
            authorization="Bearer teacher-a-token",
            db=self.db,
            sub_role="teacher",
        )
        self.assertEqual(result["status"], "pending")
        pending_list = list_class_deletion_requests(status="pending", db=self.db, _="admin")
        self.assertEqual(len(pending_list), 1)
        self.assertGreater(pending_list[0]["snapshot"]["totals"]["total_debt"], 0)
        self.assertFalse(self.db.query(Course).filter(Course.id == self.course.id).first().is_deleted)

        # Admin direct delete still works immediately
        result = delete_class_endpoint(course_id=self.course.id, db=self.db, _="admin")
        self.assertIn("حذف", result["message"])

        # Approving the now-stale request closes it instead of double-applying
        with self.assertRaises(HTTPException) as e:
            approve_class_deletion(request_id=pending_list[0]["request_id"], db=self.db, _="admin")
        self.assertEqual(e.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
