package com.example.kharazmiadmin

import android.content.Context
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import ir.hamsaa.persiandatepicker.PersianDatePickerDialog

/** Shared modal surface: theme, colors and sizing only; callers own actions and dismissal. */
internal fun redesignAlertDialog(context: Context): MaterialAlertDialogBuilder =
    MaterialAlertDialogBuilder(context)

/** Preserve the Jalali wheel, selection bounds and every caller’s labels and callbacks. */
internal fun redesignPersianDatePicker(context: Context): PersianDatePickerDialog =
    PersianDatePickerDialog(context)
        .setActionTextColor(UiColors.resolve(context, R.color.redesign_dialog_action))
        .setBackgroundColor(UiColors.resolve(context, R.color.ds_bg_surface))
        .setPickerBackgroundColor(UiColors.resolve(context, R.color.ds_bg_surface_2))
        .setTitleColor(UiColors.resolve(context, R.color.ds_text_primary))
