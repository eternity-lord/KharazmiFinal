"""Check the login layout and loading indicator wiring without an Android build."""
from pathlib import Path
from xml.etree import ElementTree as ET

APP = Path(__file__).resolve().parents[2] / 'KharazmiAdmin/app/src/main'
ANDROID = '{http://schemas.android.com/apk/res/android}'
MATERIAL = '{http://schemas.android.com/apk/res-auto}'


def test_login_uses_a_gold_outline_with_larger_text_and_centers_both_portal_labels():
    layout = ET.parse(APP / 'res/layout/activity_login.xml')
    ids = {node.get(ANDROID + 'id'): node for node in layout.iter()}
    login = ids['@+id/btnLogin']
    assert login.tag == 'com.google.android.material.button.MaterialButton'
    assert login.get('style') == '@style/Widget.Kharazmi.DS.Button.Secondary'
    assert login.get(ANDROID + 'textSize') == '@dimen/font_size_page_title'
    assert login.get(ANDROID + 'textColor') == login.get(MATERIAL + 'strokeColor') == '@color/ds_accent'
    assert login.get(MATERIAL + 'backgroundTint') == '@android:color/transparent'
    for portal_id in ('btnParentPortal', 'btnStudentPortal'):
        portal = ids['@+id/' + portal_id]
        assert portal.get(ANDROID + 'gravity') == portal.get(ANDROID + 'textAlignment') == 'center'


def test_outline_login_button_preserves_loading_feedback_and_duplicate_submit_guard():
    layout = ET.parse(APP / 'res/layout/activity_login.xml')
    progress = next(node for node in layout.iter('ProgressBar') if node.get(ANDROID + 'id') == '@+id/loginProgress')
    assert progress.get(ANDROID + 'visibility') == 'gone'
    activity = (APP / 'java/com/example/kharazmiadmin/LoginActivity.kt').read_text()
    assert 'btnLogin.isEnabled = !loading' in activity and 'loginProgress.isVisible = loading' in activity
    assert 'if (!btnLogin.isEnabled) return' in activity
    assert activity.count('setLoginLoading(false)') == 2
