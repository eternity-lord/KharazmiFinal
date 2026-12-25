package com.example.kharazmiadmin

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.widget.LinearLayout
import android.widget.TextView
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import java.util.Locale

class StudentClassFinanceActivity : BaseActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_student_class_finance)
        val studentId = intent.getIntExtra("STUDENT_ID", -1)
        val enrollmentId = intent.getIntExtra("ENROLLMENT_ID", -1)
        ClassCreditActions.attach(this, enrollmentId)
        val title = findViewById<TextView>(R.id.tvClassFinanceTitle)
        val debt = findViewById<TextView>(R.id.tvClassFinanceDebt)
        val stats = findViewById<TextView>(R.id.tvClassFinanceStats)
        val emptyTransactions = findViewById<TextView>(R.id.tvClassFinanceTransactions)
        val transactionRows = findViewById<LinearLayout>(R.id.classFinanceTransactionRows)
        val content = findViewById<View>(R.id.classFinanceContent)

        val refresh = findViewById<View>(R.id.btnClassFinanceRefresh)
        var loading = false
        fun load(state: PeopleLoadState) {
            if (loading) return
            content.visibility = View.GONE
            refresh.isEnabled = false
            if (studentId <= 0 || enrollmentId <= 0) {
                state.show(R.string.redesign_class_finance_invalid, canRetry = false)
                return
            }
            loading = true
            state.show(R.string.class_finance_loading, canRetry = false)
            lifecycleScope.launch {
                try {
                    val data = RetrofitClient.getInstance(this@StudentClassFinanceActivity)
                        .create(ProfileApi::class.java).getStudentClassFinance(studentId, enrollmentId)
                    title.text = getString(R.string.class_finance_open,
                        EnrollmentLabels.classTitle(this@StudentClassFinanceActivity, data.course_title, data.course_code))
                    debt.text = getString(
                        if (data.payable_balance != null) R.string.class_finance_payable else R.string.class_finance_debt,
                        formatAmount(data.payable_balance ?: data.debt),
                        formatAmount(data.debt_teacher), formatAmount(data.debt_institute))
                    data.credit_balance?.takeIf { it > 0 }?.let {
                        debt.append(getString(R.string.class_finance_credit, formatAmount(it)))
                    }
                    val unknown = getString(R.string.class_finance_count_unknown)
                    stats.text = getString(R.string.class_finance_stats,
                        data.sessions_held.toString(), data.sessions_present.toString(), data.sessions_absent.toString(),
                        data.sessions_paid?.toString() ?: unknown, data.sessions_unpaid?.toString() ?: unknown)
                    transactionRows.removeAllViews()
                    data.transactions.forEach { tx ->
                        val view = LayoutInflater.from(transactionRows.context)
                            .inflate(R.layout.item_class_finance_transaction, transactionRows, false)
                        view.findViewById<TextView>(R.id.tvClassFinanceTransactionAmount).text = tx.amount?.let {
                            getString(R.string.redesign_class_finance_amount, String.format(Locale.getDefault(), "%+,d", it))
                        } ?: getString(R.string.redesign_class_finance_amount_unknown)
                        view.findViewById<TextView>(R.id.tvClassFinanceTransactionDetail).text =
                            buildList {
                                add(listOfNotNull(tx.date, tx.description, tx.payment_method)
                                    .filter { it.isNotBlank() }.joinToString(" · ").ifBlank { unknown })
                                tx.remaining_receipt_amount?.let {
                                    add(getString(R.string.class_finance_remaining_receipt, formatAmount(it)))
                                }
                            }.joinToString("\n")
                        transactionRows.addView(view)
                    }
                    emptyTransactions.visibility = if (data.transactions.isEmpty()) View.VISIBLE else View.GONE
                    content.visibility = View.VISIBLE
                    state.ready()
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (_: Exception) {
                    state.failed(R.string.class_finance_error)
                } finally {
                    loading = false
                    refresh.isEnabled = true
                }
            }
        }

        lateinit var state: PeopleLoadState
        state = PeopleLoadState(this) { load(state) }
        refresh.setOnClickListener { load(state) }
        load(state)
    }

    private fun formatAmount(value: Long): String = String.format(Locale.getDefault(), "%,d", value)
}
