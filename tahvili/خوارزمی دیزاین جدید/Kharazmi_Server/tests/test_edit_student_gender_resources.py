"""Check the Android student edit form wiring without an Android build."""
from pathlib import Path
from xml.etree import ElementTree as ET

APP = Path(__file__).resolve().parents[2] / 'KharazmiAdmin/app/src/main'
ANDROID = '{http://schemas.android.com/apk/res/android}'
APP_ATTR = '{http://schemas.android.com/apk/res-auto}'


def test_student_gender_dropdown_uses_the_identity_section_and_is_not_free_text():
    root = ET.parse(APP / 'res/layout/activity_edit_student.xml')
    dropdown = next(node for node in root.iter() if node.get(ANDROID + 'hint') == '@string/estudent_gender_label')
    assert dropdown.get('style') == '@style/Widget.Kharazmi.DS.Input'
    assert dropdown.get(APP_ATTR + 'endIconMode') == 'dropdown_menu'
    field = dropdown.find('com.google.android.material.textfield.MaterialAutoCompleteTextView')
    assert field.get(ANDROID + 'id') == '@+id/acEditStudentGender'
    assert field.get(ANDROID + 'inputType') == 'none'
    assert field.get(ANDROID + 'text') is None  # Do not guess a default.


def test_existing_gender_is_loaded_and_only_a_changed_selection_is_sent():
    activity = (APP / 'java/com/example/kharazmiadmin/EditStudentActivity.kt').read_text()
    assert 'listOf("آقا", "خانم")' in activity
    assert 'canonicalStudentGender(profile.gender)' in activity
    assert 'acGender.setText(originalGender ?: getString(R.string.common_person_unknown), false)' in activity
    assert 'gender = gender?.takeUnless { it == originalGender }' in activity
    assert 'version = currentVersion' in activity and 'api.updateStudent(studentId, data)' in activity
