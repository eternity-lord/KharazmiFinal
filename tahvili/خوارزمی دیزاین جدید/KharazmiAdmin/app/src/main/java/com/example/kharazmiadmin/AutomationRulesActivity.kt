package com.example.kharazmiadmin

import android.os.Bundle
import android.text.InputFilter
import android.text.InputType
import android.view.View
import android.widget.ArrayAdapter
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ListView
import androidx.lifecycle.lifecycleScope
import com.google.android.material.button.MaterialButton
import java.util.Calendar
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import retrofit2.HttpException

class AutomationRulesActivity : BaseActivity() {
    private data class Condition(val key: String, val label: Int, val unit: Int = 0, val max: Int = 365,
        val action: String = "parent_notification")
    private val conditions = listOf(
        Condition("attendance_low", R.string.automation_attendance, R.string.automation_percent, 100),
        Condition("absence_high", R.string.automation_absence, R.string.automation_count),
        Condition("installment_due", R.string.automation_due),
        Condition("installment_overdue", R.string.automation_overdue),
        Condition("homework_deadline", R.string.automation_homework, R.string.automation_hours, 720, "student_notification"),
        Condition("grade_low", R.string.automation_grade, R.string.automation_score, 100),
        Condition("student_inactive", R.string.automation_idle, R.string.automation_days),
        Condition("lead_uncontacted", R.string.automation_lead, R.string.automation_days, 365, "crm_reminder")
    )
    private lateinit var api: AutomationApi
    private lateinit var state: PeopleLoadState
    private lateinit var rules: ListView
    private lateinit var create: View
    private lateinit var refresh: View
    private var rows = emptyList<AutomationRuleRow>()
    private var busy = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val prefs = getSharedPreferences("UserCreds", MODE_PRIVATE)
        if (prefs.getString("USER_SUB_ROLE", null) != "admin" || SecureLoginStore.getToken(this).isBlank()) {
            finish()
            return
        }
        setContentView(R.layout.activity_automation_rules)
        api = RetrofitClient.getInstance(this).create(AutomationApi::class.java)
        rules = findViewById(R.id.automationRules)
        create = findViewById(R.id.btnAutomationCreate)
        refresh = findViewById(R.id.btnAutomationRefresh)
        state = PeopleLoadState(this, ::load)
        rules.setOnItemClickListener { _, _, position, _ -> if (!busy) rows.getOrNull(position)?.let(::actions) }
        create.setOnClickListener {
            redesignAlertDialog(this).setTitle(R.string.automation_condition)
                .setItems(conditions.map { getString(it.label) }.toTypedArray()) { _, which -> editor(conditions[which], null) }
                .setNegativeButton(R.string.common_cancel, null).show()
        }
        refresh.setOnClickListener { load() }
        load()
    }

    private fun load() = request(R.string.automation_load_error) { render(api.list()) }

    private fun render(items: List<AutomationRuleRow>) {
        rows = items.sortedByDescending { it.id }
        rules.adapter = ArrayAdapter(this, android.R.layout.simple_list_item_1, rows.map { row ->
            getString(R.string.automation_rule_row, row.name.orEmpty(),
                getString(conditions.find { it.key == row.condition_type }?.label ?: R.string.automation_unsupported),
                getString(if (row.active == true) R.string.automation_active else R.string.automation_inactive))
        })
        if (rows.isEmpty()) state.show(R.string.automation_empty, false) else state.ready()
    }

    private fun request(error: Int = R.string.automation_error, action: suspend () -> Unit) {
        if (busy) return
        busy = true
        create.isEnabled = false
        refresh.isEnabled = false
        state.loading()
        lifecycleScope.launch {
            try {
                action()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (failure: Exception) {
                val reason = when ((failure as? HttpException)?.code()) {
                    401, 403 -> R.string.common_no_access
                    409 -> R.string.automation_inactive
                    422 -> R.string.automation_unsupported
                    503 -> R.string.automation_storage_error
                    else -> error
                }
                state.failed(reason)
            } finally {
                busy = false
                create.isEnabled = true
                refresh.isEnabled = true
            }
        }
    }

    private fun actions(row: AutomationRuleRow) {
        val condition = conditions.find { it.key == row.condition_type }
        val toggle = if (row.active == true) R.string.automation_deactivate else R.string.automation_activate
        val compatible = condition != null && (row.action_type in actionChoices(condition) ||
            (condition.action == "parent_notification" && row.action_type == "parent_alert"))
        val options = listOf(R.string.automation_edit, toggle, R.string.automation_preview, R.string.automation_history)
        redesignAlertDialog(this).setTitle(row.name.orEmpty()).setItems(options.map { getString(it) }.toTypedArray()) { _, which ->
            when (which) {
                0 -> if (condition != null) editor(condition, row) else unsupported()
                1 -> {
                    val active = row.active != true
                    redesignAlertDialog(this).setTitle(toggle).setMessage(getString(
                        if (active) R.string.automation_activate_confirm else R.string.automation_deactivate_confirm, row.name.orEmpty()))
                        .setNegativeButton(R.string.common_cancel, null).setPositiveButton(toggle) { _, _ ->
                            request { api.update(row.id, AutomationRuleWrite(active = active)); render(api.list()) }
                        }.show()
                }
                2 -> if (compatible) preview(row) else unsupported()
                else -> request {
                    val history = api.history(row.id)
                    message(R.string.automation_history, history.joinToString("\n\n") { entry ->
                        listOfNotNull(historyDate(entry.triggered_at), entry.details).joinToString("\n")
                    }.ifBlank { getString(R.string.automation_history_empty) })
                }
            }
        }.setNegativeButton(R.string.common_cancel, null).show()
    }

    private fun historyDate(raw: String?): String? {
        val date = JalaliUtils.parseProjectDate(raw?.substringBefore('T')) ?: return null
        val (y, m, d) = JalaliUtils.gregorianToJalali(date.get(Calendar.YEAR), date.get(Calendar.MONTH) + 1, date.get(Calendar.DAY_OF_MONTH))
        return JalaliUtils.formatJalali(y, m, d)
    }

    private fun actionChoices(condition: Condition) = if (condition.action == "parent_notification")
        listOf(condition.action, "sms") else listOf(condition.action)

    private fun actionLabel(action: String) = when (action) {
        "sms" -> R.string.automation_sms
        "student_notification" -> R.string.automation_student
        "crm_reminder" -> R.string.automation_staff
        else -> R.string.automation_parent
    }

    private fun editor(condition: Condition, row: AutomationRuleRow?) {
        val inputs = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            val pad = resources.getDimensionPixelSize(R.dimen.spacing_normal)
            setPaddingRelative(pad, 0, pad, pad)
        }
        val name = EditText(this).apply {
            hint = getString(R.string.automation_rule_name)
            filters = arrayOf(InputFilter.LengthFilter(100))
            setSingleLine(true)
            setText(row?.name.orEmpty())
        }
        val threshold = EditText(this).apply {
            if (condition.unit != 0) hint = getString(R.string.automation_threshold, getString(condition.unit))
            inputType = InputType.TYPE_CLASS_NUMBER or InputType.TYPE_NUMBER_FLAG_DECIMAL
            setText(row?.threshold?.toString().orEmpty())
        }
        val choices = actionChoices(condition)
        var selected = row?.action_type?.takeIf { it in choices } ?: choices.first()
        val action = MaterialButton(this).apply { text = getString(R.string.automation_action, getString(actionLabel(selected))) }
        action.setOnClickListener {
            redesignAlertDialog(this).setTitle(R.string.automation_condition)
                .setItems(choices.map { getString(actionLabel(it)) }.toTypedArray()) { _, which ->
                    selected = choices[which]
                    action.text = getString(R.string.automation_action, getString(actionLabel(selected)))
                }.setNegativeButton(R.string.common_cancel, null).show()
        }
        inputs.addView(name)
        if (condition.unit != 0) inputs.addView(threshold)
        inputs.addView(action)
        val scroll = android.widget.ScrollView(this).apply { addView(inputs) }
        val dialog = redesignAlertDialog(this).setTitle(condition.label).setView(scroll)
            .setNegativeButton(R.string.common_cancel, null).setPositiveButton(R.string.automation_save, null).create()
        dialog.setOnShowListener {
            dialog.getButton(android.content.DialogInterface.BUTTON_POSITIVE).setOnClickListener {
                val cleaned = name.text.toString().trim()
                val value = if (condition.unit == 0) 1.0 else threshold.text.toString().map { c ->
                    when { c == '٫' || c == ',' -> '.'; c.isDigit() -> c.digitToInt().digitToChar(); else -> c }
                }.joinToString("").toDoubleOrNull()
                when {
                    cleaned.isEmpty() -> name.error = getString(R.string.automation_invalid_name)
                    value == null || !value.isFinite() || value <= 0 || value > condition.max ->
                        threshold.error = getString(R.string.automation_invalid_threshold, condition.max.toString())
                    else -> {
                        dialog.dismiss()
                        val body = AutomationRuleWrite(cleaned, if (row == null) condition.key else null, value, selected,
                            if (row == null) false else null)
                        request { if (row == null) api.create(body) else api.update(row.id, body); render(api.list()) }
                    }
                }
            }
        }
        dialog.show()
    }

    private fun preview(row: AutomationRuleRow) = request {
        val result = api.execute(row.id, true)
        state.ready()
        val effect = getString(if (row.action_type == "sms") R.string.automation_sms_only else R.string.automation_notification_only)
        val prompt = redesignAlertDialog(this).setTitle(R.string.automation_preview)
            .setMessage(getString(R.string.automation_preview_result, result.triggered_actions_count, effect))
            .setNegativeButton(R.string.common_cancel, null)
        if (row.active == true && result.triggered_actions_count > 0) prompt.setPositiveButton(R.string.automation_execute) { _, _ ->
            request {
                val execution = api.execute(row.id, false)
                message(R.string.automation_execute, getString(R.string.automation_done, execution.triggered_actions_count, effect))
            }
        }
        prompt.show()
    }

    private fun unsupported() = message(R.string.automation_title, getString(R.string.automation_unsupported))
    private fun message(title: Int, body: String) {
        state.ready()
        redesignAlertDialog(this).setTitle(title).setMessage(body).setPositiveButton(R.string.btn_dismiss, null).show()
    }
}
