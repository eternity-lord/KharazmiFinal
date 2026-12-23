package com.example.kharazmiadmin

import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.RadioGroup

/** Keep the compact row unless Android's available width or text scale needs more room. */
internal fun arrangeAttendanceChoices(vararg groups: RadioGroup) {
    for (group in groups) {
        val configuration = group.resources.configuration
        if (configuration.screenWidthDp >= 360 && configuration.fontScale < 1.3f) continue
        group.orientation = LinearLayout.VERTICAL
        for (index in 0 until group.childCount) {
            val button = group.getChildAt(index)
            val params = button.layoutParams as RadioGroup.LayoutParams
            params.width = ViewGroup.LayoutParams.MATCH_PARENT
            params.weight = 0f
            button.layoutParams = params
        }
    }
}
