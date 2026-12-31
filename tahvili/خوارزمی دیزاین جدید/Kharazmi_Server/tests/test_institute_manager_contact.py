import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from models import InstituteSettings
from routers.admin import get_institute_settings, update_institute_section
from services.institute_settings_sections import InstituteSectionPatch
from services.legacy_startup_migrations import MIGRATIONS


@pytest.fixture
def db():
    engine = create_engine('sqlite://')
    InstituteSettings.__table__.create(engine)
    with Session(engine) as session:
        session.add(InstituteSettings(name='Test institute', phone='02123456789', address='Test address'))
        session.commit()
        yield session
    engine.dispose()


def test_teacher_reads_only_configured_directory_contact(db):
    before = get_institute_settings(db, 'teacher')
    assert before['manager_contact_name'] is None
    assert before['manager_contact_phone'] is None
    changes = {'manager_contact_name': '  مدیر نمونه  ', 'manager_contact_phone': '۰۹۱۲۰۰۰۰۰۰۰'}
    update_institute_section('identity', InstituteSectionPatch(changes=changes, expected=dict.fromkeys(changes)), db, 'admin')
    contact = get_institute_settings(db, 'teacher')
    assert contact['phone'] == '02123456789'
    assert contact['address'] == 'Test address'
    assert contact['manager_contact_name'] == 'مدیر نمونه'
    assert contact['manager_contact_phone'] == '09120000000'
    assert contact['card_number_1'] is None
    for role in ('student', 'parent'):
        with pytest.raises(HTTPException) as error:
            get_institute_settings(db, role)
        assert error.value.status_code == 403
    update_institute_section('identity', InstituteSectionPatch(
        changes={'manager_contact_phone': ''}, expected={'manager_contact_phone': '09120000000'}), db, 'admin')
    assert get_institute_settings(db, 'teacher')['manager_contact_phone'] == ''


def test_contact_validation_preserves_existing_settings(db):
    with pytest.raises(HTTPException) as error:
        update_institute_section('identity', InstituteSectionPatch(
            changes={'manager_contact_phone': 'not a number'}, expected={'manager_contact_phone': None}), db, 'admin')
    assert error.value.status_code == 422
    assert get_institute_settings(db, 'teacher')['manager_contact_phone'] is None


def test_new_columns_preserve_a_preexisting_directory_row():
    engine = create_engine('sqlite://')
    with engine.begin() as conn:
        conn.exec_driver_sql('CREATE TABLE institute_settings (id INTEGER PRIMARY KEY, phone VARCHAR, address VARCHAR)')
        conn.exec_driver_sql("INSERT INTO institute_settings VALUES (1, '02123456789', 'Test address')")
        contact_migrations = [m for m in MIGRATIONS if m.name.startswith('column_institute_settings_manager_contact_')]
        assert len(contact_migrations) == 2
        for migration in contact_migrations:
            assert migration.apply(conn) == 1
            assert migration.apply(conn) == 0
        assert conn.exec_driver_sql(
            'SELECT phone, address, manager_contact_name, manager_contact_phone FROM institute_settings'
        ).one() == ('02123456789', 'Test address', None, None)
    engine.dispose()
