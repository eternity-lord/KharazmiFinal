package com.example.kharazmiadmin

import android.os.Bundle
import android.util.TypedValue
import android.view.LayoutInflater
import android.view.View
import android.widget.FrameLayout
import android.widget.TextView
import androidx.appcompat.view.ContextThemeWrapper
import com.google.android.material.card.MaterialCardView
import java.text.NumberFormat
import java.util.Locale

class AppearanceSettingsActivity : AppearanceActivity() {
    private lateinit var draft: AppearanceSettings
    private var initialFontPercent = 100
    private val percent = NumberFormat.getPercentInstance(Locale.forLanguageTag("fa-IR"))

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_appearance_settings)
        val persisted = AppearanceSettings.read(this)
        initialFontPercent = persisted.fontPercent
        draft = if (savedInstanceState == null) persisted else AppearanceSettings.read(savedInstanceState)
        findViewById<View>(R.id.appearanceBack).setOnClickListener { finish() }
        findViewById<View>(R.id.appearanceTitleSize).setOnClickListener {
            pickSize(R.string.appearance_title_size, draft.titlePercent) { draft.copy(titlePercent = it) }
        }
        findViewById<View>(R.id.appearanceTitleColor).setOnClickListener {
            pickPalette(R.string.appearance_title_color, draft.titleColor) { draft.copy(titleColor = it) }
        }
        findViewById<View>(R.id.appearanceBodySize).setOnClickListener {
            pickSize(R.string.appearance_body_size, draft.fontPercent) { draft.copy(fontPercent = it) }
        }
        findViewById<View>(R.id.appearanceBodyColor).setOnClickListener {
            pickPalette(R.string.appearance_body_color, draft.bodyColor) { draft.copy(bodyColor = it) }
        }
        findViewById<View>(R.id.appearanceBorder).setOnClickListener {
            pickPalette(R.string.appearance_border, draft.border) { draft.copy(border = it) }
        }
        findViewById<View>(R.id.appearanceReset).setOnClickListener {
            draft = AppearanceSettings()
            render()
        }
        findViewById<View>(R.id.appearanceSave).setOnClickListener {
            draft.save(this)
            finish()
        }
        render()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        draft.writeTo(outState)
    }

    private fun pickSize(title: Int, selected: Int, apply: (Int) -> AppearanceSettings) {
        val sizes = AppearanceSettings.sizes
        choose(title, sizes.map(::formatSize), sizes.indexOf(selected)) { apply(sizes[it]) }
    }

    private fun pickPalette(title: Int, selected: AppearancePalette, apply: (AppearancePalette) -> AppearanceSettings) {
        val options = AppearancePalette.entries
        choose(title, options.map { getString(it.label) }, selected.ordinal) { apply(options[it]) }
    }

    private fun choose(title: Int, labels: List<String>, selected: Int, apply: (Int) -> AppearanceSettings) {
        redesignAlertDialog(this).setTitle(title)
            .setSingleChoiceItems(labels.toTypedArray(), selected) { dialog, item ->
                draft = apply(item)
                dialog.dismiss()
                render()
            }
            .setNegativeButton(R.string.common_cancel, null)
            .show()
    }

    private fun formatSize(size: Int): String = percent.format(size / 100.0)

    private fun label(view: Int, title: Int, value: String) {
        findViewById<TextView>(view).text = getString(R.string.appearance_option_value, getString(title), value)
    }

    private fun render() {
        label(R.id.appearanceTitleSize, R.string.appearance_title_size, formatSize(draft.titlePercent))
        label(R.id.appearanceTitleColor, R.string.appearance_title_color, getString(draft.titleColor.label))
        label(R.id.appearanceBodySize, R.string.appearance_body_size, formatSize(draft.fontPercent))
        label(R.id.appearanceBodyColor, R.string.appearance_body_color, getString(draft.bodyColor.label))
        label(R.id.appearanceBorder, R.string.appearance_border, getString(draft.border.label))
        val sample = findViewById<FrameLayout>(R.id.appearancePreview)
        // Keep the preview in the host window's density. Size only the preview text
        // relative to what the host already renders, so the draft does not create a
        // second display configuration or affect the editing controls.
        val previewContext = ContextThemeWrapper(this, R.style.Theme_GajAdmin)
        val relativeFont = draft.fontPercent.toFloat() / initialFontPercent
        draft.applyPalette(previewContext.theme)
        val preview = LayoutInflater.from(previewContext)
            .inflate(R.layout.layout_appearance_preview, sample, false) as MaterialCardView
        // Apply draft tokens explicitly: the activity's inflater factory can reuse the host
        // theme for widgets, while this one card must render the unsaved configuration.
        val tokens = previewContext.obtainStyledAttributes(intArrayOf(
            R.attr.appearancePageSize, R.attr.appearanceTitleColor, R.attr.appearanceBodyColor,
            R.attr.appearanceCardWidth, R.attr.appearanceCardStroke,
        ))
        try {
            val res = previewContext.resources
            preview.findViewById<TextView>(R.id.appearancePreviewTitle).apply {
                setTextSize(TypedValue.COMPLEX_UNIT_PX, tokens.getDimensionPixelSize(0,
                    res.getDimensionPixelSize(R.dimen.font_size_page_title)) * relativeFont)
                setTextColor(tokens.getColorStateList(1) ?: textColors)
            }
            preview.findViewById<TextView>(R.id.appearancePreviewBody).apply {
                setTextSize(TypedValue.COMPLEX_UNIT_PX, res.getDimensionPixelSize(R.dimen.font_size_body) * relativeFont)
                setTextColor(tokens.getColorStateList(2) ?: textColors)
            }
            preview.strokeWidth = tokens.getDimensionPixelSize(3, preview.strokeWidth)
            tokens.getColorStateList(4)?.let { preview.setStrokeColor(it) }
        } finally {
            tokens.recycle()
        }
        sample.removeAllViews()
        sample.addView(preview)
    }
}
