package com.example.kharazmiadmin

import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.widget.Toast
import java.text.DateFormat
import java.util.Date

internal object PhoneSmsDrafts {
    fun normalize(phone: String?): String? = PhoneSmsPlan.normalize(phone)

    fun select(activity: Activity, candidates: List<PhoneSmsDraft>) {
        val valid = PhoneSmsPlan.valid(candidates)
        if (valid.isEmpty()) { notice(activity, R.string.phone_sms_no_contacts); return }
        val selected = BooleanArray(valid.size)
        val labels = valid.map { label(activity, it) }.toTypedArray()
        val dialog = redesignAlertDialog(activity)
            .setTitle(activity.getString(R.string.phone_sms_select, valid.size, candidates.size - valid.size))
            .setMultiChoiceItems(labels, selected) { _, index, checked -> selected[index] = checked }
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(R.string.redesign_sms_review, null)
            .create()
        dialog.setOnShowListener {
            dialog.getButton(android.content.DialogInterface.BUTTON_POSITIVE).setOnClickListener {
                val batch = valid.filterIndexed { index, _ -> selected[index] }
                if (batch.isEmpty() || batch.size > PhoneSmsPlan.MAX_BATCH) {
                    Toast.makeText(activity, activity.getString(R.string.phone_sms_batch_limit, PhoneSmsPlan.MAX_BATCH), Toast.LENGTH_SHORT).show()
                } else { dialog.dismiss(); review(activity, batch) }
            }
        }
        dialog.show()
    }

    fun review(activity: Activity, candidates: List<PhoneSmsDraft>) {
        // Same recipient + same body should never make two identical drafts in one batch.
        val drafts = PhoneSmsPlan.prepare(candidates)
        if (drafts.isEmpty()) { notice(activity, R.string.phone_sms_no_contacts); return }
        if (drafts.size > PhoneSmsPlan.MAX_BATCH) {
            Toast.makeText(activity, activity.getString(R.string.phone_sms_batch_limit, PhoneSmsPlan.MAX_BATCH), Toast.LENGTH_SHORT).show()
            return
        }
        val server = RetrofitClient.getInstance(activity).baseUrl()
        val token = SecureLoginStore.getToken(activity)
        fun sameSession() = token == SecureLoginStore.getToken(activity) && server == RetrofitClient.getInstance(activity).baseUrl()
        if (token.isBlank()) { notice(activity, R.string.redesign_dunning_session); return }
        val opened = mutableSetOf<Int>()
        fun showQueue() {
            if (activity.isFinishing || activity.isDestroyed) return
            val labels = drafts.mapIndexed { index, draft ->
                val suffix = if (index in opened) activity.getString(R.string.phone_sms_opened_short) else ""
                label(activity, draft) + suffix
            }.toTypedArray()
            redesignAlertDialog(activity)
                .setTitle(activity.getString(R.string.phone_sms_progress, opened.size, drafts.size))
                .setItems(labels) { _, index ->
                    val draft = drafts[index]
                    val body = listOf(label(activity, draft), draft.text, activity.getString(R.string.phone_sms_help)).joinToString("\n\n")
                    redesignAlertDialog(activity)
                        .setTitle(R.string.redesign_sms_review)
                        .setMessage(body)
                        .setNegativeButton(R.string.phone_sms_back_queue) { _, _ -> showQueue() }
                        .setPositiveButton(R.string.phone_sms_open) { _, _ ->
                            if (!sameSession()) {
                                notice(activity, R.string.redesign_dunning_session)
                            } else {
                                if (open(activity, draft.phone, draft.text)) {
                                    opened.add(index)
                                    record(activity, draft)
                                }
                                if (drafts.size > 1) showQueue()
                            }
                        }.show()
                }.setNegativeButton(R.string.common_cancel, null).show()
        }
        if (drafts.size == 1) {
            val draft = drafts.single()
            redesignAlertDialog(activity).setTitle(R.string.redesign_sms_review)
                .setMessage(listOf(label(activity, draft), draft.text, activity.getString(R.string.phone_sms_help)).joinToString("\n\n"))
                .setNegativeButton(R.string.common_cancel, null)
                .setPositiveButton(R.string.phone_sms_open) { _, _ ->
                    if (!sameSession()) notice(activity, R.string.redesign_dunning_session)
                    else if (open(activity, draft.phone, draft.text)) { record(activity, draft) }
                }.show()
        } else showQueue()
    }

    private fun label(activity: Activity, draft: PhoneSmsDraft): String = listOfNotNull(
        "${draft.name} · \u2066${draft.phone}\u2069", draft.detail, lastOpened(activity, draft.key)
    ).joinToString("\n")

    private fun open(activity: Activity, phone: String?, body: String): Boolean {
        val number = normalize(phone) ?: return false
        return try {
            activity.startActivity(Intent(Intent.ACTION_SENDTO, Uri.fromParts("smsto", number, null))
                .putExtra("sms_body", body))
            notice(activity, R.string.phone_sms_opened)
            true
        } catch (_: ActivityNotFoundException) {
            notice(activity, R.string.phone_sms_no_handler)
            false
        } catch (_: SecurityException) {
            notice(activity, R.string.phone_sms_no_handler)
            false
        }
    }

    private fun historyScope(activity: Activity): String? {
        val session = activity.getSharedPreferences("UserCreds", Activity.MODE_PRIVATE)
        val id = session.getInt("USER_ID", 0).takeIf { it > 0 } ?: return null
        val server = RetrofitClient.getInstance(activity).baseUrl().toString()
        return "$server|${session.getString("USER_SUB_ROLE", "")}|$id|"
    }

    private fun historyKey(activity: Activity, key: String): String? =
        if (!key.startsWith("debtor:") && !key.startsWith("installment:")) null
        else historyScope(activity)?.plus(key)

    private fun history(activity: Activity) = activity.getSharedPreferences("PhoneSmsDraftHistory", Activity.MODE_PRIVATE)

    private fun entries(activity: Activity, prefix: String) = history(activity).all.mapNotNull { (key, value) ->
        val stored = value as? String ?: return@mapNotNull null
        if (!key.startsWith(prefix)) return@mapNotNull null
        val time = stored.substringBefore('|').toLongOrNull() ?: return@mapNotNull null
        Triple(key, time, stored.substringAfter('|', ""))
    }.sortedByDescending { it.second }

    fun showReminderHistory(activity: Activity) {
        if (SecureLoginStore.getToken(activity).isBlank()) { notice(activity, R.string.redesign_dunning_session); return }
        val scope = historyScope(activity) ?: return
        val rows = entries(activity, "${scope}debtor:")
        val format = DateFormat.getDateTimeInstance()
        val dialog = redesignAlertDialog(activity)
            .setTitle(R.string.phone_sms_reminder_history)
            .setPositiveButton(R.string.common_ok, null)
        if (rows.isEmpty()) dialog.setMessage(R.string.phone_sms_history_empty)
        else dialog.setItems(rows.map { (_, time, name) ->
            "$name\n${activity.getString(R.string.phone_sms_last_opened, format.format(Date(time)))}"
        }.toTypedArray(), null)
        dialog.show()
    }

    fun lastOpened(activity: Activity, key: String): String? {
        val scoped = historyKey(activity, key) ?: return null
        val time = history(activity).getString(scoped, null)?.substringBefore('|')?.toLongOrNull()
        return time?.let {
            activity.getString(R.string.phone_sms_last_opened, DateFormat.getDateTimeInstance().format(Date(it)))
        }
    }

    private fun record(activity: Activity, draft: PhoneSmsDraft) {
        val scoped = historyKey(activity, draft.key) ?: return
        val scope = historyScope(activity) ?: return
        val editor = history(activity).edit()
        // Keep at most 100 last-opened entries per server/account, without phone numbers or message bodies.
        entries(activity, scope).filter { it.first != scoped }.drop(99).forEach { editor.remove(it.first) }
        editor.putString(scoped, "${System.currentTimeMillis()}|${draft.name.take(180)}").apply()
    }

    private fun notice(activity: Activity, message: Int) = Toast.makeText(activity, message, Toast.LENGTH_LONG).show()
}
