"""Static Android wiring checks for the weekly picker, independent of Gradle."""
from pathlib import Path
from xml.etree import ElementTree as ET

APP = Path(__file__).resolve().parents[2] / 'KharazmiAdmin/app/src/main'
ANDROID = '{http://schemas.android.com/apk/res/android}'
KOTLIN = APP / 'java/com/example/kharazmiadmin'


def test_weekly_picker_is_private_and_both_entry_points_open_the_full_screen():
    manifest = ET.parse(APP / 'AndroidManifest.xml')
    entry = next(node for node in manifest.iter('activity')
                 if node.get(ANDROID + 'name') == '.TeacherWeeklyPickerActivity')
    assert entry.get(ANDROID + 'exported') == 'false'
    schedule = (KOTLIN / 'TeacherWeeklyScheduleActivity.kt').read_text()
    details = (KOTLIN / 'TeacherWeeklySlotActivity.kt').read_text()
    picker = (KOTLIN / 'TeacherWeeklyPickerActivity.kt').read_text()
    assert 'slotResult.launch(TeacherWeeklyPickerActivity.open(this, day, start))' in schedule
    assert 'picker.launch(TeacherWeeklyPickerActivity.open(this, day, start, id,' in details
    assert 'chooseWeeklyClass' not in schedule + details
    assert '.setItems(' not in picker
    assert 'currentScroll()' in schedule and 'highlighted = Triple(day, course, start)' in schedule
    assert 'weekly_picker_replace_message' in picker and 'WeeklySlotSelection(row.id, start, previousId)' in picker


def test_weekly_picker_has_search_four_filters_gold_rows_and_inline_preview():
    picker = ET.parse(APP / 'res/layout/activity_teacher_weekly_picker.xml')
    ids = {n.get(ANDROID + 'id') for n in picker.iter()}
    assert {'@+id/' + key for key in (
        'weeklyPickerQuery', 'weeklyPickerSlot', 'weeklyPickerCurrent', 'weeklyPickerOnlyAvailable',
        'weeklyPickerUnscheduled', 'weeklyPickerFemale', 'weeklyPickerMale', 'weeklyPickerResults',
    )} <= ids
    row = ET.parse(APP / 'res/layout/item_teacher_weekly_choice.xml')
    assert row.getroot().get('style') == '@style/Widget.Kharazmi.DS.Card.GoldOutline'
    assert any(n.get(ANDROID + 'id') == '@+id/weeklyChoiceNames' for n in row.iter())
    picker_code = (KOTLIN / 'TeacherWeeklyPickerActivity.kt').read_text()
    assert 'searchJob?.cancel()' in picker_code and 'api.slotChoices(' in picker_code
    assert 'api.roster(row.id)' in picker_code and 'R.string.weekly_picker_no_available' in picker_code


def test_weekly_slot_has_schedule_only_remove_action_and_empty_cell_hint():
    slot = ET.parse(APP / 'res/layout/activity_teacher_weekly_slot.xml')
    app_attr = '{http://schemas.android.com/apk/res-auto}'
    remove = next(n for n in slot.iter() if n.get(ANDROID + 'id') == '@+id/weeklySlotRemove')
    assert remove.get(app_attr + 'icon') == '@drawable/ic_ds_delete_24'
    assert remove.get(ANDROID + 'text') == '@string/weekly_slot_remove'
    details = (KOTLIN / 'TeacherWeeklySlotActivity.kt').read_text()
    assert details.index('weekly_slot_remove_confirm') < details.index('api.removeSlot(day, id, start, end)')
    assert 'setResult(Activity.RESULT_OK)' in details
    grid = (KOTLIN / 'TeacherWeeklyGrid.kt').read_text()
    assert 'selectSlot != null -> {\n                        text = context.getString(R.string.weekly_empty_slot_hint)' in grid
    assert 'val cell = text(course.name)' in grid


def test_weekly_grid_renders_each_occurrence_but_editor_keeps_unique_classes():
    api = (KOTLIN / 'TeacherWeeklyScheduleApi.kt').read_text()
    grid = (KOTLIN / 'TeacherWeeklyGrid.kt').read_text()
    schedule = (KOTLIN / 'TeacherWeeklyScheduleActivity.kt').read_text()
    assert 'extra_slots: List<WeeklyExtraSlot>? = null' in api
    assert 'courses.flatMap(WeeklyCourse::occurrences)' in grid
    assert 'courses = api.classes().classes' in schedule
    assert 'highlighted == Triple(day, course.id, start)' in grid
