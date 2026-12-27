package com.example.kharazmiadmin

import android.content.Context
import androidx.annotation.ColorRes
import androidx.core.content.ContextCompat
import com.google.android.material.color.MaterialColors

/**
 * Single entry point for runtime UI colors.
 *
 * Resolving semantic colors through resources keeps adapters, dialogs and charts in
 * sync with the active day/night palette instead of baking a light-only hex value
 * into a view at runtime.
 */
object UiColors {
    fun resolve(context: Context, @ColorRes resource: Int): Int {
        val appearance = when (resource) {
            R.color.ds_text_primary, R.color.text_primary -> R.attr.appearanceBodyColor
            R.color.ds_text_secondary, R.color.text_secondary -> R.attr.appearanceSecondaryColor
            R.color.gaj_text_primary -> R.attr.appearanceLegacyColor
            R.color.gaj_text_secondary -> R.attr.appearanceLegacySecondary
            else -> 0
        }
        val fallback = ContextCompat.getColor(context, resource)
        return if (appearance == 0) fallback else MaterialColors.getColor(context, appearance, fallback)
    }
}
