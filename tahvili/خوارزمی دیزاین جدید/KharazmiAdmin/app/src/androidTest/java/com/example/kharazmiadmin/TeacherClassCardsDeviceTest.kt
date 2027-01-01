package com.example.kharazmiadmin

import android.content.res.Configuration
import android.graphics.Color
import android.widget.FrameLayout
import androidx.appcompat.view.ContextThemeWrapper
import androidx.core.graphics.ColorUtils
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.google.android.material.card.MaterialCardView
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class TeacherClassCardsDeviceTest {
    @Test fun cardKeepsAdminOutlineAndReadableSurfaceAfterRebinding() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        instrumentation.runOnMainSync {
            for (mode in listOf(Configuration.UI_MODE_NIGHT_NO, Configuration.UI_MODE_NIGHT_YES)) {
                val base = instrumentation.targetContext
                val configuration = Configuration(base.resources.configuration).apply { uiMode = mode }
                val context = ContextThemeWrapper(base.createConfigurationContext(configuration), R.style.Theme_GajAdmin)
                val adapter = TeacherClassAdapter(listOf(
                    TeacherClassItem(id = 1, bg_color = "#E8F5E9", teacher_name = "نام مدرس نمونه",
                        student_count = 12, gender_type = "دخترانه"),
                    TeacherClassItem(id = 2, bg_color = "#FFFFFF", student_count = 0),
                    TeacherClassItem(id = 3, bg_color = "invalid"),
                )) { }
                val holder = adapter.onCreateViewHolder(FrameLayout(context), 0)
                val card = holder.itemView as MaterialCardView
                val surface = UiColors.resolve(context, R.color.ds_bg_surface)
                assertEquals(UiColors.resolve(context, R.color.ds_accent), card.strokeColorStateList?.defaultColor)
                assertEquals(context.resources.getDimensionPixelSize(R.dimen.stroke_emphasis), card.strokeWidth)
                adapter.onBindViewHolder(holder, 0)
                assertEquals(context.getString(R.string.teacher_classes_roster,
                    context.getString(R.string.teacher_classes_count, "۱۲"),
                    context.getString(R.string.teacher_classes_gender_female)), holder.roster.text.toString())
                val selected = card.cardBackgroundColor.defaultColor
                assertNotEquals(surface, selected)
                assertTrue(ColorUtils.calculateContrast(holder.title.currentTextColor, selected) >= 4.5)
                for (position in 1..2) {
                    adapter.onBindViewHolder(holder, position)
                    assertEquals(surface, card.cardBackgroundColor.defaultColor)
                    val expectedCount = if (position == 1) context.getString(R.string.teacher_classes_count, "۰")
                        else context.getString(R.string.teacher_classes_count_unknown)
                    assertEquals(context.getString(R.string.teacher_classes_roster,
                        expectedCount, context.getString(R.string.teacher_classes_gender_unknown)), holder.roster.text.toString())
                    if (mode == Configuration.UI_MODE_NIGHT_YES) assertNotEquals(Color.WHITE, surface)
                    assertTrue(ColorUtils.calculateContrast(holder.code.currentTextColor, surface) >= 4.5)
                }
            }
        }
    }
}
