package com.example.kharazmiadmin

import android.content.res.Configuration
import android.graphics.drawable.ColorDrawable
import android.widget.EditText
import android.widget.NumberPicker
import android.widget.TextView
import androidx.appcompat.app.AppCompatDelegate
import androidx.core.graphics.ColorUtils
import androidx.test.core.app.ActivityScenario
import androidx.test.espresso.Espresso.onView
import androidx.test.espresso.action.ViewActions.click
import androidx.test.espresso.assertion.ViewAssertions.matches
import androidx.test.espresso.matcher.ViewMatchers.isDisplayed
import androidx.test.espresso.matcher.ViewMatchers.withId
import androidx.test.espresso.matcher.ViewMatchers.withResourceName
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class PastSessionsDeviceTest {
    @Test fun workspaceHasOneSearchFieldAndSeparateMissedSessionEntry() {
        ActivityScenario.launch(PastSessionsActivity::class.java).use {
            onView(withId(R.id.psQuery)).check(matches(isDisplayed()))
            onView(withId(R.id.psSearch)).check(matches(isDisplayed()))
            onView(withId(R.id.psMissed)).check(matches(isDisplayed()))
            onView(withId(R.id.psSearch)).perform(click())
            onView(withId(R.id.psSearchBox)).check { view, error ->
                if (error != null) throw error
                assertTrue((view as com.google.android.material.textfield.TextInputLayout).error?.isNotEmpty() == true)
            }
        }
    }

    @Test fun datePickerHasReadableControlsInBothThemesAndReturnsJalaliDate() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val previous = AppCompatDelegate.getDefaultNightMode()
        try {
            for ((mode, mask) in listOf(
                AppCompatDelegate.MODE_NIGHT_NO to Configuration.UI_MODE_NIGHT_NO,
                AppCompatDelegate.MODE_NIGHT_YES to Configuration.UI_MODE_NIGHT_YES,
            )) {
                instrumentation.runOnMainSync { AppCompatDelegate.setDefaultNightMode(mode) }
                var selected: String? = null
                ActivityScenario.launch(PastSessionsActivity::class.java).use { scenario ->
                    var surface = 0
                    var wheelSurface = 0
                    scenario.onActivity { screen ->
                        assertEquals(mask, screen.resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK)
                        surface = UiColors.resolve(screen, R.color.ds_bg_surface)
                        wheelSurface = UiColors.resolve(screen, R.color.ds_bg_surface_2)
                        showSessionDayPicker(screen, "1400/06/12") { selected = it }
                    }
                    onView(withResourceName("dateText")).check { view, error ->
                        if (error != null) throw error
                        assertTrue(ColorUtils.calculateContrast((view as TextView).currentTextColor, surface) >= 4.5)
                    }
                    onView(withResourceName("positive_button")).check { view, error ->
                        if (error != null) throw error
                        assertTrue(ColorUtils.calculateContrast((view as TextView).currentTextColor, surface) >= 4.5)
                    }
                    onView(withResourceName("dayNumberPicker")).check { view, error ->
                        if (error != null) throw error
                        val wheel = view as NumberPicker
                        val input = (0 until wheel.childCount).map { wheel.getChildAt(it) }.filterIsInstance<EditText>().single()
                        assertEquals(wheelSurface, (wheel.background as ColorDrawable).color)
                        assertTrue(ColorUtils.calculateContrast(input.currentTextColor, wheelSurface) >= 4.5)
                    }
                    onView(withResourceName("positive_button")).perform(click())
                    instrumentation.waitForIdleSync()
                    assertEquals("1400/06/12", selected)
                }
            }
        } finally {
            instrumentation.runOnMainSync { AppCompatDelegate.setDefaultNightMode(previous) }
        }
    }
}
