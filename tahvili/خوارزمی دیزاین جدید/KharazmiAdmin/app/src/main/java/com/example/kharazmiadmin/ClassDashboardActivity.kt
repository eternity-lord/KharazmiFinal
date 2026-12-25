package com.example.kharazmiadmin

import android.content.Intent
import android.os.Bundle
import android.view.View
import androidx.lifecycle.lifecycleScope
import android.widget.TextView
import android.widget.Toast
import com.google.android.material.card.MaterialCardView
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch

class ClassDashboardActivity : BaseActivity() {

    private var classId: Int = -1
    private var className: String = ""
    private var isSuspended: Boolean = false
    private var canUseActions = false
    private var classCode = ""

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_class_dashboard)

        classId = intent.getIntExtra("CLASS_ID", -1)
        className = intent.getStringExtra("CLASS_NAME") ?: ""
        classCode = intent.getStringExtra("CLASS_CODE").orEmpty()
        val financeAllowed = getSharedPreferences("UserCreds", MODE_PRIVATE)
            .getString("USER_SUB_ROLE", null) in setOf("admin", "secretary")
        findViewById<View>(R.id.btnFinancial).visibility = if (financeAllowed) View.VISIBLE else View.GONE
        findViewById<TextView>(R.id.tvClassName).text = getString(R.string.cdash_mgmt_title, className)
        setActionState(false)
        loadSummary()

        // 1. دکمه جلسه جدید -> میره به همون AttendanceActivity ولی با حالت جدید
        findViewById<MaterialCardView>(R.id.btnNewSession).setOnClickListener {
            if (!canUseActions) {
                Toast.makeText(this, getString(R.string.common_class_activate), Toast.LENGTH_LONG).show()
                return@setOnClickListener
            }
            val intent = Intent(this, AttendanceActivity::class.java)
            intent.putExtra("TARGET_COURSE_ID", classId)
            intent.putExtra("TARGET_COURSE_NAME", className)
            // یک فلگ میفرستیم که بدونه باید جلسه جدید بسازه
            intent.putExtra("MODE", "NEW_SESSION")
            startActivity(intent)
        }

        // 2. دکمه تاریخچه جلسات (بعدا میسازیم)
        findViewById<MaterialCardView>(R.id.btnSessionHistory).setOnClickListener {
            if (!canUseActions) {
                Toast.makeText(this, getString(R.string.common_class_activate), Toast.LENGTH_LONG).show()
                return@setOnClickListener
            }
            startActivity(PastSessionsActivity.forClass(this, classId, className, classCode))
        }

        // 3. دکمه لیست دانش‌آموزان -> میره به همون ClassSetupActivity ولی فقط برای نمایش
        findViewById<MaterialCardView>(R.id.btnStudentList).setOnClickListener {
            if (!canUseActions) {
                Toast.makeText(this, getString(R.string.common_class_activate), Toast.LENGTH_LONG).show()
                return@setOnClickListener
            }
            val intent = Intent(this, ClassSetupActivity::class.java)
            intent.putExtra("CLASS_ID", classId)
            intent.putExtra("CLASS_NAME", className)
            startActivity(intent)
        }

        // 4. دکمه مالی (بعدا میسازیم)
        findViewById<MaterialCardView>(R.id.btnFinancial).setOnClickListener {
            if (!canUseActions) {
                Toast.makeText(this, getString(R.string.common_class_activate), Toast.LENGTH_LONG).show()
                return@setOnClickListener
            }
            if (financeAllowed) startActivity(InvoiceActivity.forClass(this, classId, className, classCode))
        }
    }

    private fun loadSummary() {
        val status = findViewById<TextView>(R.id.tvClassDashboardStatus)
        status.setText(R.string.rebuild_session_class_loading)
        val retrofit = RetrofitClient.getInstance(this)
        val reportApi = retrofit.create(ClassDetailApi::class.java)
        val invoiceApi = retrofit.create(InvoiceApi::class.java)
        lifecycleScope.launch {
            try {
                val report = reportApi.getClassReport(classId)
                val details = invoiceApi.getClassDetails(classId)
                className = report.info.title
                classCode = report.info.code
                isSuspended = details.course_info?.is_suspended ?: error("Missing class status")
                findViewById<TextView>(R.id.tvClassName).text = getString(R.string.cdash_mgmt_title, className)
                status.setText(if (isSuspended) R.string.redesign_class_state_suspended else R.string.redesign_class_state_active)
                findViewById<TextView>(R.id.tvSessionPrice).apply {
                    text = getString(R.string.cdash_counts, report.info.total_students, report.info.session_count)
                    visibility = View.VISIBLE
                }
                setActionState(!isSuspended)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                status.setText(R.string.common_list_error)
            }
        }
    }

    private fun setActionState(enabled: Boolean) {
        canUseActions = enabled
        listOf(R.id.btnNewSession, R.id.btnSessionHistory, R.id.btnStudentList, R.id.btnFinancial).forEach { id ->
            findViewById<View>(id).apply {
                isEnabled = enabled
                alpha = if (enabled) 1f else 0.5f
            }
        }
    }
}
