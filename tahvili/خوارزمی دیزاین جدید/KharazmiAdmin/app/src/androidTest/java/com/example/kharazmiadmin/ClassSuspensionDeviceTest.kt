package com.example.kharazmiadmin

import android.content.Context
import androidx.recyclerview.widget.RecyclerView
import androidx.test.core.app.ActivityScenario
import androidx.test.espresso.Espresso.onView
import androidx.test.espresso.action.ViewActions.click
import androidx.test.espresso.assertion.ViewAssertions.matches
import androidx.test.espresso.matcher.RootMatchers.isDialog
import androidx.test.espresso.matcher.ViewMatchers.isDisplayed
import androidx.test.espresso.matcher.ViewMatchers.withId
import androidx.test.espresso.matcher.ViewMatchers.withText
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.CompletableDeferred
import org.hamcrest.Matchers.allOf
import org.hamcrest.Matchers.containsString
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class ClassSuspensionDeviceTest {
    @Test fun suspendConfirmationShowsClassAndWaitsForSuccessBeforeTurningRed() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val prefs = instrumentation.targetContext.getSharedPreferences("UserCreds", Context.MODE_PRIVATE)
        val oldRole = prefs.getString("USER_ROLE", null)
        val oldSubRole = prefs.getString("USER_SUB_ROLE", null)
        prefs.edit().putString("USER_ROLE", "admin").putString("USER_SUB_ROLE", "admin").commit()
        try {
            var response = CompletableDeferred<SuspendResponse>()
            val classroom = ClassListItem(50, "ریاضی ششم", "100013", "ششم", "", 2, 7,
                "معلم نمونه", listOf("دانش‌آموز نمونه"), 0, 0, 0, student_count = 3)
            var calls = 0
            lateinit var adapter: ClassManagementActivity.ClassAdapter
            lateinit var row: ClassManagementActivity.ClassAdapter.ClassViewHolder
            ActivityScenario.launch(ClassManagementActivity::class.java).use { scenario ->
                scenario.onActivity { activity ->
                    adapter = activity.ClassAdapter(listOf(classroom, classroom.copy(id = 51))) { id ->
                        assertEquals(50, id)
                        calls++
                        response.await()
                    }
                    row = adapter.onCreateViewHolder(activity.findViewById<RecyclerView>(R.id.rvClasses), 0)
                    adapter.onBindViewHolder(row, 0)
                    assertTrue(row.btnSuspend.performClick())
                    assertEquals(0, calls)
                }
                onView(withText(R.string.cmgmt_confirm_suspend)).inRoot(isDialog()).check(matches(isDisplayed()))
                onView(allOf(withId(android.R.id.message), withText(containsString("100013")),
                    withText(containsString("معلم نمونه")), withText(containsString("تعداد دانش‌آموزان: ۳"))))
                    .inRoot(isDialog()).check(matches(isDisplayed()))
                onView(withId(android.R.id.button2)).inRoot(isDialog()).perform(click())
                scenario.onActivity { activity ->
                    assertEquals(0, calls)
                    assertEquals(activity.getString(R.string.cmgmt_suspend), row.btnSuspend.text.toString())
                    row.btnSuspend.performClick()
                }
                onView(withId(android.R.id.button1)).inRoot(isDialog()).perform(click())
                scenario.onActivity { activity ->
                    assertEquals(1, calls)
                    adapter.onBindViewHolder(row, 0)
                    assertFalse(row.btnSuspend.isEnabled)
                    assertEquals(activity.getString(R.string.cmgmt_suspend), row.btnSuspend.text.toString())
                }
                response.complete(SuspendResponse("ثبت شد", true))
                instrumentation.waitForIdleSync()
                scenario.onActivity { activity ->
                    adapter.onBindViewHolder(row, 0)
                    assertEquals(activity.getString(R.string.cmgmt_suspended), row.btnSuspend.text.toString())
                    assertEquals(UiColors.resolve(activity, R.color.ds_danger_deep), row.btnSuspend.backgroundTintList?.defaultColor)
                    assertTrue(row.btnSuspend.isEnabled)
                    adapter.onBindViewHolder(row, 1)
                    assertEquals(activity.getString(R.string.cmgmt_suspend), row.btnSuspend.text.toString())
                    assertEquals(UiColors.resolve(activity, R.color.status_warning), row.btnSuspend.backgroundTintList?.defaultColor)
                    adapter.onBindViewHolder(row, 0)
                    response = CompletableDeferred()
                    row.btnSuspend.performClick()
                }
                onView(withText(R.string.cmgmt_confirm_activate)).inRoot(isDialog()).check(matches(isDisplayed()))
                onView(withId(android.R.id.button1)).inRoot(isDialog()).perform(click())
                response.completeExceptionally(IllegalStateException("request failed"))
                instrumentation.waitForIdleSync()
                scenario.onActivity { activity ->
                    assertEquals(2, calls)
                    adapter.onBindViewHolder(row, 0)
                    assertTrue(row.btnSuspend.isEnabled)
                    assertEquals(activity.getString(R.string.cmgmt_suspended), row.btnSuspend.text.toString())
                }
            }
        } finally {
            prefs.edit().putString("USER_ROLE", oldRole).putString("USER_SUB_ROLE", oldSubRole).commit()
        }
    }
}
