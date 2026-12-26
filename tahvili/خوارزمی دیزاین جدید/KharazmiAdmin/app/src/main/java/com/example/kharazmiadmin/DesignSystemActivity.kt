package com.example.kharazmiadmin

import android.graphics.Rect
import android.os.Bundle
import androidx.core.widget.NestedScrollView
import android.view.View
import android.widget.Button
import android.widget.ImageView
import android.widget.TextView
import androidx.appcompat.app.AppCompatDelegate
import com.google.android.material.textfield.TextInputEditText
import com.google.android.material.textfield.TextInputLayout

class DesignSystemActivity : BaseActivity() {
    private var previewMode = AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM
    private lateinit var previewState: PeopleLoadState

    override fun onCreate(savedInstanceState: Bundle?) {
        previewMode = savedInstanceState?.getInt("catalog_theme") ?: AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM
        delegate.localNightMode = previewMode
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_design_system)
        findViewById<ImageView>(R.id.imgAvatarSample1).setImageDrawable(AvatarHelper.getAvatar(this, "آزمایشی یک", 101))
        findViewById<ImageView>(R.id.imgAvatarSample2).setImageDrawable(AvatarHelper.getAvatar(this, "آزمایشی دو", 102))
        findViewById<ImageView>(R.id.imgAvatarSample3).setImageDrawable(AvatarHelper.getAvatar(this, "آزمایشی سه", 103))
        findViewById<Button>(R.id.btnCatalogTheme).apply {
            text = getString(R.string.redesign_catalog_theme, getString(themeLabel()))
            setOnClickListener { chooseTheme() }
        }
        findViewById<View>(R.id.btnCatalogSection).setOnClickListener { chooseSection() }
        val sample = findViewById<TextInputEditText>(R.id.etCatalogSample)
        val input = findViewById<TextInputLayout>(R.id.tilCatalogSample)
        val result = findViewById<TextView>(R.id.tvCatalogResult)
        previewState = PeopleLoadState(this) {
            previewState.show(R.string.redesign_catalog_empty, canRetry = false)
        }
        findViewById<View>(R.id.btnCatalogLongSample).setOnClickListener {
            sample.setText(R.string.rebuild_catalog_long_sample)
            input.error = null
            result.setText(R.string.rebuild_catalog_sample_inserted)
        }
        findViewById<View>(R.id.btnCatalogValidate).setOnClickListener {
            val valid = !sample.text.isNullOrBlank()
            input.error = if (valid) null else getString(R.string.redesign_catalog_error)
            result.setText(if (valid) R.string.redesign_catalog_valid else R.string.redesign_catalog_error)
        }
        findViewById<View>(R.id.btnCatalogState).setOnClickListener { chooseSampleState() }
        findViewById<View>(R.id.btnCatalogDialog).setOnClickListener {
            redesignAlertDialog(this).setTitle(R.string.redesign_catalog_dialog)
                .setMessage(R.string.redesign_catalog_dialog_body)
                .setNegativeButton(R.string.common_cancel, null)
                .setPositiveButton(R.string.common_ok) { _, _ -> result.setText(R.string.redesign_catalog_example_done) }.show()
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putInt("catalog_theme", previewMode)
        super.onSaveInstanceState(outState)
    }

    private fun themeLabel(): Int = when (previewMode) {
        AppCompatDelegate.MODE_NIGHT_NO -> R.string.redesign_catalog_light
        AppCompatDelegate.MODE_NIGHT_YES -> R.string.redesign_catalog_dark
        else -> R.string.redesign_catalog_system
    }

    private fun chooseSection() {
        val sections = listOf(
            R.string.redesign_catalog_preview to R.id.catalogPreview,
            R.string.ds_cat_colors to R.id.catalogColors,
            R.string.ds_cat_typography to R.id.catalogTypography,
            R.string.ds_cat_buttons to R.id.catalogButtons,
            R.string.ds_cat_inputs to R.id.catalogInputs,
            R.string.ds_cat_cards to R.id.catalogCards,
            R.string.ds_cat_chips to R.id.catalogChips,
            R.string.ds_cat_status to R.id.catalogStatus,
            R.string.ds_cat_states to R.id.catalogStates,
            R.string.ds_cat_avatars to R.id.catalogAvatars,
        )
        redesignAlertDialog(this).setTitle(R.string.rebuild_catalog_section)
            .setItems(sections.map { getString(it.first) }.toTypedArray()) { _, index ->
                val scroll = findViewById<NestedScrollView>(R.id.catalogScroll)
                val heading = findViewById<View>(sections[index].second)
                val bounds = Rect(0, 0, heading.width, heading.height)
                scroll.offsetDescendantRectToMyCoords(heading, bounds)
                scroll.scrollTo(0, bounds.top - scroll.paddingTop)
            }.setNegativeButton(R.string.common_cancel, null).show()
    }

    private fun chooseTheme() {
        val modes = listOf(AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM, AppCompatDelegate.MODE_NIGHT_NO, AppCompatDelegate.MODE_NIGHT_YES)
        val labels = listOf(R.string.redesign_catalog_system, R.string.redesign_catalog_light, R.string.redesign_catalog_dark)
        redesignAlertDialog(this).setTitle(R.string.redesign_catalog_theme_title)
            .setSingleChoiceItems(labels.map { getString(it) }.toTypedArray(), modes.indexOf(previewMode)) { dialog, index ->
                dialog.dismiss()
                previewMode = modes[index]
                // The delegate need not recreate if the chosen theme is already effective.
                findViewById<Button>(R.id.btnCatalogTheme).text = getString(R.string.redesign_catalog_theme, getString(themeLabel()))
                delegate.localNightMode = previewMode
            }.setNegativeButton(R.string.btn_dismiss, null).show()
    }

    private fun chooseSampleState() {
        val labels = listOf(R.string.redesign_catalog_empty, R.string.redesign_catalog_error_state,
            R.string.redesign_people_loading, R.string.rebuild_catalog_reset_state)
        redesignAlertDialog(this).setTitle(R.string.redesign_catalog_states)
            .setItems(labels.map { getString(it) }.toTypedArray()) { _, index ->
                when (index) {
                    0 -> previewState.show(labels[index], canRetry = false)
                    1 -> previewState.failed(labels[index])
                    2 -> previewState.loading()
                    3 -> previewState.ready()
                }
            }.setNegativeButton(R.string.common_cancel, null).show()
    }
}
