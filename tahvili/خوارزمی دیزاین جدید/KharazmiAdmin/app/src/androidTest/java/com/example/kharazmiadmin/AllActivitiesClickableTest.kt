package com.example.kharazmiadmin

import android.content.ComponentName
import android.content.Intent
import android.view.View
import android.widget.LinearLayout
import android.widget.RadioButton
import androidx.gridlayout.widget.GridLayout
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

/** Device checks independent of a production login, server response or emulator viewport. */
@RunWith(AndroidJUnit4::class)
class AllActivitiesClickableTest {
    private val context get() = InstrumentationRegistry.getInstrumentation().targetContext

    @Test
    @Suppress("DEPRECATION") // PackageManager's int overload also supports API 24–32.
    fun testActivityTargetsAreDeclaredInTheInstalledApp() {
        val activities = listOf(
            MainActivity::class.java,
            LoginActivity::class.java,
            ReportActivity::class.java,
            InvoiceActivity::class.java,
            PersonListActivity::class.java,
            ClassManagementActivity::class.java,
            StudentProfileActivity::class.java,
            TeacherProfileActivity::class.java,
            AttendanceActivity::class.java,
            AttendanceClassPickerActivity::class.java,
            TransactionManageActivity::class.java,
            AddClassActivity::class.java,
            StudentRegisterActivity::class.java,
            TeacherRegisterActivity::class.java,
            SettingsActivity::class.java,
            InstituteSettingsActivity::class.java,
            SmsActivity::class.java,
            ChartActivity::class.java,
            CalendarActivity::class.java,
            CrmLeadsActivity::class.java,
            MessageActivity::class.java,
            ExamActivity::class.java,
            HomeworkActivity::class.java,
            ClassDetailActivity::class.java,
            ClassDashboardActivity::class.java,
            ClassSetupActivity::class.java,
            SessionHistoryActivity::class.java,
            SubmitGradeActivity::class.java,
            EditStudentActivity::class.java,
            EditTeacherActivity::class.java,
            PendingTeachersActivity::class.java,
            PendingClassesActivity::class.java,
            PendingClassDetailActivity::class.java,
            ParentContactsActivity::class.java,
            ParentPortalActivity::class.java,
            StudentPortalActivity::class.java,
            TeacherDashboardActivity::class.java,
            TeacherCredentialsActivity::class.java,
            ShareConfigActivity::class.java,
            NotificationCenterActivity::class.java,
            DesignSystemActivity::class.java,
            LiveClassActivity::class.java,
            LiveClassesActivity::class.java,
            LiveRosterActivity::class.java
        )
        activities.forEach { activity ->
            val component = ComponentName(context, activity)
            assertEquals(activity.name, context.packageManager.getActivityInfo(component, 0).name)
        }
    }

    @Test
    @Suppress("DEPRECATION")
    fun testAttendancePickerIsInternalAndHasSeparateInputAndSelectionControls() {
        val component = ComponentName(context, AttendanceClassPickerActivity::class.java)
        assertFalse(context.packageManager.getActivityInfo(component, 0).exported)
        ActivityScenario.launch(LoginActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                val picker = activity.layoutInflater.inflate(R.layout.activity_attendance_class_picker, null)
                val card = activity.layoutInflater.inflate(R.layout.item_attendance_picker_class, null)
                assertEquals(View.GONE, picker.findViewById<View>(R.id.pickerTeacherField).visibility)
                assertTrue(picker.findViewById<View>(R.id.pickerStudent) is android.widget.EditText)
                assertTrue(picker.findViewById<View>(R.id.pickerGrade) is android.widget.Button)
                assertFalse(card.isClickable)
                assertTrue(card.findViewById<View>(R.id.pickerRowOpen) is android.widget.Button)
            }
        }
    }

    @Test
    fun testLoginAndReportCardsDelegateActionsToButtons() {
        ActivityScenario.launch(LoginActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                assertFalse(activity.findViewById<View>(R.id.loginFormCard).isClickable)
                assertTrue(activity.findViewById<View>(R.id.btnLogin).isClickable)
                val dashboard = activity.layoutInflater.inflate(R.layout.activity_main, null)
                assertFalse(dashboard.findViewById<View>(R.id.cardTodaySummary).isClickable)
            }
        }
        ActivityScenario.launch(ReportActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                // Monthly and statement cards are intentionally hidden on the default tab.
                listOf(R.id.cardFilters, R.id.cardMonthlySummary, R.id.cardStudentStatement).forEach { id ->
                    assertFalse(activity.findViewById<View>(id).isClickable)
                }
                assertTrue(activity.findViewById<View>(R.id.btnFetchFinancialSummary).isClickable)
                assertTrue(activity.findViewById<View>(R.id.btnSearchStudentStatement).isClickable)
            }
        }
    }

    @Test
    fun testHomeShortcutsUseThreeEqualColumnsAcrossFiveGroups() {
        ActivityScenario.launch(LoginActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                val dashboard = activity.layoutInflater.inflate(R.layout.activity_main, null)
                val sections = dashboard.findViewById<LinearLayout>(R.id.dashboardGrid)
                val expectedCounts = listOf(6, 6, 3, 3, 6)
                assertEquals(expectedCounts.size, sections.childCount)
                expectedCounts.forEachIndexed { position, count ->
                    val frame = sections.getChildAt(position) as com.google.android.material.card.MaterialCardView
                    val content = frame.getChildAt(0) as LinearLayout
                    val cards = content.getChildAt(1) as GridLayout
                    assertEquals(3, cards.columnCount)
                    assertEquals(count, cards.childCount)
                    repeat(count) { index ->
                        val card = cards.getChildAt(index)
                        assertEquals(0, card.layoutParams.width)
                        assertTrue(card.isClickable)
                    }
                }
            }
        }
    }

    @Test
    fun testRemovedEmptyActionIsNotPackaged() {
        @Suppress("DiscouragedApi") // The removed ID is intentionally unavailable at compile time.
        val removedId = context.resources.getIdentifier("btnEmptyAction", "id", context.packageName)
        assertEquals(0, removedId)
    }

    @Test
    fun testInvoiceSplitPaymentTogglesInTheAdminFormOnly() {
        val invoice = Intent(context, InvoiceActivity::class.java)
            .putExtra(InvoiceActivity.EXTRA_IS_ADMIN, true)
            .putExtra(InvoiceActivity.EXTRA_PREFILL_STUDENT_ID, 991)
            .putExtra(InvoiceActivity.EXTRA_PREFILL_STUDENT_NAME, "Synthetic Student")
        ActivityScenario.launch<InvoiceActivity>(invoice).use { scenario ->
            scenario.onActivity { activity ->
                assertEquals(View.VISIBLE, activity.findViewById<View>(R.id.cardPaymentForm).visibility)
                assertEquals(View.VISIBLE, activity.findViewById<View>(R.id.layoutWalletSelector).visibility)
                assertEquals(View.GONE, activity.findViewById<View>(R.id.tilAmount2).visibility)
                activity.findViewById<RadioButton>(R.id.rbWalletBoth).performClick()
                assertEquals(View.VISIBLE, activity.findViewById<View>(R.id.tilAmount2).visibility)
                activity.findViewById<RadioButton>(R.id.rbWalletInstitute).performClick()
                assertEquals(View.GONE, activity.findViewById<View>(R.id.tilAmount2).visibility)
                assertTrue(activity.findViewById<RadioButton>(R.id.rbCheque).isEnabled)
            }
        }
        ActivityScenario.launch(InvoiceActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                assertEquals(View.GONE, activity.findViewById<View>(R.id.layoutWalletSelector).visibility)
            }
        }
    }
}
