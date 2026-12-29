package com.example.kharazmiadmin

import android.view.View
import android.widget.TextView
import androidx.core.view.ViewCompat
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.google.android.material.navigation.NavigationView
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class UnreadBadgeDeviceTest {
    @Test fun allBadgeLayoutsHideAtZeroAndShowExactCountsWithoutTakingFocus() {
        ActivityScenario.launch(LoginActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                val dashboard = activity.layoutInflater.inflate(R.layout.activity_main, null)
                val menu = dashboard.findViewById<NavigationView>(R.id.nav_view).menu
                for (id in listOf(R.id.nav_notifications, R.id.nav_gap)) {
                    val badge = menu.findItem(id).actionView as TextView
                    assertEquals(View.GONE, badge.visibility)
                    badge.showUnreadBadge(12L)
                    assertEquals(View.VISIBLE, badge.visibility)
                    assertEquals("۱۲", badge.text.toString())
                    assertFalse(badge.isClickable)
                    badge.showUnreadBadge(null)
                    assertEquals(View.GONE, badge.visibility)
                }
                val entries = listOf(
                    R.layout.activity_teacher_dashboard to R.id.btnTeacherGap,
                    R.layout.activity_teacher_dashboard to R.id.btnTeacherNotifications,
                    R.layout.activity_message_list to R.id.btnGapNotifications,
                    R.layout.activity_parent_portal to R.id.btnViewNotifications,
                    R.layout.activity_student_portal to R.id.btnViewNotifications,
                    R.layout.activity_notification_list to R.id.btnMarkAllRead,
                )
                for ((layout, button) in entries) {
                    val root = activity.layoutInflater.inflate(layout, null)
                    val anchor = root.findViewById<View>(button)
                    val badgeId = when (button) {
                        R.id.btnMarkAllRead -> R.id.notificationCountBadge
                        R.id.btnTeacherNotifications -> R.id.teacherNotificationBadge
                        else -> R.id.unreadEntryBadge
                    }
                    val badge = root.findViewById<TextView>(badgeId)
                    assertEquals(anchor.parent, badge.parent)
                    assertEquals(View.GONE, badge.visibility)
                    badge.showUnreadBadge(7L, anchor)
                    assertEquals(View.VISIBLE, badge.visibility)
                    assertEquals("۷", badge.text.toString())
                    assertTrue(ViewCompat.getStateDescription(anchor).toString().contains("۷"))
                    badge.showUnreadBadge(0L, anchor)
                    assertEquals(View.GONE, badge.visibility)
                    assertNull(ViewCompat.getStateDescription(anchor))
                }
            }
        }
    }

    @Test fun dashboardAlertsUseSeparateActiveAlertLabels() {
        ActivityScenario.launch(LoginActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                val home = activity.layoutInflater.inflate(R.layout.activity_main, null)
                val finance = activity.layoutInflater.inflate(R.layout.activity_admin_dashboard, null)
                val teacher = activity.layoutInflater.inflate(R.layout.activity_teacher_dashboard, null)
                val badges = listOf(
                    Triple(home, R.id.lateClassAlertBadge, R.id.layoutLateClassAlert),
                    Triple(home, R.id.installmentAlertBadge, R.id.btnInstallmentAlerts),
                    Triple(home, R.id.teacherSettlementAlertBadge, R.id.btnTeacherSettlementAlerts),
                    Triple(finance, R.id.tvKpiAlertsValue, R.id.cardKpiAlerts),
                    Triple(teacher, R.id.pendingApprovalBadge, R.id.cardPendingApproval),
                )
                for ((root, badgeId, actionId) in badges) {
                    val badge = root.findViewById<TextView>(badgeId)
                    val action = root.findViewById<View>(actionId)
                    assertEquals(View.GONE, badge.visibility)
                    val label = if (badgeId == R.id.pendingApprovalBadge) R.string.approval_badge_description
                        else R.string.active_alert_badge_description
                    badge.showCountBadge(3L, action, label)
                    assertEquals(View.VISIBLE, badge.visibility)
                    assertEquals("۳", badge.text.toString())
                    assertEquals(activity.getString(label, "۳"), ViewCompat.getStateDescription(action))
                    badge.showCountBadge(0L, action, label)
                    assertEquals(View.GONE, badge.visibility)
                }
            }
        }
    }

}
