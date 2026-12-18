"""The class creation form must describe the existing per-student price."""
import xml.etree.ElementTree as ET
from pathlib import Path


def test_teacher_price_hint_is_per_student_per_session():
    root = Path(__file__).resolve().parents[2] / "KharazmiAdmin/app/src/main/res"
    layout = ET.parse(root / "layout/activity_add_class.xml")
    android = "{http://schemas.android.com/apk/res/android}"
    parent = next(
        node for node in layout.iter()
        if any(child.get(android + "id") == "@+id/etTeacherPrice" for child in node)
    )
    hint = parent.get(android + "hint")
    assert hint == "@string/aclass_teacher_price_per_student"
    strings = ET.parse(root / "values/strings.xml")
    text = next(node.text for node in strings.getroot() if node.get("name") == "aclass_teacher_price_per_student")
    assert text == "شهریه درخواستی معلم برای هر نفر در هر جلسه (تومان)"
