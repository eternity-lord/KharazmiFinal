package com.example.kharazmiadmin

import android.os.Bundle
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import android.widget.Toast
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class PendingClassDetailActivity : BaseActivity() {

    private var courseId: Int = -1
    private var teacherPrice: Long = 0
    private lateinit var rv: RecyclerView

    // استفاده از اینترفیس‌های عمومی
    private lateinit var invoiceApi: InvoiceApi
    private lateinit var adminApi: AdminClassApi

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_pending_class_detail)

        courseId = intent.getIntExtra("COURSE_ID", -1)
        teacherPrice = intent.getLongExtra("TEACHER_PRICE", 0)
        val instituteShare = intent.getLongExtra("INSTITUTE_SHARE", 0)
        val title = intent.getStringExtra("TITLE") ?: ""
        val fixedRate = intent.getBooleanExtra("FIXED_TEACHER_RATE", false)
        val scheduleUnknown = intent.getBooleanExtra("SCHEDULE_UNKNOWN", false)
        if (courseId <= 0) {
            finish()
            return
        }

        findViewById<TextView>(R.id.tvHeaderTitle).text = getString(R.string.pclsdet_header, title)
        // FIX (audit-v2/blind-approve-2b): نمایش مبلغ واقعی قبل از تأیید — قبلاً هاردکد «۰» بود.
        findViewById<TextView>(R.id.tvTeacherAsk).text = getString(R.string.common_toman_format, teacherPrice)
        findViewById<TextView>(R.id.tvInstShare).text = getString(R.string.common_toman_format, instituteShare)
        if (fixedRate) {
            findViewById<TextView>(R.id.tvTeacherFeeLabel).setText(R.string.pclsdet_fixed_teacher_fee)
            findViewById<View>(R.id.tvFinalFeeLabel).visibility = View.GONE
            findViewById<View>(R.id.tvFinalCost).visibility = View.GONE
        } else {
            findViewById<TextView>(R.id.tvFinalCost).text = getString(R.string.common_toman_format, teacherPrice + instituteShare)
        }
        rv = findViewById(R.id.rvStudentsPreview)
        rv.layoutManager = LinearLayoutManager(this)

        val retrofit = RetrofitClient.getInstance(this)
        invoiceApi = retrofit.create(InvoiceApi::class.java) // ✅ Fix: استفاده از فایل ApiInterfaces
        adminApi = retrofit.create(AdminClassApi::class.java)

        findViewById<View>(R.id.btnRetryPendingStudents).setOnClickListener { loadStudents() }
        loadStudents()

        findViewById<View>(R.id.btnConfirmClass).setOnClickListener {
            val displayTitle = title.ifBlank { getString(R.string.redesign_pending_detail_unknown) }
            val fee = getString(R.string.common_toman_format, if (fixedRate) teacherPrice else teacherPrice + instituteShare)
            val summary = if (fixedRate) getString(R.string.pclsdet_fixed_confirm, displayTitle, fee)
                else getString(R.string.redesign_pending_detail_confirm, displayTitle, fee)
            val message = if (scheduleUnknown) "$summary\n\n${getString(R.string.pcls_confirm_unscheduled)}" else summary
            redesignAlertDialog(this)
                .setTitle(if (scheduleUnknown) R.string.pcls_unscheduled_title else R.string.redesign_pending_approve_detail)
                .setMessage(message)
                .setPositiveButton(R.string.redesign_pending_approve_detail) { _, _ -> approveClass(scheduleUnknown) }
                .setNegativeButton(R.string.common_cancel, null)
                .show()
        }
    }

    private fun loadStudents() {
        val status = findViewById<TextView>(R.id.pendingStudentsStatus)
        val count = findViewById<TextView>(R.id.tvStudentCount)
        val retry = findViewById<View>(R.id.btnRetryPendingStudents)
        val confirm = findViewById<View>(R.id.btnConfirmClass)
        confirm.isEnabled = false
        retry.visibility = View.GONE
        count.visibility = View.GONE
        status.visibility = View.VISIBLE
        status.setText(R.string.redesign_roster_loading)
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                // استفاده از متد مشترک getClassDetails
                val response = invoiceApi.getClassDetails(courseId)
                withContext(Dispatchers.Main) {
                    status.setText(R.string.pclsdet_no_student)
                    status.visibility = if (response.students.isEmpty()) View.VISIBLE else View.GONE
                    count.text = getString(R.string.rebuild_pending_roster_count, response.students.size)
                    count.visibility = View.VISIBLE
                    rv.adapter = PendingStudentAdapter(response.students)
                    confirm.isEnabled = true
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                withContext(Dispatchers.Main) {
                    status.setText(R.string.redesign_roster_error)
                    retry.visibility = View.VISIBLE
                }
            }
        }
    }

    private fun approveClass(allowUnscheduled: Boolean) {
        val confirm = findViewById<View>(R.id.btnConfirmClass)
        if (!confirm.isEnabled) return
        confirm.isEnabled = false
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val res = adminApi.approveClass(courseId, allowUnscheduled)
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@PendingClassDetailActivity, getString(R.string.common_ok_msg, res.message), Toast.LENGTH_LONG).show()
                    // FIX (audit-v2/blind-approve-2c): نرخ بالای سقف → دیالوگ هشدار؛ خروج بعد از تأیید کاربر.
                    if (!res.price_warning.isNullOrEmpty()) {
                        redesignAlertDialog(this@PendingClassDetailActivity)
                            .setTitle(getString(R.string.pclsdet_warn_title))
                            .setMessage(res.price_warning)
                            .setPositiveButton(getString(R.string.pclsdet_understood)) { _, _ -> finish() }
                            .setOnCancelListener { finish() }
                            .show()
                    } else {
                        finish()
                    }
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                withContext(Dispatchers.Main) {
                    confirm.isEnabled = true
                    Toast.makeText(this@PendingClassDetailActivity, getString(R.string.pclsdet_op_error), Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    inner class PendingStudentAdapter(private val list: List<StudentItem>) : RecyclerView.Adapter<PendingStudentAdapter.VH>() {
        inner class VH(v: View) : RecyclerView.ViewHolder(v) {
            val tvName: TextView = v.findViewById(android.R.id.text1)
        }
        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
            val v = android.view.LayoutInflater.from(parent.context).inflate(R.layout.item_pending_student_preview, parent, false)
            return VH(v)
        }
        override fun onBindViewHolder(holder: VH, position: Int) {
            holder.tvName.text = "${position + 1}. ${list[position].student_name}"
        }
        override fun getItemCount() = list.size
    }
}
