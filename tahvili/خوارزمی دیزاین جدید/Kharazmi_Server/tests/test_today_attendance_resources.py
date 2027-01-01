"""Keep the shared dashboard grouping and the read-only attendance entry wired together."""
from pathlib import Path
from xml.etree import ElementTree as ET

ANDROID = '{http://schemas.android.com/apk/res/android}'
APP = Path(__file__).resolve().parents[2] / 'KharazmiAdmin/app/src/main'


def test_dashboard_wraps_each_section_in_one_gold_frame():
    layout = ET.parse(APP / 'res/layout/activity_main.xml')
    dashboard = next(node for node in layout.iter() if node.get(ANDROID + 'id') == '@+id/dashboardGrid')
    sizes = {'ops': 6, 'tools': 6, 'finance': 3, 'academic': 3, 'admin': 6}
    for group, (section, size) in zip(dashboard, sizes.items(), strict=True):
        assert group.get('style') == '@style/Widget.Kharazmi.Dashboard.Group'
        heading, grid = group[0]
        assert heading.get(ANDROID + 'text') == '@string/ds_main_section_' + section
        assert heading.get(ANDROID + 'textAppearance') == '@style/TextAppearance.Kharazmi.DS.SectionTitle'
        assert len(grid) == size
        assert all(tile.get('style') == '@style/Widget.Kharazmi.Dashboard.Tile' for tile in grid)
        assert any(tile.get(ANDROID + 'id') == '@+id/menu_today_attendance' for tile in grid) == (section == 'tools')
        assert any(tile.get(ANDROID + 'id') == '@+id/menu_password_recovery' for tile in grid) == (section == 'admin')
        if section == 'academic':
            ids = [tile.get(ANDROID + 'id') for tile in grid]
            assert ids.index('@+id/menu_session_counts') == ids.index('@+id/menu_12_sessions') + 1
    styles = ET.parse(APP / 'res/values/dashboard_groups.xml')
    assert styles.find('.//style[@name="Widget.Kharazmi.Dashboard.Group"]/item[@name="strokeColor"]').text == '@color/ds_accent'
    assert styles.find('.//style[@name="Widget.Kharazmi.Dashboard.Tile"]/item[@name="strokeWidth"]').text == '0dp'


def test_today_attendance_opens_class_details_without_exposing_the_activity():
    manifest = ET.parse(APP / 'AndroidManifest.xml')
    screen = next(node for node in manifest.iter('activity') if node.get(ANDROID + 'name') == '.TodayAttendanceActivity')
    assert screen.get(ANDROID + 'exported') == 'false'
    source = APP / 'java/com/example/kharazmiadmin'
    dashboard = (source / 'MainActivity.kt').read_text()
    feature = (source / 'TodayAttendanceActivity.kt').read_text()
    assert 'R.id.menu_today_attendance' in dashboard and 'TodayAttendanceActivity::class.java' in dashboard
    assert '@GET("admin/attendance/today")' in feature
    assert 'ClassDetailActivity::class.java' in feature and 'putExtra("CLASS_ID", course.course_id)' in feature


def test_teacher_today_attendance_shortcut_reuses_screen_in_own_classes_mode():
    layout = ET.parse(APP / 'res/layout/activity_teacher_dashboard.xml')
    grid = next(node for node in layout.iter() if node.get(ANDROID + 'id') == '@+id/teacherShortcutGrid')
    assert [card.get(ANDROID + 'id') for card in grid[0]] == ['@+id/cardAttendance', '@+id/cardTeacherTodayAttendance']
    today = grid[0][1]
    assert any(node.get(ANDROID + 'src') == '@drawable/ic_today_attendance_24' for node in today.iter())
    source = APP / 'java/com/example/kharazmiadmin'
    dashboard = (source / 'TeacherDashboardActivity.kt').read_text()
    feature = (source / 'TodayAttendanceActivity.kt').read_text()
    assert 'TodayAttendanceActivity::class.java' in dashboard
    assert 'putExtra(TodayAttendanceActivity.EXTRA_OWN_CLASSES, true)' in dashboard
    assert '@GET("teachers/me/attendance/today")' in feature
    assert 'if (ownClasses) api.ownTodayAttendance() else api.todayAttendance()' in feature


def test_teacher_recovery_has_a_login_link_and_private_password_fields():
    login = ET.parse(APP / 'res/layout/activity_login.xml')
    for parent in login.iter():
        ids = [node.get(ANDROID + 'id') for node in parent]
        if '@+id/cbRememberMe' in ids:
            assert ids.index('@+id/loginPasswordRecovery') == ids.index('@+id/cbRememberMe') + 1
            break
    else:
        raise AssertionError('Missing remember-me checkbox')
    recovery = ET.parse(APP / 'res/layout/activity_password_recovery.xml')
    fields = {node.get(ANDROID + 'id'): node for node in recovery.iter()}
    for name in ('recoveryPassword', 'recoveryConfirm'):
        field = fields['@+id/' + name]
        assert field.get(ANDROID + 'inputType') == 'textPassword'
        assert field.get(ANDROID + 'saveEnabled') == 'false'
    manifest = ET.parse(APP / 'AndroidManifest.xml')
    activities = {node.get(ANDROID + 'name'): node for node in manifest.iter('activity')}
    for name in ('.PasswordRecoveryActivity', '.PasswordRecoveryQueueActivity'):
        assert activities[name].get(ANDROID + 'exported') == 'false'
