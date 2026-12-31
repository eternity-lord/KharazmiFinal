package com.example.kharazmiadmin

import android.view.Gravity
import android.view.View
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.google.android.material.card.MaterialCardView
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class TeacherClassesScreenDeviceTest {
    @Test fun dashboardOpensASeparateActivityInsteadOfShowingAListDialog() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val monitor = instrumentation.addMonitor(TeacherClassesActivity::class.java.name, null, true)
        try {
            ActivityScenario.launch(TeacherDashboardActivity::class.java).use { scenario ->
                scenario.onActivity { assertTrue(it.findViewById<View>(R.id.cardTeacherClasses).performClick()) }
                assertEquals(1, monitor.hits)
            }
        } finally {
            instrumentation.removeMonitor(monitor)
        }
    }

    @Test fun cardCentersClassIdentityAndShowsARealCountAndGenderInAGoldFrame() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        ActivityScenario.launch<TeacherClassesActivity>(TeacherClassesActivity.open(context, -1)).use { scenario ->
            scenario.onActivity { activity ->
                val owner = activity.findViewById<androidx.recyclerview.widget.RecyclerView>(R.id.teacherClassesList)
                val item = TeacherClassItem(id = 51, title = "ریاضی یازدهم", code = "000051", is_admin_approved = true,
                    gender_type = "دخترانه", student_count = 12)
                var selected: Int? = null
                val adapter = TeacherClassSummaryAdapter { selected = it.id }
                adapter.submitList(listOf(item))
                val row = adapter.onCreateViewHolder(owner, 0)
                adapter.onBindViewHolder(row, 0)
                val card = row.itemView as MaterialCardView
                assertEquals("ریاضی یازدهم", row.title.text.toString())
                assertTrue(row.code.text.contains("000051"))
                assertTrue(row.roster.text.contains("۱۲") && row.roster.text.contains("دخترانه"))
                for (label in listOf(row.title, row.code, row.roster)) assertEquals(Gravity.CENTER, label.gravity)
                assertEquals(UiColors.resolve(activity, R.color.ds_accent), card.strokeColorStateList?.defaultColor)
                assertTrue(card.strokeWidth > 0)
                assertTrue(card.performClick())
                assertEquals(51, selected)
            }
        }
    }
}
