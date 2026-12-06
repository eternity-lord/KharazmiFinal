"""The class finance screen preserves its background without drawing it twice."""
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[2] / 'KharazmiAdmin/app/src/main'
ANDROID = '{http://schemas.android.com/apk/res/android}'


def test_class_finance_background_is_owned_by_its_activity_theme():
    manifest = ET.parse(ROOT / 'AndroidManifest.xml').getroot()
    activity = next(a for a in manifest.findall('./application/activity')
                    if a.get(ANDROID + 'name') == '.StudentClassFinanceActivity')
    assert activity.get(ANDROID + 'theme') == '@style/Theme.GajAdmin.ClassFinance'
    themes = ET.parse(ROOT / 'res/values/themes.xml').getroot()
    theme = next(s for s in themes.findall('style') if s.get('name') == 'Theme.GajAdmin.ClassFinance')
    assert theme.get('parent') == 'Theme.GajAdmin'
    assert next(i for i in theme.findall('item') if i.get('name') == 'android:windowBackground').text == '@color/ds_bg_base'
    layout = ET.parse(ROOT / 'res/layout/activity_student_class_finance.xml').getroot()
    assert layout.get(ANDROID + 'background') is None


def test_class_buttons_use_equivalent_ktx_nonempty_check():
    code = (ROOT / 'java/com/example/kharazmiadmin/StudentProfileActivity.kt').read_text(encoding='utf-8')
    assert 'import androidx.core.view.isNotEmpty' in code
    assert 'if (classButtons.isNotEmpty()) classButtons.visibility = View.VISIBLE' in code
