package com.example.kharazmiadmin

import android.view.View
import android.widget.ArrayAdapter
import android.widget.ListView
import android.widget.TextView
import androidx.core.view.isVisible
import androidx.lifecycle.lifecycleScope
import com.google.android.material.button.MaterialButton
import com.google.android.material.textfield.TextInputEditText
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

internal fun PeopleArchiveActivity.showLegacyFinance(api: PeopleArchiveApi, errorText: (Exception) -> String) {
    val layout = layoutInflater.inflate(R.layout.dialog_legacy_finance, null)
    val input = layout.findViewById<TextInputEditText>(R.id.legacyFinanceQuery)
    val status = layout.findViewById<TextView>(R.id.legacyFinanceStatus)
    val list = layout.findViewById<ListView>(R.id.legacyFinanceResults)
    val search = layout.findViewById<MaterialButton>(R.id.legacyFinanceSearch)
    val more = layout.findViewById<MaterialButton>(R.id.legacyFinanceMore)
    val popup = androidx.appcompat.app.AlertDialog.Builder(this).setTitle(R.string.legacy_finance_title).setView(layout)
        .setNegativeButton(R.string.common_cancel, null).create()
    var activeJob: Job? = null
    var displayedQuery = ""
    var cursor: Int? = null
    var items = emptyList<LegacyFinanceItem>()
    var applying = false

    fun label(item: LegacyFinanceItem) = getString(R.string.legacy_finance_item,
        item.student_name, item.course_name, item.course_code, item.teacher_name,
        getString(if (item.plan == null) R.string.legacy_finance_manual else R.string.legacy_finance_ready))

    fun load(append: Boolean = false) {
        if (applying || activeJob?.isActive == true) return
        val query = if (append) displayedQuery else input.text?.toString()?.trim().orEmpty()
        val after = if (append) cursor ?: return else null
        if (!append) {
            items = emptyList()
            list.adapter = ArrayAdapter<String>(this, android.R.layout.simple_list_item_1, emptyList())
            cursor = null
        }
        search.isEnabled = false
        more.isVisible = false
        status.setText(R.string.people_archive_loading)
        activeJob = lifecycleScope.launch {
            try {
                val page = api.findLegacyCases(query, after)
                displayedQuery = query
                cursor = page.next_cursor
                items = items + page.items
                list.adapter = ArrayAdapter(this@showLegacyFinance, android.R.layout.simple_list_item_1, items.map(::label))
                status.setText(if (items.isEmpty()) R.string.legacy_finance_empty else R.string.legacy_finance_pick)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                status.text = errorText(e)
            } finally {
                search.isEnabled = true
                more.isVisible = cursor != null
            }
        }
    }

    list.setOnItemClickListener { _, _, position, _ ->
        if (applying || activeJob?.isActive == true) return@setOnItemClickListener
        val item = items.getOrNull(position) ?: return@setOnItemClickListener
        val plan = item.plan
        if (plan == null) {
            status.setText(R.string.legacy_finance_manual_note)
            return@setOnItemClickListener
        }
        fun money(value: Long) = String.format("%,d", value)
        val prompt = getString(R.string.legacy_finance_confirm, label(item), money(plan.covered.sum()),
            money(plan.wallet_before[0]), money(plan.wallet_after[0]), money(plan.wallet_before[1]), money(plan.wallet_after[1]))
        androidx.appcompat.app.AlertDialog.Builder(this).setTitle(R.string.legacy_finance_preview).setMessage(prompt)
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(R.string.legacy_finance_apply) { _, _ ->
                applying = true
                popup.setCancelable(false)
                popup.getButton(androidx.appcompat.app.AlertDialog.BUTTON_NEGATIVE).isEnabled = false
                search.isEnabled = false
                more.isEnabled = false
                status.setText(R.string.legacy_finance_applying)
                activeJob = lifecycleScope.launch {
                    try {
                        val result = api.applyLegacyCase(item.enrollment_id, LegacyFinanceConfirmation(plan))
                        items = items.filterNot { it.enrollment_id == item.enrollment_id }
                        list.adapter = ArrayAdapter(this@showLegacyFinance, android.R.layout.simple_list_item_1, items.map(::label))
                        CacheManager.clear(this@showLegacyFinance, "student_full_profile_${plan.student_id}")
                        CacheManager.clearByPrefix(this@showLegacyFinance, "today_summary_admin_")
                        status.text = result.message
                    } catch (e: CancellationException) {
                        throw e
                    } catch (e: Exception) {
                        status.text = errorText(e)
                    } finally {
                        applying = false
                        popup.setCancelable(true)
                        popup.getButton(androidx.appcompat.app.AlertDialog.BUTTON_NEGATIVE).isEnabled = true
                        search.isEnabled = true
                        more.isEnabled = true
                    }
                }
            }.show()
    }
    search.setOnClickListener { load() }
    more.setOnClickListener { load(append = true) }
    popup.setOnDismissListener { if (!applying) activeJob?.cancel() }
    popup.show()
    load()
}
