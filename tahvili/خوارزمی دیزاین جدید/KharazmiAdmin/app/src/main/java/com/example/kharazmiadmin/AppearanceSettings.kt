package com.example.kharazmiadmin

import android.content.Context
import android.content.res.Configuration
import android.content.res.Resources
import android.os.Bundle
import androidx.annotation.StringRes
import androidx.annotation.StyleRes
import androidx.appcompat.app.AppCompatActivity

internal enum class AppearancePalette(
    @StringRes val label: Int,
    @StyleRes val title: Int,
    @StyleRes val body: Int,
    @StyleRes val border: Int,
) {
    DEFAULT(R.string.appearance_default, 0, 0, 0),
    AMBER(R.string.appearance_amber, R.style.Appearance_TitleAmber, R.style.Appearance_BodyAmber, R.style.Appearance_BorderAmber),
    TEAL(R.string.appearance_teal, R.style.Appearance_TitleTeal, R.style.Appearance_BodyTeal, R.style.Appearance_BorderTeal),
    INDIGO(R.string.appearance_indigo, R.style.Appearance_TitleIndigo, R.style.Appearance_BodyIndigo, R.style.Appearance_BorderIndigo);

    companion object {
        fun from(value: String?) = entries.firstOrNull { it.name == value } ?: DEFAULT
    }
}

internal data class AppearanceSettings(
    val fontPercent: Int = 100,
    val titlePercent: Int = 100,
    val titleColor: AppearancePalette = AppearancePalette.DEFAULT,
    val bodyColor: AppearancePalette = AppearancePalette.DEFAULT,
    val border: AppearancePalette = AppearancePalette.DEFAULT,
) {
    fun applyPalette(theme: Resources.Theme) {
        val titleSize = when (titlePercent) {
            90 -> R.style.Appearance_TitleSize90
            110 -> R.style.Appearance_TitleSize110
            120 -> R.style.Appearance_TitleSize120
            130 -> R.style.Appearance_TitleSize130
            else -> 0
        }
        for (overlay in intArrayOf(titleSize, titleColor.title, bodyColor.body, border.border)) {
            if (overlay != 0) theme.applyStyle(overlay, true)
        }
    }

    fun withFont(context: Context, systemFontScale: Float): Context {
        val targetScale = systemFontScale * (fontPercent / 100f)
        val current = context.resources.configuration
        if (current.fontScale == targetScale) return context
        // Preserve this window's display density and bounds. A blank override can
        // resolve against the base display on a window with overridden density.
        return context.createConfigurationContext(Configuration(current).apply { fontScale = targetScale })
    }

    fun writeTo(bundle: Bundle) = with(bundle) {
        putInt(FONT, fontPercent)
        putInt(TITLE, titlePercent)
        putString(TITLE_COLOR, titleColor.name)
        putString(BODY_COLOR, bodyColor.name)
        putString(BORDER, border.name)
    }

    fun save(context: Context) {
        context.getSharedPreferences(STORE, Context.MODE_PRIVATE).edit()
            .putInt(FONT, fontPercent).putInt(TITLE, titlePercent)
            .putString(TITLE_COLOR, titleColor.name).putString(BODY_COLOR, bodyColor.name)
            .putString(BORDER, border.name).apply()
    }

    companion object {
        val sizes = listOf(90, 100, 110, 120, 130)
        private const val STORE = "RedesignAppearance"
        private const val FONT = "fontPercentage"
        private const val TITLE = "titlePercentage"
        private const val TITLE_COLOR = "titlePalette"
        private const val BODY_COLOR = "textPalette"
        private const val BORDER = "cardPalette"

        private fun safeSize(size: Int) = size.takeIf { it in sizes } ?: 100

        fun read(context: Context): AppearanceSettings = with(context.getSharedPreferences(STORE, Context.MODE_PRIVATE)) {
            AppearanceSettings(safeSize(getInt(FONT, 100)), safeSize(getInt(TITLE, 100)),
                AppearancePalette.from(getString(TITLE_COLOR, null)), AppearancePalette.from(getString(BODY_COLOR, null)),
                AppearancePalette.from(getString(BORDER, null)))
        }

        fun read(bundle: Bundle): AppearanceSettings = with(bundle) {
            AppearanceSettings(safeSize(getInt(FONT, 100)), safeSize(getInt(TITLE, 100)),
                AppearancePalette.from(getString(TITLE_COLOR)), AppearancePalette.from(getString(BODY_COLOR)),
                AppearancePalette.from(getString(BORDER)))
        }
    }
}

/** Applies appearance before inflation without changing the device's accessibility font scale. */
open class AppearanceActivity : AppCompatActivity() {
    private lateinit var appliedAppearance: AppearanceSettings
    protected var systemFontScale: Float = 1f
        private set

    override fun attachBaseContext(newBase: Context) {
        systemFontScale = newBase.resources.configuration.fontScale
        appliedAppearance = AppearanceSettings.read(newBase)
        super.attachBaseContext(appliedAppearance.withFont(newBase, systemFontScale))
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Apply after AppCompat selects day/night and before subclasses inflate content.
        appliedAppearance.applyPalette(theme)
    }

    override fun onRestart() {
        super.onRestart()
        if (AppearanceSettings.read(this) != appliedAppearance) recreate()
    }
}
