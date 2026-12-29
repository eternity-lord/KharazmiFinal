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

    def test_rebuild_and_inventory_include_every_registered_destination(self):
        registered = {a.attrib[ANDROID + 'name'].split('.')[-1]
                      for a in ET.parse(MAIN / 'AndroidManifest.xml').findall('./application/activity')}
        checklist = (DOCS / 'rebuild-v2-checklist.md').read_text(encoding='utf-8')
        inventory = (DOCS / 'android-screen-inventory.md').read_text(encoding='utf-8')
        rebuild_rows = re.findall(r'^- \[([ x])\] \d+\..*?`(\w+Activity)`$', checklist, re.M)
        inventory_rows = re.findall(r'^\| \d+ \| .*?\[`(\w+Activity)`\]', inventory, re.M)
        self.assertCountEqual(registered, [name for _, name in rebuild_rows])
        self.assertCountEqual(registered, inventory_rows)
        completed = {name for state, name in rebuild_rows if state == 'x'}
        self.assertTrue({'PastSessionsActivity', 'TodayAttendanceActivity'} <= completed)

    def test_navigation_wave_one_defers_unready_and_legacy_activity_entry_points(self):
        deferred = {
            'HomeworkActivity', 'ExamActivity', 'CalendarActivity',
            'ClassDashboardActivity', 'AdminSessionHistoryActivity', 'PendingClassDetailActivity',
        }
        manifest = ET.parse(MAIN / 'AndroidManifest.xml')
        activities = {a.attrib[ANDROID + 'name'].split('.')[-1]: a
                      for a in manifest.findall('./application/activity')}
        aliases = {a.get(ANDROID + 'targetActivity', '').split('.')[-1]
                   for a in manifest.findall('./application/activity-alias')}
        sources = {p.stem: re.sub(r'/\*[\s\S]*?\*/|(?m:^\s*//[^\n]*)', '',
                                  p.read_text(encoding='utf-8'))
                   for p in (MAIN / 'java').rglob('*.kt')}
        for destination in deferred:
            with self.subTest(destination=destination):
                activity = activities[destination]
                self.assertEqual(activity.get(ANDROID + 'exported'), 'false')
                self.assertIsNone(activity.find('intent-filter'))
                self.assertNotIn(destination, aliases)
                references = [name for name, code in sources.items() if name != destination
                              and re.search(rf'\b{destination}\b', code)]
                self.assertEqual(references, [], 'Explicitly review before enabling a deferred destination')

    def test_navigation_wave_one_preserves_active_class_and_session_routes(self):
        sources = {p.stem: p.read_text(encoding='utf-8') for p in (MAIN / 'java').rglob('*.kt')}
        for source, destination in (
            ('MainActivity', 'PendingClassesActivity'),
            ('MainActivity', 'PastSessionsActivity'),
            ('TeacherDashboardActivity', 'PastSessionsActivity'),
            ('TeacherDashboardActivity', 'ClassDetailActivity'),
            ('ClassManagementActivity', 'ClassDetailActivity'),
        ):
            with self.subTest(source=source, destination=destination):
                self.assertRegex(sources[source], rf'Intent\([^\n]*,\s*{destination}::class\.java\)')

    def test_wave_seven_keeps_scrolling_content_separate_from_fixed_actions(self):
        attendance = ET.parse(RES / 'layout/activity_attendance.xml').getroot()
        scroll = attendance.find('ScrollView')
        self.assertIsNotNone(scroll.find(f".//*[@{ANDROID}id='@+id/cardQueueStatus']"))
        self.assertIsNone(scroll.find(f".//*[@{ANDROID}id='@+id/btnFinishSession']"))
        past = ET.parse(RES / 'layout/activity_past_sessions.xml').getroot()
        scroll = past.find('ScrollView')
        self.assertIsNotNone(scroll.find(f".//*[@{ANDROID}id='@+id/psSearchPanel']"))
        self.assertIsNotNone(scroll.find(f".//*[@{ANDROID}id='@+id/psContent']"))
        self.assertIsNotNone(past.find(f"./*[@{ANDROID}id='@+id/psFooter']"))
        admin = ET.parse(RES / 'layout/activity_admin_session_history.xml')
        for field in admin.findall('.//ScrollView//com.google.android.material.textfield.TextInputLayout'):
            self.assertEqual('match_parent', field.get(ANDROID + 'layout_width'))

    def test_class_overview_distinguishes_attendance_and_destructive_actions(self):
        overview = ET.parse(RES / 'layout/activity_class_detail.xml')
        for id_, variant in (('btnGoToAttendance', 'Primary'), ('btnClassRegisterInvoice', 'Secondary'),
                             ('btnDeleteAttendanceSession', 'Danger'), ('btnDeleteClassAction', 'Danger')):
            button = overview.find(f".//*[@{ANDROID}id='@+id/{id_}']")
            self.assertEqual('@style/Widget.Kharazmi.DS.Button.' + variant, button.get('style'))
        self.assertEqual(3, len(overview.findall('.//com.google.android.material.tabs.TabItem')))

    def test_pending_approval_confirms_the_visible_scope_and_keeps_schedule_warning(self):
        screen = next((MAIN / 'java').rglob('PendingClassesActivity.kt')).read_text(encoding='utf-8')
        single = screen.split('private fun requestClassApproval', 1)[1].split('private fun approveClass', 1)[0]
        bulk = screen.split('private fun requestBulkApproval', 1)[1].split('private fun bulkApprove', 1)[0]
        self.assertIn('R.string.rebuild_pending_single_confirm', single)
        self.assertIn('getString(R.string.pcls_confirm_unscheduled)', single)
        self.assertIn('val ids = selectedIds.toList()', bulk)
        self.assertIn('R.string.rebuild_pending_bulk_confirm, ids.size', bulk)
        self.assertIn('confirmApproval(summary, warning) { bulkApprove(ids, allow_unscheduled = hasUnscheduled) }', bulk)
        dialog = screen.split('private fun confirmApproval', 1)[1].split('private fun requestClassApproval', 1)[0]
        self.assertIn('.setNegativeButton(R.string.action_cancel, null)', dialog)

    def test_pending_class_review_does_not_show_a_fake_zero_member_count(self):
        layout = ET.parse(RES / 'layout/activity_pending_class_detail.xml')
        count = layout.find(f".//*[@{ANDROID}id='@+id/tvStudentCount']")
        self.assertEqual('gone', count.get(ANDROID + 'visibility'))
        self.assertIsNone(count.get(ANDROID + 'text'))
        screen = next((MAIN / 'java').rglob('PendingClassDetailActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('R.string.rebuild_pending_roster_count, response.students.size', screen)
        self.assertIn('R.id.btnRetryPendingStudents).setOnClickListener { loadStudents() }', screen)

    def test_deletion_request_page_has_explicit_details_and_named_confirmation(self):
        layout = ET.parse(RES / 'layout/item_deletion_request.xml')
        self.assertIsNotNone(layout.find(f".//*[@{ANDROID}id='@+id/btnDeletionDetails']"))
        screen = next((MAIN / 'java').rglob('DeletionRequestsActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('holder.btnDetails.setOnClickListener { onDetail(item) }', screen)
        for key in ('delreq_ok_msg', 'delreq_no_msg'):
            self.assertIn(f'deletionDecisionMessage(id, R.string.{key})', screen)
        self.assertIn('R.string.rebuild_delete_unknown_debt', screen)

    def test_archive_filter_scroll_and_results_have_separate_space(self):
        archive = ET.parse(RES / 'layout/activity_archived_classes.xml').getroot()
        filters = archive.find(f"./ScrollView[@{ANDROID}id='@+id/archiveFiltersPanel']")
        self.assertEqual('2', filters.get(ANDROID + 'layout_weight'))
        self.assertEqual('gone', filters.get(ANDROID + 'visibility'))
        self.assertIsNotNone(filters.find(f".//*[@{ANDROID}id='@+id/btnArchiveClear']"))
        results = archive.find('FrameLayout')
        self.assertEqual('1', results.get(ANDROID + 'layout_weight'))
        self.assertIsNotNone(results.find(f"./*[@{ANDROID}id='@+id/rvArchivedClasses']"))
        detail = ET.parse(RES / 'layout/activity_archived_class_detail.xml')
        for id_ in ('rowFinance1', 'rowFinance2'):
            self.assertEqual('vertical', detail.find(f".//*[@{ANDROID}id='@+id/{id_}']").get(ANDROID + 'orientation'))

    def test_live_controls_start_hidden_and_reuse_accessible_attendance_choices(self):
        live = ET.parse(RES / 'layout/activity_live_class.xml')
        for id_ in ('btnStartLive', 'btnEndLive', 'btnCancelLive'):
            self.assertEqual('gone', live.find(f".//*[@{ANDROID}id='@+id/{id_}']").get(ANDROID + 'visibility'))
        for screen, groups in (('AttendanceActivity', 'holder.rg, holder.rgAbsenceType'),
                               ('LiveClassActivity', 'holder.rg, holder.rgExcused')):
            source = next((MAIN / 'java').rglob(f'{screen}.kt')).read_text(encoding='utf-8')
            self.assertIn(f'arrangeAttendanceChoices({groups})', source)
        helper = next((MAIN / 'java').rglob('AttendanceChoiceLayout.kt')).read_text(encoding='utf-8')
        self.assertIn('group.orientation = LinearLayout.VERTICAL', helper)
        self.assertIn('ViewGroup.LayoutParams.MATCH_PARENT', helper)

    def test_roster_contact_actions_are_named_and_missing_numbers_disable_them(self):
        roster = ET.parse(RES / 'layout/item_live_roster.xml')
        for id_, name in (('btnCallStudent', 'student'), ('btnCallParent', 'parent')):
            button = roster.find(f".//*[@{ANDROID}id='@+id/{id_}']")
            self.assertEqual('com.google.android.material.button.MaterialButton', button.tag)
            self.assertEqual(f'@string/rebuild_live_call_{name}', button.get(ANDROID + 'text'))
        screen = next((MAIN / 'java').rglob('LiveRosterActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('btnCallStudent.isEnabled = item.studentMobile.isNotBlank()', screen)
        self.assertIn('btnCallParent.isEnabled = item.parentMobile.isNotBlank()', screen)

    def test_invoice_review_has_separate_scope_total_and_payment_details(self):
        review = ET.parse(RES / 'layout/dialog_invoice_review.xml')
        fields = [v.get(ANDROID + 'id') for v in review.iter() if v.get(ANDROID + 'id')]
        self.assertEqual(['@+id/tvInvoiceReviewScope', '@+id/tvInvoiceReviewTotal', '@+id/tvInvoiceReviewDetails'], fields)
        invoice = next((MAIN / 'java').rglob('InvoiceActivity.kt')).read_text(encoding='utf-8')
        message = invoice.split('val reviewScope =', 1)[1].split('val confirmationMessage', 1)[0]
        self.assertIn('R.string.redesign_invoice_review_student', message)
        self.assertIn('classLine', message)
        self.assertIn('R.id.tvInvoiceReviewScope).text = reviewScope', invoice)
        self.assertIn('generation != selectionGeneration || paymentInProgress', invoice)
        form = ET.parse(RES / 'layout/activity_invoice.xml')
        for group_id in ('rgTargetWallet', 'rgTeacherPaymentMethod', 'rgPaymentMethod'):
            group = form.find(f".//RadioGroup[@{ANDROID}id='@+id/{group_id}']")
            self.assertEqual('vertical', group.get(ANDROID + 'orientation'))
            self.assertEqual(3, len(list(group)))
            for button in group:
                self.assertEqual('match_parent', button.get(ANDROID + 'layout_width'))
                self.assertEqual('@dimen/min_touch_target', button.get(ANDROID + 'minHeight'))

    def test_finance_and_transaction_amounts_have_room_to_wrap(self):
        finance = ET.parse(RES / 'layout/activity_student_class_finance.xml')
        cards = finance.findall('.//com.google.android.material.card.MaterialCardView')
        self.assertEqual(3, len(cards))
        for card, id_ in zip(cards, ('tvClassFinanceDebt', 'tvClassFinanceStats', 'classFinanceTransactionRows')):
            self.assertIsNotNone(card.find(f".//*[@{ANDROID}id='@+id/{id_}']"))
        for file, id_ in (('item_transaction_admin', 'tvAmount'), ('activity_transaction_manage', 'tvTotalSum')):
            node = ET.parse(RES / f'layout/{file}.xml').find(f".//*[@{ANDROID}id='@+id/{id_}']")
            self.assertEqual('match_parent', node.get(ANDROID + 'layout_width'))
            self.assertEqual('wrap_content', node.get(ANDROID + 'layout_height'))

    def test_debtors_tools_scroll_without_displacing_result_list_or_retry(self):
        debtors = ET.parse(RES / 'layout/activity_debtors.xml').getroot()
        controls = debtors.find(f"./ScrollView[@{ANDROID}id='@+id/debtorsControls']")
        for id_ in ('etDebtorsSearch', 'tvDebtorsSummary', 'btnDebtorsExport'):
            self.assertIsNotNone(controls.find(f".//*[@{ANDROID}id='@+id/{id_}']"))
        results = debtors.find(f"./*[@{ANDROID}id='@+id/rvDebtors']")
        self.assertGreater(int(results.get(ANDROID + 'layout_weight')), int(controls.get(ANDROID + 'layout_weight')))
        self.assertIsNotNone(debtors.find("./include[@layout='@layout/layout_people_load_state']"))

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
        past = next((MAIN / 'java').rglob('PastSessionsActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('R.layout.activity_past_sessions', past)
        self.assertNotIn('R.layout.dialog_ip_input', past)
        self.assertIn('IME_ACTION_SEARCH', past)
        ip = ET.parse(RES / 'layout/dialog_ip_input.xml')
        field = ip.find(f".//EditText[@{ANDROID}id='@+id/etIpInput']")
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
        past = next((MAIN / 'java').rglob('PastSessionsActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('if (row.can_edit && code != null)', past)
        self.assertIn('if (row.can_delete)', past)
        self.assertIn('SessionDeletionDialogs(this).confirmSession(', past)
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

    def test_teacher_queue_confirms_identity_and_sends_one_decision(self):
        screen = next((MAIN / 'java').rglob('PendingTeachersActivity.kt')).read_text(encoding='utf-8')
        confirm = screen.split('private fun confirmDecision(', 1)[1].split('\n    private fun ', 1)[0]
        self.assertIn('getString(message, teacher.displayName(this), branch)', confirm)
        self.assertIn('.setPositiveButton(action) { _, _ -> submitDecision(teacher.id, approve) }', confirm)
        submit = screen.split('private fun submitDecision(', 1)[1]
        self.assertLess(submit.index('if (working) return'), submit.index('api.approveTeacher(teacherId)'))
        self.assertIn('else api.rejectTeacher(teacherId)', submit)
        self.assertIn('state.failed(R.string.ptch_load_error)', screen)

    def test_parent_contact_never_uses_a_previous_query_for_new_results(self):
        screen = next((MAIN / 'java').rglob('ParentContactsActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('if (renderedQuery != query) rv.adapter = null', screen)
        self.assertIn('searchRequests.submit(debounce)', screen)
        self.assertIn('holder.btnCallParent.isEnabled = phone.isNotEmpty()', screen)
        self.assertIn('holder.btnSmsParent.isEnabled = phone.isNotEmpty()', screen)
        self.assertIn('Intent.ACTION_DIAL', screen)
        self.assertIn('Intent.ACTION_SENDTO', screen)

    def test_archive_load_more_keeps_previous_records_and_permission_checks(self):
        screen = next((MAIN / 'java').rglob('PeopleArchiveActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('if (!append) {\n            cursor = null\n            rows = emptyList()', screen)
        self.assertIn('if (append) getString(R.string.redesign_people_archive_more_error, rows.size)', screen)
        self.assertIn('(purge && !person.can_purge && selectedKind != "students")', screen)
        self.assertIn('ArchivePurgeConfirmation(code, confirmation)', screen)
        self.assertIn('R.string.people_archive_confirm_student_history', screen)
        self.assertIn('.setNegativeButton(R.string.common_cancel, null)', screen)

    def test_teacher_credentials_binds_changes_to_loaded_teacher_and_hides_password(self):
        screen = next((MAIN / 'java').rglob('TeacherCredentialsActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('teacherId != selectedTeacherId || teacherId != renderedTeacherId', screen)
        self.assertIn('if (selectedTeacherId != teacherId) return@launch', screen)
        self.assertIn('api.resetPassword(teacherId)', screen)
        self.assertIn('tvCurrentPassword.text = if (visible) password else null', screen)
        layout = ET.parse(RES / 'layout/activity_teacher_credentials.xml')
        password = next(v for v in layout.iter() if v.get(ANDROID + 'id') == '@+id/tvCurrentPassword')
        self.assertEqual('gone', password.get(ANDROID + 'visibility'))
        self.assertEqual('false', password.get(ANDROID + 'saveEnabled'))

    def test_class_finance_distinguishes_unknown_transactions_from_zero(self):
        screen = next((MAIN / 'java').rglob('StudentClassFinanceActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('getStudentClassFinance(studentId, enrollmentId)', screen)
        self.assertIn('state.failed(R.string.class_finance_error)', screen)
        self.assertIn('tx.amount?.let', screen)
        self.assertIn('redesign_class_finance_amount_unknown', screen)
        self.assertIn('"%+,d"', screen)

    def test_debtor_reports_keep_sort_order_and_clear_cross_query_data(self):
        screen = next((MAIN / 'java').rglob('DebtorsActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('if (appliedQuery != search)', screen)
        self.assertIn('report = null', screen)
        self.assertIn('compareByDescending<DebtorRow> { it.total_debt }', screen)
        self.assertIn('Intent.ACTION_DIAL', screen)
        self.assertIn('redesign_debtors_wallet', screen)
        self.assertIn('endpointUrl = "${base}exports/debtors"', screen)

    def test_transaction_edit_validates_inline_and_uses_canonical_receipt_id(self):
        screen = next((MAIN / 'java').rglob('TransactionManageActivity.kt')).read_text(encoding='utf-8')
        edit = screen.split('private fun showEditDialog(', 1)[1].split('\n    private fun ', 1)[0]
        self.assertIn('R.layout.dialog_transaction_amount', edit)
        self.assertIn('normalizePersianDigits', edit)
        self.assertIn('.setNegativeButton(R.string.common_cancel, null)', edit)
        self.assertLess(edit.index('field.error'), edit.index('dialog.dismiss()'))
        self.assertIn('putExtra("RECEIPT_ID", id.toString())', screen)
        self.assertIn('if (working || loadJob?.isActive == true) return', screen)

    def test_invoice_receipt_retry_cannot_resubmit_payment(self):
        screen = next((MAIN / 'java').rglob('InvoiceActivity.kt')).read_text(encoding='utf-8')
        review = screen.split('private fun showPaymentConfirmation(', 1)[1].split('\n    private fun ', 1)[0]
        self.assertIn('R.layout.dialog_invoice_review', review)
        self.assertIn('idempotency_key = idemKey', review)
        receipt = screen.split('private fun loadAndShowReceipt(', 1)[1].split('\n    private fun ', 1)[0]
        self.assertIn('paymentContent.visibility = View.GONE', receipt)
        self.assertIn('retryReceipt = { loadAndShowReceipt(', receipt)
        self.assertIn('receiptApi.getReceiptDetails', receipt)
        self.assertNotIn('submitPayment', receipt)
        self.assertIn('outState.putString("invoice_review_receipt", it)', screen)

    def test_dunning_separates_actions_drafts_and_recipient_details(self):
        page = ET.parse(RES / 'layout/activity_dunning.xml').getroot().find('./LinearLayout')
        tools = page.find(f"./ScrollView[@{ANDROID}id='@+id/dunningControls']")
        for id_ in ('btnSelectAll', 'btnDeselectAll', 'btnDunningRefresh', 'tvDunningResult', 'tvDunningEmpty'):
            self.assertIsNotNone(tools.find(f".//*[@{ANDROID}id='@+id/{id_}']"))
        draft_card = page.find('./com.google.android.material.card.MaterialCardView')
        self.assertGreater(int(draft_card.get(ANDROID + 'layout_weight')), int(tools.get(ANDROID + 'layout_weight')))
        self.assertIsNotNone(page.find(f"./*[@{ANDROID}id='@+id/fabSend']"))
        draft = ET.parse(RES / 'layout/item_dunning_draft.xml')
        for id_ in ('tvAmount', 'tvDueDate', 'tvParentMobile', 'tvSmsPreview'):
            node = draft.find(f".//*[@{ANDROID}id='@+id/{id_}']")
            self.assertEqual('match_parent', node.get(ANDROID + 'layout_width'), id_)
        source = next((MAIN / 'java').rglob('DunningActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('holder.tvAmount.text = formatAmount(item.amount)', source)
        self.assertIn('holder.tvSmsPreview.text = getString(R.string.phone_sms_installment_body, item.studentName)', source)

    def test_last_share_band_is_explicit_in_form_and_review(self):
        screen = ET.parse(RES / 'layout/activity_share_config.xml').getroot()
        band = screen.find(f".//*[@{ANDROID}id='@+id/et15']/..")
        self.assertIn('۱۵ نفر یا بیشتر', band.get(ANDROID + 'hint'))
        strings = ET.parse(RES / 'values/strings.xml')
        diff_format = strings.find("./string[@name='redesign_share_diff']").text
        self.assertEqual(3, len(diff_format.split(r'\n')))
        source = next((MAIN / 'java').rglob('ShareConfigActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('idx == fields.lastIndex', source)
        self.assertIn('R.string.rebuild_share_band_capped', source)

    def test_report_filters_and_money_use_full_rows_and_export_follows_preview(self):
        report = ET.parse(RES / 'layout/activity_report.xml')
        scope = report.find(f".//RadioGroup[@{ANDROID}id='@+id/rgReportScope']")
        self.assertEqual('vertical', scope.get(ANDROID + 'orientation'))
        for option in scope:
            self.assertEqual('match_parent', option.get(ANDROID + 'layout_width'))
            self.assertEqual('@dimen/min_touch_target', option.get(ANDROID + 'minHeight'))
        monthly = report.find(f".//*[@{ANDROID}id='@+id/cardMonthlySummary']")
        export = monthly.find(f".//*[@{ANDROID}id='@+id/btnExportFinancial']")
        self.assertEqual('false', export.get(ANDROID + 'enabled'))
        for id_ in ('tvMonthlyTotal', 'tvMonthlyCollected', 'tvMonthlyUncollected', 'tvYearlyTotal', 'tvStatementDebt'):
            row = report.find(f".//*[@{ANDROID}id='@+id/{id_}']/..")
            number = row.find(f"./*[@{ANDROID}id='@+id/{id_}']")
            self.assertEqual('vertical', row.get(ANDROID + 'orientation'), id_)
            self.assertEqual('match_parent', number.get(ANDROID + 'layout_width'), id_)

    def test_chart_text_values_precede_graphs_and_branch_metrics_stand_apart(self):
        page = ET.parse(RES / 'layout/activity_chart.xml').getroot()
        order = [node.get(ANDROID + 'id') for node in page.iter()]
        text = order.index('@+id/btnChartTextDetails')
        self.assertLess(text, order.index('@+id/barChart'))
        self.assertLess(text, order.index('@+id/cardEnrollmentFunnel'))
        for id_ in ('btnFilterWeek', 'btnFilterMonth', 'btnFilterQuarter'):
            node = page.find(f".//*[@{ANDROID}id='@+id/{id_}']")
            self.assertEqual('match_parent', node.get(ANDROID + 'layout_width'), id_)
            self.assertEqual('@dimen/min_touch_target', node.get(ANDROID + 'minHeight'), id_)
        for id_ in ('tvFunnelTotal', 'tvFunnelConverted', 'tvFunnelRate'):
            node = page.find(f".//*[@{ANDROID}id='@+id/{id_}']")
            self.assertEqual('@string/ds_value_placeholder', node.get(ANDROID + 'text'), id_)

    def test_dunning_only_previews_selected_installments_as_device_drafts(self):
        source = next((MAIN / 'java').rglob('DunningActivity.kt')).read_text(encoding='utf-8')
        review = source.split('private fun reviewSelected()', 1)[1].split('\n    private fun ', 1)[0]
        self.assertIn('it.installmentId in selectedIds', review)
        self.assertIn('draft.parentMobile', review)
        self.assertIn('PhoneSmsDrafts.review(this, batch.map', review)
        self.assertIn('R.string.phone_sms_installment_body', review)
        self.assertNotIn('sendBatch', source)
        self.assertNotIn('draft.suggestedMessage', review)


    def test_share_configuration_does_not_write_unloaded_or_unreviewed_amounts(self):
        source = next((MAIN / 'java').rglob('ShareConfigActivity.kt')).read_text(encoding='utf-8')
        loader = source.split('private fun loadData()', 1)[1].split('\n    private fun ', 1)[0]
        self.assertLess(loader.index('original = amounts'), loader.index('save.isEnabled = true'))
        review = source.split('private fun reviewChanges()', 1)[1].split('\n    private fun ', 1)[0]
        self.assertIn('amount == null || amount < 0', review)
        self.assertIn('before[it] != proposed[it]', review)
        self.assertIn('.setPositiveButton(R.string.action_save) { _, _ -> saveData(proposed) }', review)
        self.assertNotIn('?: 0', review)

    def test_audit_pagination_and_csv_use_the_applied_filter(self):
        source = next((MAIN / 'java').rglob('AuditTrailActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('if (reset) currentFilter() else appliedFilter ?: return', source)
        self.assertIn('repository.fetchPage(filter, pageToLoad, PAGE_SIZE)', source)
        export = source.split('private fun exportFilteredLogs()', 1)[1].split('\n    private fun ', 1)[0]
        self.assertIn('val filter = appliedFilter ?: return', export)
        self.assertIn('repository.collectForExport(filter,', export)
        diff = source.split('private fun showDiffDialog(', 1)[1].split('\n    private fun ', 1)[0]
        self.assertIn('item.changedFields', diff)
        self.assertIn('item.oldValues?.get(field)', diff)
        self.assertIn('item.newValues?.get(field)', diff)
        self.assertIn('if (item.studentId != null) View.VISIBLE else View.GONE', diff)

    def test_report_export_requires_a_rendered_preview_and_valid_jalali_end(self):
        source = next((MAIN / 'java').rglob('ReportActivity.kt')).read_text(encoding='utf-8')
        export = source.split('private fun exportFinancialReport()', 1)[1].split('\n    private fun ', 1)[0]
        self.assertIn('val filter = renderedFilter ?: return', export)
        self.assertIn('JalaliUtils.parseProjectDate(it) != null', export)
        self.assertIn('filter.teacherId?.let', export)
        self.assertIn('.setPositiveButton(R.string.redesign_report_export)', export)
        self.assertNotIn('acTeacherFilter', export)
        statement = source.split('private fun clearStatement()', 1)[1].split('\n    private fun ', 1)[0]
        self.assertIn('statementJob?.cancel()', statement)
        self.assertIn('currentStudentIdForPrint = null', statement)

    def test_chart_range_cancels_both_requests_and_resets_previous_results(self):
        source = next((MAIN / 'java').rglob('ChartActivity.kt')).read_text(encoding='utf-8')
        load = source.split('private fun loadAnalyticsForRange(', 1)[1].split('\n    private fun ', 1)[0]
        for marker in ('chartJob?.cancel()', 'funnelJob?.cancel()', 'chartData = null', 'charts.visibility = View.GONE'):
            self.assertLess(load.index(marker), load.index('loadChartData('))
        self.assertIn('getGregorianDateString(daysAgo), getGregorianDateString(0)', load)
        self.assertIn('if (isAdmin) loadEnrollmentFunnel', load)
        self.assertRegex(source, r'getChartData\([^\n]+\)\n\s+ensureActive\(\)')
        self.assertRegex(source, r'getEnrollmentFunnel\([^\n]+\)\n\s+ensureActive\(\)')
        self.assertIn('val data = chartData ?: return', source)
        self.assertIn('redesign_chart_students_scope', source)
        self.assertIn('redesign_chart_undated_note', source)

    def test_audit_filter_editor_scrolls_and_csv_confirms_the_applied_scope(self):
        trail = ET.parse(RES / 'layout/activity_audit_trail.xml')
        editor = trail.find(f".//ScrollView[@{ANDROID}id='@+id/auditFilterPanel']")
        for id_ in ('spAuditEntityType', 'spAuditAction', 'btnAuditFromDate', 'btnAuditToDate', 'btnAuditTrailRefresh'):
            control = editor.find(f".//*[@{ANDROID}id='@+id/{id_}']")
            self.assertEqual('match_parent', control.get(ANDROID + 'layout_width'), id_)
        trail_list = trail.find(f".//*[@{ANDROID}id='@+id/rvAuditTrail']")
        self.assertGreater(int(trail_list.get(ANDROID + 'layout_weight')), int(editor.get(ANDROID + 'layout_weight')))
        export = trail.find(f".//*[@{ANDROID}id='@+id/btnAuditTrailExport']")
        self.assertEqual('gone', export.get(ANDROID + 'visibility'))
        self.assertEqual('false', export.get(ANDROID + 'enabled'))
        source = next((MAIN / 'java').rglob('AuditTrailActivity.kt')).read_text(encoding='utf-8')
        review = source.split('private fun reviewExport()', 1)[1].split('private fun exportFilteredLogs()', 1)[0]
        self.assertIn('val filter = appliedFilter ?: return', review)
        self.assertIn('appliedFilterLabel(filter)', review)
        self.assertIn('if (appliedFilter == filter) exportFilteredLogs()', review)
        self.assertNotIn('currentFilter()', review)

    def test_audit_detail_keeps_both_historical_values_unabbreviated(self):
        diff = ET.parse(RES / 'layout/item_audit_diff.xml')
        for id_ in ('tvAuditDiffBefore', 'tvAuditDiffAfter'):
            node = diff.find(f"./*[@{ANDROID}id='@+id/{id_}']")
            self.assertEqual('true', node.get(ANDROID + 'textIsSelectable'))
        labels = next((MAIN / 'java').rglob('AuditTrailLabels.kt')).read_text(encoding='utf-8')
        self.assertIn('if (abbreviate && text.length > 60)', labels)
        source = next((MAIN / 'java').rglob('AuditTrailActivity.kt')).read_text(encoding='utf-8')
        dialog = source.split('private fun showDiffDialog(', 1)[1].split('private fun openEntity(', 1)[0]
        for value in ('oldValues', 'newValues'):
            self.assertIn(f'AuditTrailLabels.formatValue(item.{value}?.get(field), abbreviate = false)', dialog)
        self.assertNotIn('formatReferenceValue', dialog)

    def test_portal_details_show_the_loaded_identity_above_read_only_content(self):
        modal = ET.parse(RES / 'layout/dialog_portal_details.xml').getroot()
        self.assertEqual('ScrollView', modal.tag)
        ids = [v.get(ANDROID + 'id') for v in modal.find('LinearLayout')]
        self.assertEqual(['@+id/tvPortalDetailIdentity', '@+id/tvPortalDetailContent'], ids)
        shared = next((MAIN / 'java').rglob('PortalDetails.kt')).read_text(encoding='utf-8')
        self.assertIn('missing(profile.info.name)', shared)
        self.assertIn('R.id.tvPortalDetailIdentity).text = identity', shared)
        for role in ('Parent', 'Student'):
            page = ET.parse(RES / f'layout/activity_{role.lower()}_portal.xml')
            for key in ('WalletBalance', 'TotalDebt'):
                amount = page.find(f".//*[@{ANDROID}id='@+id/tv{role}{key}']")
                self.assertEqual('match_parent', amount.get(ANDROID + 'layout_width'))
        parent = ET.parse(RES / 'layout/activity_parent_portal.xml')
        hint = parent.find(f".//*[@{ANDROID}id='@+id/tvPortalSwitchChildHint']")
        self.assertEqual('gone', hint.get(ANDROID + 'visibility'))

    def test_audit_alert_drilldowns_do_not_mix_entity_types(self):
        dashboard = next((MAIN / 'java').rglob('AuditDashboardActivity.kt')).read_text(encoding='utf-8')
        modal = dashboard.split('private fun showAlert(', 1)[1].split('\n    inner class ', 1)[0]
        self.assertIn('if (item.entityId > 0)', modal)
        self.assertIn('redesign_alerts_note', modal)
        self.assertRegex(modal, r'"perfect_attendance"[^\n]+\n[^\n]+ClassDetailActivity[^\n]+"CLASS_ID"')
        self.assertRegex(modal, r'"rapid_deletion"[^\n]+\n[^\n]+AuditTrailActivity[^\n]+"AUDIT_TRANSACTION_ID"')
        self.assertNotIn('"suspicious_attendance"', modal)  # entity_id is a session, not a class
        audit = next((MAIN / 'java').rglob('AuditTrailActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('intent.getIntExtra("AUDIT_TRANSACTION_ID", -1)', audit)
        self.assertIn('spEntityType.setSelection(entityTypeValues.indexOf("transaction"))', audit)
        self.assertIn('etEntityId.setText(transactionId.toString())', audit)

    def test_portal_otp_is_not_saved_and_details_are_bound_to_loaded_profile(self):
        for role in ('student', 'parent'):
            with self.subTest(role=role):
                root = ET.parse(RES / f'layout/activity_{role}_portal.xml')
                otp = next(v for v in root.iter() if v.get(ANDROID + 'id') == '@+id/etOtpCode')
                self.assertEqual('false', otp.get(ANDROID + 'saveEnabled'))
                self.assertEqual('numberPassword', otp.get(ANDROID + 'inputType'))
                code = next((MAIN / 'java').rglob(f'{role.title()}PortalActivity.kt')).read_text(encoding='utf-8')
                saved_state = code.split('override fun onSaveInstanceState(', 1)[1].split('\n    private fun ', 1)[0]
                self.assertNotIn('outState.putString', saved_state)
                self.assertIn('val mobile = otpMobile ?: return@setOnClickListener', code)
                self.assertIn('SecureLoginStore.saveToken(this, token)', code)
                self.assertIn('if (busy) return', code)
                self.assertRegex(code, r'active(?:Child|Student)Profile\?\.let \{ showPortalDetails')
                self.assertIn('btnViewNotifications.setOnClickListener', code)
                self.assertIn('NotificationCenterActivity::class.java', code)
                self.assertIn('eligible = ::hasPortalSession, load = ::loadNotificationUnread', code)
        detail = next((MAIN / 'java').rglob('PortalDetails.kt')).read_text(encoding='utf-8')
        section_rows = detail.split('when (section)', 2)[1]
        self.assertEqual(6, len(re.findall(r'PortalSection\.[A-Z]+ ->', section_rows)))
        self.assertIn('profile.info.name', detail)
        self.assertNotIn('.setItems(', detail)  # details are read-only

    def test_parent_child_switch_reauthenticates_and_hides_previous_profile(self):
        source = next((MAIN / 'java').rglob('ParentPortalActivity.kt')).read_text(encoding='utf-8')
        switch = source.split('btnSwitchChild.setOnClickListener {', 1)[1].split('cancelChild.setOnClickListener', 1)[0]
        self.assertIn('returnToLogin()', switch)
        self.assertIn('redesign_portal_child_reverify', switch)
        reset = source.split('private fun returnToLogin()', 1)[1].split('\n    private fun ', 1)[0]
        self.assertIn('activeChildProfile = null', reset)
        self.assertIn('tempToken = ""', reset)
        select = source.split('private fun selectChild(', 1)[1].split('\n    private fun ', 1)[0]
        self.assertIn('if (busy || tempToken.isBlank() || child !in multipleChildrenList) return', select)
        self.assertIn('api.selectChild(ChildSelectRequest(selectionToken, child.id))', select)
        self.assertIn('if (saveSession(res.token)) renderDashboard()', select)
        dashboard = source.split('private suspend fun renderDashboard()', 1)[1]
        self.assertLess(dashboard.index('flipper.visibility = View.GONE'), dashboard.index('api.getChildProfile()'))
        self.assertLess(dashboard.index('activeChildProfile = profile'), dashboard.index('flipper.displayedChild = 2'))

    def test_grade_context_and_draft_description_are_visible_before_the_write(self):
        page = ET.parse(RES / 'layout/activity_submit_grade.xml')
        context = page.find(f".//*[@{ANDROID}id='@+id/tvSubmitGradeHeader']")
        button = page.find(f".//*[@{ANDROID}id='@+id/btnSubmitGradeFinal']")
        self.assertEqual('match_parent', context.get(ANDROID + 'layout_width'))
        self.assertEqual('@string/redesign_grade_review', button.get(ANDROID + 'text'))
        source = next((MAIN / 'java').rglob('SubmitGradeActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('data.description.takeIf { it.isNotBlank() }', source)
        self.assertIn('setMessage(summary.joinToString', source)

    def test_homework_creation_reviews_the_same_request_and_reserves_list_space(self):
        page = ET.parse(RES / 'layout/activity_homework_list.xml')
        form = page.find(f".//ScrollView[@{ANDROID}id='@+id/homeworkCreateScroll']")
        rows = page.find(f".//*[@{ANDROID}id='@+id/rvHomeworks']/..")
        self.assertEqual('gone', form.get(ANDROID + 'visibility'))
        self.assertGreater(int(rows.get(ANDROID + 'layout_weight')), int(form.get(ANDROID + 'layout_weight')))
        self.assertIsNotNone(form.find(f".//*[@{ANDROID}id='@+id/tvHomeworkCreateScope']"))
        source = next((MAIN / 'java').rglob('HomeworkActivity.kt')).read_text(encoding='utf-8')
        review = source.split('private fun createHomework()', 1)[1].split('private fun publishHomework(', 1)[0]
        self.assertIn('request.title, request.due_date', review)
        self.assertIn('setPositiveButton(R.string.rebuild_homework_confirm) { _, _ -> publishHomework(request) }', review)
        self.assertNotIn('api.createHomework', review)
        self.assertIn('request.course_id != courseId || writing', source)

    def test_exam_entry_and_report_have_distinct_identity_and_status_rows(self):
        entry = ET.parse(RES / 'layout/item_exam_entry.xml').getroot()
        self.assertEqual('true', entry.get(ANDROID + 'focusable'))
        ids = [v.get(ANDROID + 'id') for v in entry.find('LinearLayout')]
        self.assertEqual(['@+id/tvExamEntryTitle', '@+id/tvExamEntryContext', '@+id/tvExamEntryStatus'], ids)
        modal = ET.parse(RES / 'layout/dialog_exam_report.xml').getroot()
        self.assertEqual('ScrollView', modal.tag)
        ids = [v.get(ANDROID + 'id') for v in modal.find('LinearLayout')]
        self.assertEqual(['@+id/tvExamReportIdentity', '@+id/tvExamReportContent'], ids)
        source = next((MAIN / 'java').rglob('ExamActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('scroller.post { scroller.scrollTo(0, 0) }', source)
        self.assertIn('downloadReportCardPdf(studentId)', source)

    def test_calendar_room_form_is_separate_and_weekly_rows_use_distinct_labels(self):
        page = ET.parse(RES / 'layout/activity_calendar.xml')
        form = page.find(f".//ScrollView[@{ANDROID}id='@+id/calendarRoomForm']")
        rooms = page.find(f".//*[@{ANDROID}id='@+id/rvRooms']/..")
        self.assertEqual('gone', form.get(ANDROID + 'visibility'))
        self.assertGreater(int(rooms.get(ANDROID + 'layout_weight')), int(form.get(ANDROID + 'layout_weight')))
        source = next((MAIN / 'java').rglob('CalendarActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('staffActions.visibility = if (staff) View.VISIBLE else View.GONE', source)
        self.assertIn('R.id.calendarRoomForm).visibility = staffActions.visibility', source)
        card = source.split('val scheduleLabel =', 1)[1].split('holder.itemView.setOnClickListener', 1)[0]
        self.assertIn('R.string.redesign_calendar_weekly', card)
        self.assertIn('R.string.redesign_calendar_event_date', card)

    def test_grade_review_binds_student_course_and_validated_values(self):
        source = next((MAIN / 'java').rglob('SubmitGradeActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('if (studentId <= 0 || courseId <= 0)', source)
        self.assertIn('ClassManagementActivity::class.java', source)
        self.assertIn('maximum.error', source)
        self.assertIn('InputValidation.isValidScore(value, max)', source)
        self.assertIn('GradeSubmitData(student_id = studentId, course_id = courseId', source)
        self.assertIn('setPositiveButton(R.string.redesign_grade_confirm) { _, _ -> sendGrade(data, submit, fields) }', source)
        self.assertIn('redesign_grade_unknown', source)

    def test_homework_upload_has_review_and_never_grades_fixture_students(self):
        source = next((MAIN / 'java').rglob('HomeworkActivity.kt')).read_text(encoding='utf-8')
        api = next((MAIN / 'java').rglob('HomeworkNetworkApi.kt')).read_text(encoding='utf-8')
        self.assertNotIn('submitMockSubmission', source)
        self.assertNotIn('mockSubmissions', source)
        self.assertNotIn('api.gradeSubmission(', source)
        self.assertIn('ActivityResultContracts.GetContent()', source)
        self.assertIn('setPositiveButton(R.string.redesign_hw_send) { _, _ -> sendFile(hw, uri, extension) }', source)
        self.assertIn('activeHomework?.id != hw.id', source)
        self.assertIn('output.size() + read > max', source)
        self.assertIn('api.submitHomework(hw.id, part)', source)
        self.assertIn('@POST("homework/submissions/{homework_id}/submit")', api)

    def test_exam_only_submits_reviewed_answers_and_retains_attempt_on_unknown_result(self):
        source = next((MAIN / 'java').rglob('ExamActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('if (busy || role != "student" || item.status != "pending") return', source)
        self.assertIn('ViewModelProvider(this)[ExamDraft::class.java]', source)
        self.assertIn('draft.frozenPayload ?: draft.questions.map', source)
        self.assertIn('setPositiveButton(R.string.exam_finish_btn) { _, _ -> submitAllAnswersToServer(attemptId, payload) }', source)
        submit = source.split('private fun submitAllAnswersToServer(', 1)[1].split('\n    private fun ', 1)[0]
        self.assertLess(submit.index('api.submitAttempt('), submit.index('draft.attemptId = -1'))
        self.assertIn('redesign_exam_submit_uncertain', submit)
        self.assertIn('mimeType = "application/pdf"', source)

    def test_calendar_date_and_conflict_scopes_follow_real_records(self):
        source = next((MAIN / 'java').rglob('CalendarActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('entries.filter { dateFor(it) == date }', source)
        self.assertIn('if (item.type.equals("class", ignoreCase = true)) return null', source)
        self.assertIn('JalaliUtils.gregorianToJalali', source)
        self.assertIn('teacherApi.getTeachers()', source)
        self.assertIn('R.layout.dialog_calendar_conflict', source)
        self.assertIn('ConflictCheckRequest(teacher.id, room?.id, day, time)', source)
        self.assertIn('redesign_calendar_exact_note', source)
        self.assertNotIn('R.layout.activity_add_class', source)

    def test_notification_status_and_date_wrap_separately_from_title(self):
        row = ET.parse(RES / 'layout/item_notification.xml').getroot().find('LinearLayout')
        for id_ in ('tvNotifReadStatus', 'tvNotifDate'):
            field = row.find(f"./*[@{ANDROID}id='@+id/{id_}']")
            self.assertEqual('match_parent', field.get(ANDROID + 'layout_width'), id_)
        screen = ET.parse(RES / 'layout/activity_notification_list.xml')
        mark_all = screen.find(f".//*[@{ANDROID}id='@+id/btnMarkAllRead']")
        self.assertEqual('@string/rebuild_notif_mark_all_account', mark_all.get(ANDROID + 'text'))
        self.assertEqual('false', mark_all.get(ANDROID + 'enabled'))

    def test_messenger_broadcast_editor_does_not_displace_conversations_or_change_audience(self):
        page = ET.parse(RES / 'layout/activity_message_list.xml')
        editor = page.find(f".//ScrollView[@{ANDROID}id='@+id/broadcastScroll']")
        inbox = page.find(f".//*[@{ANDROID}id='@+id/rvConversations']/..")
        self.assertGreater(int(inbox.get(ANDROID + 'layout_weight')), int(editor.get(ANDROID + 'layout_weight')))
        self.assertEqual('gone', editor.get(ANDROID + 'visibility'))
        self.assertIsNotNone(editor.find(f".//*[@{ANDROID}id='@+id/tvBroadcastAudience']"))
        compose = page.find(f".//*[@{ANDROID}id='@+id/etComposeMessage']")
        self.assertEqual('match_parent', compose.get(ANDROID + 'layout_width'))
        self.assertEqual('false', compose.get(ANDROID + 'saveEnabled'))
        source = next((MAIN / 'java').rglob('MessageActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('broadcastTarget()?.let { (_, scope) ->', source)
        self.assertIn('val target = broadcastTarget() ?: return', source)
        self.assertIn('BroadcastMessageRequest(target.first, null, body)', source)

    def test_phone_sms_help_is_persistent_and_legacy_history_is_read_only(self):
        page = ET.parse(RES / 'layout/activity_sms.xml')
        send = page.find(f".//*[@{ANDROID}id='@+id/llSendSmsContainer']")
        self.assertIsNotNone(send.find(f".//TextView[@{ANDROID}text='@string/phone_sms_help']"))
        self.assertIsNotNone(page.find(f".//TextView[@{ANDROID}text='@string/phone_sms_legacy_history']"))
        status = send.find(f".//*[@{ANDROID}id='@+id/tvSmsSendStatus']")
        self.assertEqual('polite', status.get(ANDROID + 'accessibilityLiveRegion'))
        self.assertEqual('gone', status.get(ANDROID + 'visibility'))
        files = MAIN / 'java/com/example/kharazmiadmin'
        self.assertIn('R.id.btnSmsRefreshHistory).setOnClickListener { fetchHistory() }', (files / 'SmsActivity.kt').read_text())
        self.assertIn('@GET("sms/history")', (files / 'SmsApi.kt').read_text())
        self.assertNotIn('@POST', (files / 'SmsApi.kt').read_text())


    def test_crm_review_shows_followup_effect_and_hides_duplicate_conversion_card(self):
        page = ET.parse(RES / 'layout/activity_crm_leads.xml')
        conversion = page.find(f".//*[@{ANDROID}id='@+id/crmConversionCard']")
        self.assertEqual('gone', conversion.get(ANDROID + 'visibility'))
        self.assertIsNotNone(conversion.find(f".//*[@{ANDROID}id='@+id/btnConvertLead']"))
        source = next((MAIN / 'java').rglob('CrmLeadsActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('if (lead.status == "REGISTERED") View.GONE else View.VISIBLE', source)
        review = source.split('private fun reviewFollowUp()', 1)[1].split('private fun reviewConversion()', 1)[0]
        self.assertIn('R.string.rebuild_crm_note_effect', review)
        self.assertIn('lead.name, actualNext, request.notes, lead.mobile', review)

    def test_notifications_require_explicit_read_action_and_keep_unknown_count_distinct(self):
        source = next((MAIN / 'java').rglob('NotificationCenterActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('item.is_read != true', source)
        self.assertIn('setNeutralButton(R.string.redesign_notif_mark_read) { _, _ -> updateRead(item.id) }', source)
        self.assertIn('redesign_notif_all_scope', source)
        self.assertIn('redesign_notif_count_unknown', source)
        self.assertIn('outState.putInt("notification_filter", selectedFilter)', source)

    def test_automation_requires_admin_and_previews_before_a_scoped_execution(self):
        root = MAIN / 'java/com/example/kharazmiadmin'
        manifest = ET.parse(MAIN / 'AndroidManifest.xml')
        target = next(a for a in manifest.findall('./application/activity')
                      if a.get(ANDROID + 'name') == '.AutomationRulesActivity')
        self.assertEqual('false', target.get(ANDROID + 'exported'))
        activity = (root / 'AutomationRulesActivity.kt').read_text()
        self.assertIn('getString("USER_SUB_ROLE", null) != "admin"', activity)
        self.assertLess(activity.index('api.execute(row.id, true)'), activity.index('api.execute(row.id, false)'))
        self.assertIn('if (row == null) false else null', activity)
        self.assertIn('@Query("rule_id") id: Int', (root / 'AutomationApi.kt').read_text())

    def test_analytics_uses_applied_scope_revision_and_explicit_document_picker(self):
        root = MAIN / 'java/com/example/kharazmiadmin'
        page = (root / 'AnalyticalReportsActivity.kt').read_text()
        self.assertIn('"revision" to page.revision', page)
        self.assertIn('applied ?: return@work', page)
        self.assertIn('ActivityResultContracts.CreateDocument(XLSX)', page)
        self.assertIn('ActivityResultContracts.CreateDocument("application/pdf")', page)
        self.assertIn('api.getPdfData(page.tab, filters)', page)
        self.assertIn('api.downloadWorkbook(page.tab, filters)', page)
        pdf = (root / 'AnalyticalPdf.kt').read_text()
        self.assertIn('TextDirectionHeuristics.RTL', pdf)
        self.assertIn('R.font.vazirmatn_regular', pdf)

    def test_teacher_self_photo_has_real_confirmation_and_one_shared_photo_loader(self):
        root = MAIN / 'java/com/example/kharazmiadmin'
        manifest = ET.parse(MAIN / 'AndroidManifest.xml')
        node = next(a for a in manifest.findall('./application/activity')
                    if a.get(ANDROID + 'name') == '.TeacherSelfProfileActivity')
        self.assertEqual('false', node.get(ANDROID + 'exported'))
        profile = (root / 'TeacherSelfProfileActivity.kt').read_text()
        preview = profile.split('private fun preview(', 1)[1].split('private suspend fun localJpeg(', 1)[0]
        self.assertIn('ActivityResultContracts.PickVisualMedia()', profile)
        self.assertIn('setPositiveButton(R.string.teacher_self_save) { _, _ -> upload(bytes) }', preview)
        self.assertNotIn('api.', preview)
        self.assertIn('JalaliUtils.gregorianToJalali(', profile)
        dashboard = (root / 'TeacherDashboardActivity.kt').read_text()
        self.assertIn('TeacherSelfProfileActivity::class.java', dashboard)
        for source in (profile, dashboard, (root / 'TeacherProfileActivity.kt').read_text()):
            self.assertIn('TeacherAvatar.bind(', source)
        avatar = (root / 'TeacherAvatar.kt').read_text()
        self.assertIn('DiskCacheStrategy.NONE', avatar)
        self.assertIn('skipMemoryCache(true)', avatar)

    def test_rate_advice_separates_admin_publication_and_teacher_reading(self):
        root = MAIN / 'java/com/example/kharazmiadmin'
        admin = (root / 'RateAdviceActivity.kt').read_text()
        teacher = (root / 'TeacherRateAdvice.kt').read_text()
        dashboard = (root / 'TeacherDashboardActivity.kt').read_text()
        entry = ET.parse(RES / 'layout/activity_teacher_dashboard.xml').find(
            f".//*[@{ANDROID}id='@+id/btnTeacherRateAdvice']")
        self.assertEqual('@dimen/min_touch_target', entry.get(ANDROID + 'minHeight'))
        self.assertIn('getString("USER_SUB_ROLE", null) != "admin"', admin)
        self.assertIn('setPositiveButton(R.string.rate_advice_publish)', admin)
        self.assertIn('draft = RateAdviceDraft(baseline.branch_id ?: return, published?.revision', admin)
        self.assertIn('TeacherRateAdvice(this, teacherId, rateAdviceButton', dashboard)
        self.assertIn('setOnClickListener { open(manual = true) }', teacher)
        self.assertIn('setNeutralButton(R.string.rate_advice_hide)', teacher)
        self.assertIn('prefs.edit().putString(key, notice.revision)', teacher)
        self.assertNotIn('publishRateAdvice', teacher)

    def test_gap_routes_are_staff_only_and_phone_notifications_are_generic(self):
        root = MAIN / 'java/com/example/kharazmiadmin'
        manifest = ET.parse(MAIN / 'AndroidManifest.xml')
        for name in ('.MessageActivity', '.PushMessagingService'):
            node = next(x for x in manifest.find('./application') if x.get(ANDROID + 'name') == name)
            self.assertEqual('false', node.get(ANDROID + 'exported'))
        self.assertIn('dashboardSubRole == "admin"', (root / 'MainActivity.kt').read_text())
        self.assertIn('MessageActivity::class.java', (root / 'TeacherDashboardActivity.kt').read_text())
        phone = (root / 'GapPhoneNotifications.kt').read_text()
        self.assertIn('data["realm"] != realm', phone)
        self.assertIn('ownerMatches(context, owner, role)', phone)
        self.assertIn('FLAG_IMMUTABLE', phone)
        self.assertIn('R.string.gap_push_generic_chat', phone)
        self.assertNotIn('data["body"]', phone)

    def test_conversation_scope_is_bound_before_send_and_stale_reads_are_discarded(self):
        source = next((MAIN / 'java').rglob('MessageActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('if (active?.id != id) return@launch', source)
        self.assertIn('readJob?.cancel()', source)
        self.assertIn('if (id != loadedChat || chat.type == "broadcast") return', source)
        self.assertIn('api.sendMessage(id, request)', source)
        self.assertIn('attempted[id] = request', source)
        self.assertIn('ConversationCreateRequest(title, kind, members.map { it.id }, members.map { it.role })', source)
        self.assertIn('api.getContacts()', source)
        self.assertNotIn('AdminListApi', source)
        self.assertIn('setPositiveButton(R.string.redesign_msg_confirm_send)', source)

    def test_sms_review_requires_confirmation_and_hands_off_one_number_only(self):
        files = MAIN / 'java/com/example/kharazmiadmin'
        entry = (files / 'SmsActivity.kt').read_text()
        bridge = (files / 'PhoneSmsDrafts.kt').read_text()
        self.assertIn('selectedGroup() ?: run', entry)
        self.assertIn('it != "teachers" && it != "manual"', entry)
        self.assertIn('api.phoneRecipients(group, term, day)', entry)
        self.assertIn('BooleanArray(valid.size)', bridge)
        self.assertIn('setPositiveButton(R.string.phone_sms_open)', bridge)
        self.assertIn('Uri.fromParts("smsto", number, null)', bridge)
        self.assertIn('ActivityNotFoundException', bridge)
        self.assertNotIn('SEND_SMS', (MAIN / 'AndroidManifest.xml').read_text())
        self.assertNotIn('SmsManager', bridge)

    def test_debtor_reminders_require_loaded_admin_scope_and_minimize_sms_text(self):
        files = MAIN / 'java/com/example/kharazmiadmin'
        debtor = (files / 'DebtorsActivity.kt').read_text()
        review = debtor.split('private fun chooseDebtorSms()', 1)[1].split('\n    private fun ', 1)[0]
        self.assertIn('btnSms.isEnabled = false', debtor)
        self.assertIn('btnSms.isEnabled = rows.isNotEmpty()', debtor)
        self.assertIn('== "admin"', debtor)
        self.assertIn('!btnSms.isVisible || !btnSms.isEnabled', review)
        self.assertIn('it.total_debt > 0', review)
        self.assertIn('PhoneSmsDrafts.select(this, drafts)', review)
        self.assertIn('R.string.phone_sms_debt_body, row.student_name)', review)
        self.assertNotIn('national_code', review)
        self.assertNotIn('formatMoney', review)
        self.assertIn('R.id.btnTeacherPhoneSms', (files / 'TeacherDashboardActivity.kt').read_text())


    def test_crm_conversion_uses_the_reviewed_lead_and_preserves_status_on_notes(self):
        source = next((MAIN / 'java').rglob('CrmLeadsActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('if (lead.status == "NEW") "CONTACTED" else null', source)
        self.assertIn('api.addNotes(lead.id, request)', source)
        self.assertIn('if (selection?.id == lead.id)', source)
        self.assertIn('api.convertLead(lead.id)', source)
        self.assertIn('outState.putInt("lead_filter", filterIndex)', source)

    def test_settings_does_not_save_secrets_in_dialog_state(self):
        for name in ('dialog_change_mobile', 'dialog_change_password'):
            root = ET.parse(RES / 'layout' / (name + '.xml'))
            secrets = [v for v in root.iter() if 'Password' in v.get(ANDROID + 'inputType', '')]
            self.assertTrue(secrets)
            self.assertTrue(all(v.get(ANDROID + 'saveEnabled') == 'false' for v in secrets))
        source = next((MAIN / 'java').rglob('SettingsActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('withTimeoutOrNull(3000)', source)
        self.assertIn('SecureLoginStore.clearToken', source)
        self.assertIn('dialog.getButton(android.content.DialogInterface.BUTTON_POSITIVE)', source)

    def test_institute_form_does_not_overwrite_unrelated_server_defaults(self):
        source = next((MAIN / 'java').rglob('InstituteSettingsActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('val original = baseline ?: return', source)
        self.assertIn('expected.add(key, before)', source)
        self.assertIn('changes.add(key, value)', source)
        self.assertIn('add("changes", changes); add("expected", expected)', source)
        self.assertIn('api.updateSection(section.key', source)
        self.assertIn('result.values.entrySet().forEach', source)
        self.assertNotIn('api.updateSettings(', source)
        self.assertIn('state.failed(R.string.redesign_institute_logo_refresh_error)', source)
        preview = source.split('private fun previewPrint()', 1)[1].split('private fun inputLayout', 1)[0]
        self.assertNotIn('api.', preview)

    def test_design_gallery_is_local_and_does_not_change_global_theme(self):
        source = next((MAIN / 'java').rglob('DesignSystemActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('delegate.localNightMode = previewMode', source)
        self.assertNotIn('setDefaultNightMode', source)
        self.assertNotIn('RetrofitClient', source)
        self.assertIn('previewState.failed', source)

    def test_institute_review_and_logo_are_separate_and_fields_keep_their_contract(self):
        root = ET.parse(RES / 'layout/activity_institute_settings.xml').getroot()
        scroll = root.find('ScrollView')
        self.assertIsNotNone(root.find("include[@layout='@layout/layout_people_load_state']"))
        groups = [
            ('rebuild_institute_contact', {'etName': 'text', 'etPhone': 'phone',
                                           'etEmail': 'textEmailAddress', 'etAddress': 'textMultiLine'}),
            ('rebuild_institute_statement', {'etStatementCard': 'text', 'etInstituteFooter': 'textMultiLine'}),
            ('rebuild_institute_limits', {'etLiveMaxMinutes': 'number'}),
            ('wave6_alerts', {'etTeacherSettlementAlertDays': 'number'}),
            ('rebuild_institute_logo', {}),
        ]
        cards = scroll.findall('LinearLayout/com.google.android.material.card.MaterialCardView')
        self.assertEqual(len(cards), len(groups))
        for card, (heading, input_types) in zip(cards, groups):
            title = card.find(f"LinearLayout/TextView[@{ANDROID}text='@string/{heading}']")
            self.assertEqual(title.get(ANDROID + 'accessibilityHeading'), 'true')
            fields = card.iter('com.google.android.material.textfield.TextInputEditText')
            self.assertEqual({e.get(ANDROID + 'id').split('/')[-1]: e.get(ANDROID + 'inputType')
                              for e in fields}, input_types)
        logo = cards[-1].find(f".//*[@{ANDROID}id='@+id/btnInstituteLogo']")
        review_buttons = [scroll.find(f".//*[@{ANDROID}id='@+id/btnSaveInstitute{section}']")
                          for section in ('Identity', 'Print', 'Classes', 'Alerts')]
        self.assertTrue(all(button.get(ANDROID + 'text') == '@string/redesign_institute_review' for button in review_buttons))
        for action in [logo, *review_buttons]:
            self.assertEqual(action.get(ANDROID + 'enabled'), 'false')
        source = next((MAIN / 'java').rglob('InstituteSettingsActivity.kt')).read_text(encoding='utf-8')
        self.assertIn('teacherAccess, printPreview, logoAction', source)
        self.assertIn('R.string.wave6_teacher_access_warning', source)
        self.assertIn('inputLayout(field).error = getString(message)', source)
        self.assertIn('field.requestFocus()', source)
        self.assertIn('requestPermissions(arrayOf(android.Manifest.permission.CAMERA), 101)', source)

    def test_catalog_links_every_section_and_keeps_preview_local(self):
        root = ET.parse(RES / 'layout/activity_design_system.xml').getroot()
        scroll = root.find('androidx.core.widget.NestedScrollView')
        self.assertIsNotNone(root.find(f"LinearLayout/*[@{ANDROID}id='@+id/btnCatalogSection']"))
        source = next((MAIN / 'java').rglob('DesignSystemActivity.kt')).read_text(encoding='utf-8')
        destinations = re.findall(r'R.string.(\w+) to R.id.(catalog\w+)', source)
        self.assertEqual(len(destinations), 10)
        self.assertEqual(len({id_ for _, id_ in destinations}), 10)
        for title, id_ in destinations:
            heading = scroll.find(f".//*[@{ANDROID}id='@+id/{id_}']")
            self.assertEqual(heading.get(ANDROID + 'text'), f'@string/{title}')
            self.assertEqual(heading.get(ANDROID + 'accessibilityHeading'), 'true')
        self.assertIn('scroll.offsetDescendantRectToMyCoords(heading, bounds)', source)
        self.assertIn('sample.setText(R.string.rebuild_catalog_long_sample)', source)
        self.assertIn('3 -> previewState.ready()', source)
        swatches = [node for node in scroll.iter('TextView')
                    if node.get(ANDROID + 'text', '').startswith('@string/ds_color_')
                    and node.get(ANDROID + 'layout_width') == '0dp']
        self.assertEqual(len(swatches), 12)
        self.assertTrue(all(e.get(ANDROID + 'layout_weight') == '1' for e in swatches))

    def test_class_wave_preserves_visible_actions_and_input_contracts(self):
        def layout(name):
            return ET.parse(RES / f'layout/{name}.xml').getroot()

        def node(root, id_):
            return next(e for e in root.iter() if e.get(ANDROID + 'id', '').endswith('/' + id_))

        mgmt = layout('activity_class_management')
        section = next(e for e in mgmt.iter('LinearLayout') if node(mgmt, 'rvClasses') in list(e))
        self.assertEqual(list(section)[-2:], [node(mgmt, 'rvClasses'), node(mgmt, 'fabAddClass')])
        self.assertEqual(node(mgmt, 'fabAddClass').tag, 'com.google.android.material.button.MaterialButton')
        self.assertEqual(node(mgmt, 'llClassBulkContainer').get(ANDROID + 'visibility'), 'gone')
        row = layout('item_class_row')
        chips = row.find('.//com.google.android.material.chip.ChipGroup')
        self.assertIn(node(row, 'chipSessionCount'), list(chips))
        parents = {child: parent for parent in row.iter() for child in parent}
        invoice, suspend = node(row, 'btnRegisterInvoice'), node(row, 'btnSuspend')
        self.assertEqual(list(parents[invoice]), [invoice, suspend])
        for id_ in ('tvTeacherDebt', 'tvInstituteDebt'):
            self.assertEqual(node(row, id_).get(ANDROID + 'layout_width'), 'match_parent')

        form = layout('activity_add_class')
        cards = form.findall('.//com.google.android.material.card.MaterialCardView')
        self.assertEqual(len(cards), 3)
        for id_, typ in {'etClassTitle': 'text', 'acTeacher': 'text', 'acGrade': 'none',
                         'acEduType': 'none', 'etTeacherPrice': 'number', 'etTeacherSessionTotal': 'number'}.items():
            self.assertEqual(node(form, id_).get(ANDROID + 'inputType'), typ)
        self.assertIn(node(form, 'btnColorPicker'), list(cards[2].iter()))

        dashboard = layout('activity_class_dashboard')
        controls = [node(dashboard, id_) for id_ in ('btnNewSession', 'btnSessionHistory', 'btnStudentList', 'btnFinancial')]
        self.assertEqual([e for e in dashboard.iter() if e in controls], controls)
        self.assertTrue(all(e.get(ANDROID + 'clickable') == 'true' for e in controls))
        setup = layout('activity_class_setup')
        scroll = setup.find('ScrollView')
        self.assertIn(node(setup, 'btnAddStudent'), list(scroll.iter()))
        self.assertNotIn(node(setup, 'btnFinalizeClass'), list(scroll.iter()))
        self.assertEqual(node(setup, 'classSetupRosterStatus').get(ANDROID + 'accessibilityLiveRegion'), 'polite')

    def test_people_wave5_keeps_confirmation_controls_and_real_list_hosts(self):
        def layout(name):
            return ET.parse(RES / f'layout/{name}.xml').getroot()

        def node(root, id_):
            return next(e for e in root.iter() if e.get(ANDROID + 'id', '').endswith('/' + id_))

        credentials = layout('activity_teacher_credentials')
        cards = credentials.findall('.//com.google.android.material.card.MaterialCardView')
        self.assertEqual(sum(node(credentials, 'btnSaveCredentials') in list(card.iter()) for card in cards), 1)
        self.assertEqual(sum(node(credentials, 'btnResetPassword') in list(card.iter()) for card in cards), 1)
        self.assertFalse(any(node(credentials, 'btnSaveCredentials') in list(card.iter()) and
                             node(credentials, 'btnResetPassword') in list(card.iter()) for card in cards))
        password = node(credentials, 'tvCurrentPassword')
        self.assertEqual(password.get(ANDROID + 'visibility'), 'gone')
        self.assertEqual(password.get(ANDROID + 'saveEnabled'), 'false')

        queue = layout('activity_pending_teachers')
        self.assertEqual(node(queue, 'rvPendingTeachers').get(ANDROID + 'layout_weight'), '1')
        pending = layout('item_pending')
        self.assertNotEqual(node(pending, 'btnApprove').get('style'), node(pending, 'btnReject').get('style'))

        contacts = layout('activity_parent_contacts')
        swipe = node(contacts, 'swipeRefreshLayout')
        self.assertEqual(list(swipe), [node(contacts, 'rvContacts')])
        self.assertIsNone(node(contacts, 'rvContacts').get(ANDROID + 'layoutAnimation'))
        contact = layout('item_parent_contact')
        self.assertNotEqual(node(contact, 'btnCallParent').get(ANDROID + 'text'),
                            node(contact, 'btnSmsParent').get(ANDROID + 'text'))

        archive = layout('activity_people_archive')
        kind = node(archive, 'rgPeopleArchiveKind')
        self.assertTrue(kind.get(ANDROID + 'checkedButton').endswith('/rbPeopleArchiveStudents'))
        self.assertEqual([e.tag for e in kind], ['RadioButton', 'RadioButton'])
        self.assertEqual(node(archive, 'tvPeopleArchiveStatus').get(ANDROID + 'accessibilityLiveRegion'), 'polite')
        self.assertEqual(node(archive, 'btnPeopleArchiveMore').get(ANDROID + 'visibility'), 'gone')

    def test_access_rebuild_keeps_bound_controls_and_input_contracts(self):
        edit = 'com.google.android.material.textfield.TextInputEditText'
        button = 'com.google.android.material.button.MaterialButton'
        bound_controls = {
            'activity_login': {
                'etMobile': (edit, 'phone'), 'etPassword': (edit, 'textPassword'),
                'cbRememberMe': ('CheckBox', None), 'btnIpSettings': ('ImageView', None),
                'btnLogin': ('com.example.kharazmiadmin.GoldButton', None),
                'btnParentPortal': (button, None), 'btnStudentPortal': (button, None),
                'tvRegisterLink': ('TextView', None),
            },
            'activity_settings': {
                **{id_: (button, None) for id_ in (
                    'btnChangePass', 'btnChangeMobile', 'btnTeacherCredentials',
                    'btnSettingsInstitute', 'btnAbout', 'btnSettingsCatalog', 'btnLogout',
                )},
                'tvAppVersion': ('TextView', None),
            },
            'dialog_change_password': {
                'etMobile': (edit, 'phone'), 'etOldPass': (edit, 'textPassword'),
                'etNewPass': (edit, 'textPassword'),
            },
            'dialog_change_mobile': {
                'etMobile': (edit, 'phone'), 'etOldPass': (edit, 'textPassword'),
                'etNewMobile': (edit, 'phone'),
            },
            'dialog_ip_input': {'etIpInput': ('EditText', 'textUri')},
        }
        for layout, controls in bound_controls.items():
            with self.subTest(layout=layout):
                root = ET.parse(RES / 'layout' / f'{layout}.xml').getroot()
                self.assertEqual(root.tag, 'androidx.core.widget.NestedScrollView')
                self.assertEqual(root.get(ANDROID + 'layoutDirection'), 'rtl')
                self.assertEqual(len(root), 1, 'ScrollView requires one direct child')
                for id_, (tag, input_type) in controls.items():
                    matches = [element for element in root.iter() if element.get(ANDROID + 'id') == f'@+id/{id_}']
                    self.assertEqual(len(matches), 1, id_)
                    self.assertEqual(matches[0].tag, tag, id_)
                    self.assertEqual(matches[0].get(ANDROID + 'inputType'), input_type, id_)

    def test_dashboard_rebuild_keeps_role_and_refresh_controls(self):
        def layout(name):
            return ET.parse(RES / 'layout' / f'activity_{name}.xml').getroot()

        def view(root, id_):
            matches = [node for node in root.iter() if node.get(ANDROID + 'id') == f'@+id/{id_}']
            self.assertEqual(len(matches), 1, id_)
            return matches[0]

        home = layout('main')
        scroll = view(home, 'dsDashboardScroll')
        self.assertTrue(scroll.tag.endswith('NestedScrollView'))
        self.assertEqual(len(scroll), 1)
        self.assertEqual(view(scroll, 'cardTodaySummary').tag.split('.')[-1], 'MaterialCardView')
        grid = view(scroll, 'dashboardGrid')
        self.assertEqual(len(grid), 5)
        for group in grid:
            self.assertEqual(group[0][1].get('{http://schemas.android.com/apk/res-auto}columnCount'), '3')
        for id_ in ('menu_class_registration', 'menu_class_attendance', 'menu_people_archive', 'menu_today_attendance'):
            self.assertEqual(view(grid, id_).get(ANDROID + 'visibility'), 'gone')
        self.assertTrue(view(home, 'nav_view').tag.endswith('NavigationView'))

        teacher = layout('teacher_dashboard')
        for id_ in ('btnRefresh', 'btnLogout'):
            self.assertEqual(view(teacher, id_).get(ANDROID + 'layout_width'), '@dimen/min_touch_target')
        for id_ in ('cardTeacherTodayStatus', 'cardPendingApproval'):
            self.assertEqual(view(teacher, id_).get(ANDROID + 'visibility'), 'gone')
        for id_ in ('cardRegisterStudent', 'cardRegisterClass', 'cardAttendance', 'cardFastInvoice',
                    'cardTeacherRemittances', 'cardIncompleteClasses', 'cardReports'):
            self.assertEqual(view(teacher, id_).get(ANDROID + 'layout_height'), 'wrap_content')
        self.assertTrue(view(teacher, 'rvMyClasses').tag.endswith('RecyclerView'))

        admin = layout('admin_dashboard')
        refresh = view(admin, 'swipeDashboard')
        self.assertTrue(refresh.tag.endswith('SwipeRefreshLayout'))
        self.assertEqual(len(refresh), 1)
        self.assertEqual(view(refresh, 'tvDashboardEmpty').get(ANDROID + 'accessibilityLiveRegion'), 'polite')
        for id_ in ('cardKpiRevenue', 'cardKpiOverdue', 'cardKpiStudents', 'cardKpiAlerts'):
            self.assertEqual(view(refresh, id_).get(ANDROID + 'layout_width'), 'match_parent')
        self.assertTrue(view(refresh, 'rvDashboardCritical').tag.endswith('RecyclerView'))

    def test_admin_shortcut_cards_match_original_edition(self):
        original = ROOT.parent.parent / 'خوارزمی اصلی' / 'KharazmiAdmin/app/src/main'

        def signature(node):
            return node.tag, node.attrib, (node.text or '').strip(), tuple(signature(child) for child in node)

        def shortcuts(main):
            tree = ET.parse(main / 'res/layout/activity_main.xml')
            grid = next(view for view in tree.iter() if view.get(ANDROID + 'id') == '@+id/dashboardGrid')
            parent = next(view for view in tree.iter() if grid in view)
            horizontal_padding = tuple(parent.get(ANDROID + attr) for attr in (
                'padding', 'paddingHorizontal', 'paddingStart', 'paddingEnd', 'paddingLeft', 'paddingRight',
            ))
            return horizontal_padding, signature(grid)

        self.assertEqual(shortcuts(MAIN), shortcuts(original))
        style = 'res/values/dashboard_groups.xml'
        self.assertEqual(signature(ET.parse(MAIN / style).getroot()), signature(ET.parse(original / style).getroot()))

    def test_student_step_motion_is_optional_and_does_not_gate_registration(self):
        source = (MAIN / 'java/com/example/kharazmiadmin/StudentRegisterActivity.kt').read_text(encoding='utf-8')
        self.assertRegex(source, r'viewFlipper\.showNext\(\)\s+updateUiState\(1\)\s+viewFlipper\.animateVisibleRegistrationStep\(\)')
        self.assertRegex(source, r'viewFlipper\.showPrevious\(\)\s+updateUiState\(0\)\s+viewFlipper\.animateVisibleRegistrationStep\(\)')
        teacher = (MAIN / 'java/com/example/kharazmiadmin/TeacherRegisterActivity.kt').read_text(encoding='utf-8')
        self.assertEqual(teacher.count('viewFlipper.animateVisibleRegistrationStep()'), 3)
        self.assertEqual(len(re.findall(r'viewFlipper\.show(?:Next|Previous)\(\)\s+updateNavigationButtons\(\)\s+viewFlipper\.animateVisibleRegistrationStep\(\)', teacher)), 3)
        self.assertIn('if (validateJob()) {\n                        showConfirmationDialog()', teacher)
        motion = (MAIN / 'java/com/example/kharazmiadmin/RegistrationStepMotion.kt').read_text(encoding='utf-8')
        self.assertIn('step.animate().cancel()', motion)
        self.assertIn('step.alpha = 1f', motion)
        self.assertLess(motion.index('!ValueAnimator.areAnimatorsEnabled()'), motion.index('step.alpha = 0.75f'))
        self.assertNotIn('registerStudentAndEnrollDirectly', motion)
        self.assertNotIn('withEndAction', motion)

    def test_people_rebuild_keeps_refresh_and_profile_tab_order(self):
        people = ET.parse(RES / 'layout/activity_person_list.xml').getroot()
        refresh = next(v for v in people.iter() if v.get(ANDROID + 'id') == '@+id/swipeRefreshLayout')
        self.assertEqual(len(refresh), 1)
        self.assertEqual(refresh[0].get(ANDROID + 'id'), '@+id/rvList')
        export = next(v for v in people.iter() if v.get(ANDROID + 'id') == '@+id/llPersonExportContainer')
        self.assertEqual(export.get(ANDROID + 'visibility'), 'gone')
        profile = ET.parse(RES / 'layout/activity_student_profile.xml').getroot()
        tabs = next(v for v in profile.iter() if v.get(ANDROID + 'id') == '@+id/tabLayoutProfile')
        self.assertEqual([v.get(ANDROID + 'text') for v in tabs], [
            '@string/ds_profile_tab_info', '@string/ds_profile_tab_finance', '@string/ds_profile_tab_grades',
            '@string/ds_profile_tab_installments', '@string/ds_profile_tab_comm', '@string/ds_profile_tab_timeline',
        ])

    def test_edit_rebuild_keeps_loaded_form_gates_and_controls(self):
        for name in ('edit_student', 'edit_teacher'):
            with self.subTest(layout=name):
                root = ET.parse(RES / 'layout' / f'activity_{name}.xml').getroot()
                views = {v.get(ANDROID + 'id'): v for v in root.iter() if v.get(ANDROID + 'id')}
                form = views['@+id/personEditFields']
                self.assertEqual(form.tag, 'ScrollView')
                self.assertEqual(form.get(ANDROID + 'visibility'), 'invisible')
                self.assertEqual(len(form), 1)
                self.assertTrue(views['@+id/btnSaveParams'].tag.endswith('MaterialButton'))
                if name == 'edit_student':
                    self.assertTrue(views['@+id/btnCancelEdit'].tag.endswith('MaterialButton'))
                    self.assertEqual(views['@+id/llTeachersFinancialContainer'].tag, 'LinearLayout')
                    self.assertEqual(views['@+id/tvOverallDebtInstitute'].tag, 'TextView')

    def test_teacher_profile_rebuild_preserves_settlement_and_tab_views(self):
        root = ET.parse(RES / 'layout/activity_teacher_profile.xml').getroot()
        views = {v.get(ANDROID + 'id'): v for v in root.iter() if v.get(ANDROID + 'id')}
        self.assertEqual(len(views['@+id/tabLayoutTeacher']), 3)
        self.assertEqual(views['@+id/tabLayoutTeacher'][1].get(ANDROID + 'id'), '@+id/tabSettlement')
        for id_ in ('rvClassList', 'rvPendingSettlementSessions', 'rvSettlementHistory', 'rvTeacherCommunicationHistory'):
            self.assertTrue(views[f'@+id/{id_}'].tag.endswith('RecyclerView'))
        scroll = next(v for v in root if v.tag.endswith('NestedScrollView'))
        self.assertEqual(len(scroll), 1)
        self.assertEqual(views['@+id/llSettlementContainer'].get(ANDROID + 'visibility'), 'gone')
        self.assertTrue(views['@+id/btnSubmitSettlement'].tag.endswith('MaterialButton'))
