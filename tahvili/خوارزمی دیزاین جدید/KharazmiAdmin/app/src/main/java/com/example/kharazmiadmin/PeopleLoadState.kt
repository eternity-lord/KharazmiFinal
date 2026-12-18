package com.example.kharazmiadmin

import android.app.Activity
import android.view.View
import android.widget.TextView
import androidx.annotation.StringRes
import androidx.core.view.isVisible

/** Inline feedback shared by the people directory, profiles and edit forms. */
internal class PeopleLoadState(activity: Activity, retryAction: () -> Unit) {
    private val panel = activity.findViewById<View>(R.id.peopleLoadPanel)
    private val message = activity.findViewById<TextView>(R.id.peopleLoadMessage)
    private val retry = activity.findViewById<View>(R.id.peopleLoadRetry)

    init {
        retry.setOnClickListener { retryAction() }
    }

    fun loading() = show(R.string.redesign_people_loading, canRetry = false)
    fun failed(@StringRes reason: Int) = show(reason, canRetry = true)

    fun show(@StringRes label: Int, canRetry: Boolean) {
        message.setText(label)
        retry.isVisible = canRetry
        panel.isVisible = true
    }

    fun ready() {
        panel.isVisible = false
    }
}
