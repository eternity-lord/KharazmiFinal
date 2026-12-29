package com.example.kharazmiadmin

import android.view.View
import androidx.recyclerview.widget.RecyclerView
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.google.android.material.card.MaterialCardView
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class GoldOutlineDeviceTest {
    @Test fun classManagementAdapterRestoresGoldOnItsOwnRows() {
        ActivityScenario.launch(ClassManagementActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                val list = activity.findViewById<RecyclerView>(R.id.rvClasses)
                val holder = activity.ClassAdapter(emptyList()).onCreateViewHolder(list, 0)
                assertGold(holder.itemView as MaterialCardView)
            }
        }
    }

    @Test fun attendanceCardsHaveGoldStrokesWithoutChangingWarningStyle() {
        ActivityScenario.launch(LoginActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                for (layout in listOf(R.layout.item_attendance_picker_class, R.layout.item_attendance, R.layout.item_today_attendance_class)) {
                    assertGold(activity.layoutInflater.inflate(layout, null) as MaterialCardView)
                }
                val root = activity.layoutInflater.inflate(R.layout.activity_attendance, null)
                val dateRow = root.findViewById<View>(R.id.sessionDateContainer)
                assertGold((dateRow.parent as View).parent as MaterialCardView)
                val warning = root.findViewById<MaterialCardView>(R.id.cardQueueStatus)
                assertEquals(UiColors.resolve(warning.context, R.color.ds_card_stroke_warning), warning.strokeColorStateList?.defaultColor)
            }
        }
    }

    private fun assertGold(card: MaterialCardView) {
        assertEquals(UiColors.resolve(card.context, R.color.ds_accent), card.strokeColorStateList?.defaultColor)
        assertEquals(card.resources.getDimensionPixelSize(R.dimen.stroke_emphasis), card.strokeWidth)
        assertTrue(card.strokeWidth > 0)
    }
}
