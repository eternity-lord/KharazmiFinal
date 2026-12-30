package com.example.kharazmiadmin

import android.view.View
import androidx.core.view.ViewCompat
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class TodaySummaryDisclosureDeviceTest {
    @Test fun summaryStartsCollapsedTogglesAndRestoresWithoutHidingAlerts() {
        ActivityScenario.launch(MainActivity::class.java).use { scenario ->
            fun verify(expanded: Boolean, toggleAfter: Boolean = false) = scenario.onActivity { activity ->
                val toggle = activity.findViewById<View>(R.id.btnTodaySummaryToggle)
                val details = activity.findViewById<View>(R.id.todaySummaryDetails)
                val refresh = activity.findViewById<View>(R.id.btnTodaySummaryRefresh)
                val alerts = activity.findViewById<View>(R.id.layoutLateClassAlert)
                assertEquals(if (expanded) View.VISIBLE else View.GONE, details.visibility)
                assertEquals(expanded, refresh.isShown)
                assertTrue(toggle.isShown)
                assertEquals(activity.getString(if (expanded) R.string.ds_main_today_hide else R.string.ds_main_today_show),
                    ViewCompat.getStateDescription(toggle)?.toString())
                // Model an active alert independently of the dashboard request.
                alerts.visibility = View.VISIBLE
                assertTrue(alerts.isShown)
                if (toggleAfter) {
                    assertTrue(toggle.performClick())
                    assertEquals(!expanded, refresh.isShown)
                    assertTrue(alerts.isShown)
                    if (expanded) assertFalse(details.isShown)
                }
                alerts.visibility = View.GONE
            }
            verify(expanded = false, toggleAfter = true)
            scenario.recreate()
            verify(expanded = true, toggleAfter = true)
            verify(expanded = false)
        }
    }
}
