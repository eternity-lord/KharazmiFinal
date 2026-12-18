"""Static redesign guard. Run with python -m unittest test_redesign_contract."""
from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parent
MAIN = ROOT / 'app/src/main'
RES = MAIN / 'res'
DOCS = ROOT.parent / 'docs/android-redesign'
ANDROID = '{http://schemas.android.com/apk/res/android}'


class TestRedesignContract(unittest.TestCase):
    def test_each_registered_screen_has_one_specification_with_skill_references(self):
        manifest = ET.parse(MAIN / 'AndroidManifest.xml')
        registered = {a.attrib[ANDROID + 'name'].split('.')[-1]
                      for a in manifest.findall('./application/activity')}
        specs = (DOCS / 'screen-design-specs.md').read_text(encoding='utf-8')
        rows = re.findall(r'^\| `(\w+Activity)` \| [^|]+ \| ([A-Z ·]+) \|$', specs, re.M)
        self.assertEqual(len(registered), len(rows))
        self.assertEqual(registered, {name for name, _ in rows})
        valid = {'DS', 'UX', 'IM', 'MO', 'BR'}
        for name, keys in rows:
            self.assertTrue(set(keys.split(' · ')) <= valid, name)

    def test_native_modal_and_date_picker_use_shared_factories(self):
        for file in (MAIN / 'java').rglob('*.kt'):
            code = file.read_text(encoding='utf-8')
            if file.name == 'RedesignDialogs.kt':
                self.assertIn('MaterialAlertDialogBuilder(context)', code)
                self.assertIn('PersianDatePickerDialog(context)', code)
            else:
                self.assertNotRegex(code, r'\b(?:AlertDialog\.Builder|MaterialAlertDialogBuilder|PersianDatePickerDialog)\(')
        for config in ('values', 'values-night'):
            theme = ET.parse(RES / config / 'themes.xml')
            overlay = theme.find('./style[@name="Theme.GajAdmin"]/item[@name="materialAlertDialogTheme"]')
            self.assertIsNotNone(overlay)
            self.assertEqual(overlay.text, '@style/ThemeOverlay.Kharazmi.Redesign.Dialog')

    def test_application_dropdowns_have_theme_surface(self):
        for file in (RES / 'layout').glob('*.xml'):
            for item in ET.parse(file).iter():
                if item.tag.endswith(('Spinner', 'AutoCompleteTextView')):
                    self.assertIsNotNone(item.get(ANDROID + 'popupBackground'), str(file))

    def test_past_session_form_does_not_repurpose_server_address_field(self):
        past = next((MAIN / 'java').rglob('PastSessionDialogs.kt')).read_text(encoding='utf-8')
        self.assertIn('R.layout.dialog_past_session_input', past)
        self.assertNotIn('R.layout.dialog_ip_input', past)
        self.assertIn('View.TEXT_DIRECTION_LTR else View.TEXT_DIRECTION_RTL', past)
        ip = ET.parse(RES / 'layout/dialog_ip_input.xml')
        field = ip.find('./EditText')
        self.assertEqual(field.get(ANDROID + 'textDirection'), 'ltr')

    def test_checklist_covers_every_screen_once(self):
        checklist = (DOCS / 'redesign-checklist.md').read_text(encoding='utf-8')
        manifest = ET.parse(MAIN / 'AndroidManifest.xml')
        expected = sorted(a.attrib[ANDROID + 'name'].split('.')[-1]
                          for a in manifest.findall('./application/activity'))
        actual = sorted(re.findall(r'^- \[([ x])\] `(\w+Activity)` —', checklist, re.M), key=lambda row: row[1])
        self.assertEqual(expected, [name for _, name in actual])

    def test_attendance_row_keeps_labeled_and_touch_sized_status_controls(self):
        row = ET.parse(RES / 'layout/item_attendance.xml')
        buttons = {v.attrib[ANDROID + 'id'].rsplit('/', 1)[-1]: v for v in row.iter('RadioButton')}
        self.assertEqual({'rbPresent', 'rbAbsent', 'rbLate', 'rbExcused', 'rbUnexcused'}, set(buttons))
        for button in buttons.values():
            self.assertEqual('@dimen/min_touch_target', button.get(ANDROID + 'minHeight'))
            self.assertTrue(button.get(ANDROID + 'text', '').startswith('@string/redesign_attendance_'))

    def test_session_change_and_reopen_still_require_permission_and_confirmation(self):
        past = next((MAIN / 'java').rglob('PastSessionDialogs.kt')).read_text(encoding='utf-8')
        self.assertIn('R.layout.dialog_past_session_actions', past)
        self.assertIn('isVisible = row.can_delete', past)
        self.assertIn('SessionDeletionDialogs(screen).confirmSession(', past)
        self.assertNotIn('api.removeOrRequest(', past)
        admin = next((MAIN / 'java').rglob('AdminSessionHistoryActivity.kt')).read_text(encoding='utf-8')
        reopen = admin.split('private fun reopenSession(', 1)[1].split('private fun requestReopen', 1)[0]
        self.assertLess(reopen.index('if (!item.reopen_allowed)'), reopen.index('redesignAlertDialog(this)'))
        self.assertIn('requestReopen(item)', reopen)

    def test_rejection_keeps_form_open_until_reason_is_valid(self):
        screen = next((MAIN / 'java').rglob('PendingClassesActivity.kt')).read_text(encoding='utf-8')
        form = screen.split('private fun showRejectionForm(', 1)[1].split('private fun rejectClass(', 1)[0]
        self.assertIn('R.layout.dialog_pending_rejection', form)
        self.assertIn('form.error =', form)
        self.assertRegex(form, r'else \{\s+dialog.dismiss\(\)\s+onAccepted\(reason\)')
        self.assertEqual(2, screen.count('showRejectionForm(R.string.'))

    def test_dashboard_status_comes_from_class_suspension(self):
        screen = next((MAIN / 'java').rglob('ClassDashboardActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('if (isSuspended) R.string.redesign_class_state_suspended else R.string.redesign_class_state_active', screen)
        self.assertIn('disableAllButtons()', screen)

    def test_deletion_row_distinguishes_approval_from_rejection(self):
        row = ET.parse(RES / 'layout/item_deletion_request.xml')
        buttons = {v.attrib[ANDROID + 'id'].rsplit('/', 1)[-1]: v
                   for v in row.iter('com.google.android.material.button.MaterialButton')}
        self.assertEqual('@style/Widget.Kharazmi.DS.Button.Danger', buttons['btnApproveClass'].get('style'))
        self.assertEqual('@string/redesign_delete_class_yes', buttons['btnApproveClass'].get(ANDROID + 'text'))
        self.assertEqual('@string/redesign_delete_class_no', buttons['btnRejectClass'].get(ANDROID + 'text'))

    def test_archived_financial_restore_is_explicit_and_defaults_off(self):
        dialog = ET.parse(RES / 'layout/dialog_archive_restore.xml')
        checkbox = dialog.find('.//CheckBox')
        self.assertEqual('false', checkbox.get(ANDROID + 'checked'))
        screen = next((MAIN / 'java').rglob('ArchivedClassDetailActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('isEnabled = financialRestoreAvailable', screen)
        self.assertIn('restoreArchivedClass(courseId, includeFinancialHistory.isChecked)', screen)

    def test_live_poll_updates_rows_without_replacing_the_adapter(self):
        for file, fetch, identity in (
            ('LiveClassesActivity.kt', 'fetchLiveSessions', 'liveSessionId'),
            ('LiveRosterActivity.kt', 'fetchRoster', 'studentId'),
        ):
            screen = next((MAIN / 'java').rglob(file)).read_text(encoding='utf-8')
            body = screen.split(f'private fun {fetch}()', 1)[1]
            self.assertNotIn('rv.adapter =', body)
            self.assertIn('adapter.submitList(', body)
            self.assertIn(f'old.{identity} == new.{identity}', body)
            self.assertIn('stale.visibility', body)

    def test_live_end_and_cancel_buttons_are_distinct_actions(self):
        row = ET.parse(RES / 'layout/activity_live_class.xml')
        buttons = {v.attrib[ANDROID + 'id'].rsplit('/', 1)[-1]: v
                   for v in row.iter('com.google.android.material.button.MaterialButton')}
        self.assertEqual('@style/Widget.Kharazmi.DS.Button.Primary', buttons['btnEndLive'].get('style'))
        self.assertEqual('@style/Widget.Kharazmi.DS.Button.Secondary', buttons['btnCancelLive'].get('style'))
        screen = next((MAIN / 'java').rglob('LiveClassActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('btnEndLive.setOnClickListener { promptEndLive() }', screen)
        self.assertIn('btnCancelLive.setOnClickListener { promptCancelLive() }', screen)

    def test_edit_forms_unlock_only_after_profile_arrives(self):
        for role in ('student', 'teacher'):
            layout = ET.parse(RES / f'layout/activity_edit_{role}.xml')
            save = next(v for v in layout.iter() if v.get(ANDROID + 'id') == '@+id/btnSaveParams')
            self.assertEqual('false', save.get(ANDROID + 'enabled'))
            screen = next((MAIN / 'java').rglob(f'Edit{role.capitalize()}Activity.kt')).read_text(encoding='utf-8')
            loader = screen.split('private fun fetchCurrentData()', 1)[1].split('\n    private fun ', 1)[0]
            self.assertLess(loader.index('btnSave.isEnabled = false'), loader.index('btnSave.isEnabled = true'))
            self.assertIn('fields.visibility = View.VISIBLE', loader)
            self.assertIn('editLoad.failed(', loader)

    def test_registration_progress_has_accessible_text_and_dynamic_teacher_progress(self):
        for role in ('student', 'teacher'):
            layout = ET.parse(RES / f'layout/activity_{role}_register.xml')
            step = next(v for v in layout.iter() if v.get(ANDROID + 'id') == '@+id/tvRegistrationStep')
            self.assertEqual('polite', step.get(ANDROID + 'accessibilityLiveRegion'))
            footer = next(v for v in layout.iter() if v.get(ANDROID + 'id') == '@+id/bottomNavContainer')
            self.assertEqual('wrap_content', footer.get(ANDROID + 'layout_height'))
        teacher = next((MAIN / 'java').rglob('TeacherRegisterActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('setProgressCompat((current + 1) * 100 / TOTAL_STEPS, false)', teacher)

    def test_installment_keeps_the_selected_enrollment_identity(self):
        screen = next((MAIN / 'java').rglob('StudentProfileActivity.kt')).read_text(encoding='utf-8')
        form = screen.split('private fun showCreateInstallmentDialog()', 1)[1].split('\n    private fun ', 1)[0]
        self.assertIn('selectedEnrollment = enrollments[position]', form)
        self.assertIn('val enrollmentId = selectedEnrollment.enrollmentId', form)
        self.assertNotIn('courseNames.indexOf', form)
        self.assertIn('tilAmount.error', form)
        self.assertIn('tilDue.error', form)

    def test_directory_keeps_previous_results_labeled_and_blocks_stale_printing(self):
        screen = next((MAIN / 'java').rglob('PersonListActivity.kt')).read_text(encoding='utf-8')
        fetch = screen.split('private fun fetchData(', 1)[1].split('\n    private fun ', 1)[0]
        self.assertLess(fetch.index('setResultCurrent(false)'), fetch.index('searchRequests.submit'))
        self.assertIn('showPreviousResultsLabel(query)', fetch)
        self.assertIn('renderedQuery = query', fetch)
        self.assertIn('if (!resultIsCurrent || currentList.isEmpty())', screen)
        self.assertIn('endpointUrl = "teachers/list/excel"', screen)

    def test_pending_settlement_failure_is_not_displayed_as_zero(self):
        screen = next((MAIN / 'java').rglob('TeacherProfileActivity.kt')).read_text(encoding='utf-8')
        loader = screen.split('private fun fetchSettlementData()', 1)[1].split('\n    private fun ', 1)[0]
        pending_failure = loader.split('onFailure = {', 1)[1].split('}', 1)[0]
        self.assertIn('redesign_teacher_pending_error', pending_failure)
        self.assertIn('pendingSessionIds = emptyList()', pending_failure)
        self.assertNotIn('tprof_zero', pending_failure)
        self.assertIn('redesign_teacher_history_empty', loader)
        self.assertIn('redesign_teacher_history_error', loader)

    def test_settlement_adjustment_validates_before_dismissing_or_sending(self):
        screen = next((MAIN / 'java').rglob('TeacherProfileActivity.kt')).read_text(encoding='utf-8')
        form = screen.split('private fun editSettlement(', 1)[1].split('\n    private fun ', 1)[0]
        self.assertIn('R.layout.dialog_settlement_adjustment', form)
        self.assertIn('normalizePersianDigits', form)
        self.assertLess(form.index('amountField.error'), form.index('dialog.dismiss()'))
        self.assertLess(form.index('dialog.dismiss()'), form.index('.editSettlement(teacherId, item.operationId'))
