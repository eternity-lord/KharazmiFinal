package com.example.kharazmiadmin

import android.os.Bundle
import android.widget.TextView
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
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
        val transactions = findViewById<TextView>(R.id.tvClassFinanceTransactions)
        if (studentId <= 0 || enrollmentId <= 0) {
            debt.setText(R.string.class_finance_error)
            return
        }
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val data = RetrofitClient.getInstance(this@StudentClassFinanceActivity)
                    .create(ProfileApi::class.java).getStudentClassFinance(studentId, enrollmentId)
                withContext(Dispatchers.Main) {
                    title.text = getString(R.string.class_finance_open, EnrollmentLabels.classTitle(this@StudentClassFinanceActivity, data.course_title, data.course_code))
                    debt.text = getString(
                        if (data.payable_balance != null) R.string.class_finance_payable else R.string.class_finance_debt,
                        StudentProfileFormat.formatCurrency(data.payable_balance ?: data.debt),
                        StudentProfileFormat.formatCurrency(data.debt_teacher),
                        StudentProfileFormat.formatCurrency(data.debt_institute))
                    data.credit_balance?.takeIf { it > 0 }?.let {
                        debt.append(getString(R.string.class_finance_credit, StudentProfileFormat.formatCurrency(it)))
                    }
                    val unknown = getString(R.string.class_finance_count_unknown)
                    stats.text = getString(R.string.class_finance_stats,
                        data.sessions_held.toString(), data.sessions_present.toString(), data.sessions_absent.toString(),
                        data.sessions_paid?.toString() ?: unknown, data.sessions_unpaid?.toString() ?: unknown)
                    transactions.text = if (data.transactions.isEmpty()) getString(R.string.class_finance_no_transactions)
                    else data.transactions.joinToString("\n") { tx ->
                        getString(R.string.class_finance_transaction_row,
                            tx.date ?: "—", String.format(Locale.US, "%,d", tx.amount ?: 0L),
                            tx.description ?: "—", tx.payment_method ?: "—")
                    }
                }
            } catch (e: Exception) {
                if (e is kotlinx.coroutines.CancellationException) throw e
                withContext(Dispatchers.Main) { debt.setText(R.string.class_finance_error) }
            }
        }
    }
}
