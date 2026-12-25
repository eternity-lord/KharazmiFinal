package com.example.kharazmiadmin

import android.os.Bundle
import android.content.Intent
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.CheckBox
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import com.google.android.material.textfield.TextInputLayout
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query


class PendingClassesActivity : BaseActivity() {

    private lateinit var rv: RecyclerView
    private lateinit var api: AdminClassApi
    private val selectedIds = linkedSetOf<Int>()
    private var pendingItems: List<PendingClassItem> = emptyList()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_pending_classes)

        rv = findViewById(R.id.rvPendingClasses)
        rv.layoutManager = LinearLayoutManager(this)
        api = RetrofitClient.getInstance(this).create(AdminClassApi::class.java)

        findViewById<Button>(R.id.btnPendingRefresh).setOnClickListener { fetchPending() }
        findViewById<Button>(R.id.btnPendingBulkApprove).setOnClickListener {
            if (selectedIds.isEmpty()) toast("حداقل یک کلاس را انتخاب کنید") else requestBulkApproval()
        }
        findViewById<Button>(R.id.btnPendingBulkReject).setOnClickListener {
            if (selectedIds.isEmpty()) toast("حداقل یک کلاس را انتخاب کنید") else showBulkRejectDialog()
        }
    }

    override fun onResume() {
        super.onResume()
        fetchPending()
    }

    private fun renderSelection() {
        findViewById<View>(R.id.pendingSelectionActions).visibility = if (selectedIds.isEmpty()) View.GONE else View.VISIBLE
        findViewById<TextView>(R.id.pendingSelectionCount).text = getString(R.string.redesign_pending_selected_count, selectedIds.size)
    }

    private fun fetchPending() {
        val status = findViewById<TextView>(R.id.pendingQueueStatus)
        status.visibility = View.VISIBLE
        status.setText(R.string.redesign_queue_loading)
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val list = api.getPendingClasses()
                withContext(Dispatchers.Main) {
                    pendingItems = list
                    selectedIds.retainAll(list.map { it.id }.toSet())
                    renderSelection()
                    status.setText(R.string.pcls_empty)
                    status.visibility = if (list.isEmpty()) View.VISIBLE else View.GONE
                    rv.adapter = PendingClassAdapter(
                        list = list,
                        selectedIds = selectedIds,
                        onSelectionChanged = { id, checked ->
                            if (checked) selectedIds.add(id) else selectedIds.remove(id)
                            renderSelection()
                        },
                        onReviewClick = ::openReview,
                        onApproveClick = { requestClassApproval(it) },
                        onRejectClick = { showRejectDialog(it) }
                    )
                }
            } catch (e: Exception) {
                if (e is kotlinx.coroutines.CancellationException) throw e
                withContext(Dispatchers.Main) { status.setText(R.string.common_list_error) }
            }
        }
    }

    private fun openReview(item: PendingClassItem) {
        startActivity(Intent(this, PendingClassDetailActivity::class.java).apply {
            putExtra("COURSE_ID", item.id)
            putExtra("TITLE", item.title)
            putExtra("TEACHER_PRICE", item.teacher_session_total ?: item.teacher_price ?: 0L)
            putExtra("FIXED_TEACHER_RATE", item.teacher_session_total != null)
            putExtra("INSTITUTE_SHARE", item.base_institute_share ?: 0L)
            putExtra("SCHEDULE_UNKNOWN", item.schedule_check_available == false)
        })
    }

    private fun confirmApproval(summary: String, warning: String? = null, onConfirm: () -> Unit) {
        redesignAlertDialog(this)
            .setTitle(if (warning == null) R.string.redesign_pending_approve_detail else R.string.pcls_unscheduled_title)
            .setMessage(listOfNotNull(summary, warning).joinToString("\n\n"))
            .setPositiveButton(R.string.redesign_pending_approve_detail) { _, _ -> onConfirm() }
            .setNegativeButton(R.string.action_cancel, null)
            .show()
    }

    private fun requestClassApproval(id: Int) {
        val item = pendingItems.firstOrNull { it.id == id } ?: return
        val title = item.title?.takeIf { it.isNotBlank() } ?: getString(R.string.redesign_pending_detail_unknown)
        val summary = getString(R.string.rebuild_pending_single_confirm, title, item.code ?: id.toString())
        if (item.schedule_check_available == false) {
            confirmApproval(summary, getString(R.string.pcls_confirm_unscheduled)) {
                approveClass(id, allow_unscheduled = true)
            }
        } else {
            confirmApproval(summary) { approveClass(id) }
        }
    }

    private fun approveClass(id: Int, allow_unscheduled: Boolean = false) {
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val response = api.approveClass(id, allow_unscheduled)
                withContext(Dispatchers.Main) {
                    selectedIds.remove(id)
                    toast(response.price_warning ?: response.message)
                    fetchPending()
                }
            } catch (e: Exception) {
                if (e is kotlinx.coroutines.CancellationException) throw e
                withContext(Dispatchers.Main) { toast("تأیید انجام نشد؛ تداخل زمان‌بندی یا وضعیت کلاس را بررسی کنید") }
            }
        }
    }

    private fun showRejectDialog(id: Int) {
        showRejectionForm(R.string.pcls_reject_title) { reason -> rejectClass(id, reason) }
    }

    private fun showRejectionForm(title: Int, onAccepted: (String) -> Unit) {
        val builder = redesignAlertDialog(this)
        val form = LayoutInflater.from(builder.context).inflate(R.layout.dialog_pending_rejection, null) as TextInputLayout
        val input = checkNotNull(form.editText)
        val dialog = builder.setTitle(title)
            .setMessage(R.string.redesign_pending_reject_info)
            .setView(form)
            .setPositiveButton(R.string.redesign_pending_reject_confirm, null)
            .setNegativeButton(R.string.action_cancel, null)
            .show()
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).apply {
            setTextColor(UiColors.resolve(this@PendingClassesActivity, R.color.ds_danger_on_container))
            setOnClickListener {
                val reason = input.text.toString().trim()
                if (reason.isEmpty()) {
                    form.error = getString(R.string.redesign_pending_reason_missing)
                    input.requestFocus()
                } else {
                    dialog.dismiss()
                    onAccepted(reason)
                }
            }
        }
    }

    private fun rejectClass(id: Int, reason: String) {
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val res = api.rejectClass(id, reason)
                withContext(Dispatchers.Main) {
                    selectedIds.remove(id)
                    toast(res.message)
                    fetchPending()
                }
            } catch (e: Exception) {
                if (e is kotlinx.coroutines.CancellationException) throw e
                withContext(Dispatchers.Main) { toast(getString(R.string.pcls_op_error)) }
            }
        }
    }

    private fun requestBulkApproval() {
        val ids = selectedIds.toList()
        val hasUnscheduled = pendingItems.any { it.id in ids && it.schedule_check_available == false }
        val summary = getString(R.string.rebuild_pending_bulk_confirm, ids.size)
        val warning = if (hasUnscheduled) getString(R.string.rebuild_pending_unscheduled_bulk_warning) else null
        confirmApproval(summary, warning) { bulkApprove(ids, allow_unscheduled = hasUnscheduled) }
    }

    private fun bulkApprove(ids: List<Int>, allow_unscheduled: Boolean) {
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                RetrofitClient.getInstance(this@PendingClassesActivity).create(ClassApi::class.java)
                    .bulkApprove(BulkClassDecisionRequest(ids, allow_unscheduled = allow_unscheduled))
                withContext(Dispatchers.Main) {
                    selectedIds.clear()
                    renderSelection()
                    toast("${ids.size} کلاس تأیید شد")
                    fetchPending()
                }
            } catch (e: Exception) {
                if (e is kotlinx.coroutines.CancellationException) throw e
                withContext(Dispatchers.Main) { toast("تأیید گروهی انجام نشد؛ تداخل زمان‌بندی را بررسی کنید") }
            }
        }
    }

    private fun showBulkRejectDialog() {
        showRejectionForm(R.string.redesign_pending_reject) { reason -> bulkReject(reason) }
    }

    private fun bulkReject(reason: String) {
        val ids = selectedIds.toList()
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                RetrofitClient.getInstance(this@PendingClassesActivity).create(ClassApi::class.java)
                    .bulkReject(BulkClassDecisionRequest(ids, reason))
                withContext(Dispatchers.Main) {
                    selectedIds.clear()
                    renderSelection()
                    toast("${ids.size} کلاس رد شد")
                    fetchPending()
                }
            } catch (e: Exception) {
                if (e is kotlinx.coroutines.CancellationException) throw e
                withContext(Dispatchers.Main) { toast(getString(R.string.pcls_op_error)) }
            }
        }
    }

    private fun toast(message: String?) = Toast.makeText(this, message ?: "عملیات انجام شد", Toast.LENGTH_LONG).show()
}

class PendingClassAdapter(
    private val list: List<PendingClassItem>,
    private val selectedIds: Set<Int>,
    private val onSelectionChanged: (Int, Boolean) -> Unit,
    private val onReviewClick: (PendingClassItem) -> Unit,
    private val onApproveClick: (Int) -> Unit,
    private val onRejectClick: (Int) -> Unit
) : RecyclerView.Adapter<PendingClassAdapter.VH>() {

    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val check: CheckBox = v.findViewById(R.id.cbPendingClass)
        val title: TextView = v.findViewById(R.id.tvTitle)
        val code: TextView = v.findViewById(R.id.tvCode)
        val teacher: TextView = v.findViewById(R.id.tvTeacher)
        val price: TextView = v.findViewById(R.id.tvPrice)
        val schedule: TextView = v.findViewById(R.id.tvSchedule)
        val issue: TextView = v.findViewById(R.id.tvPendingIssue)
        val btnApprove: MaterialButton = v.findViewById(R.id.btnApproveClass)
        val btnReject: MaterialButton = v.findViewById(R.id.btnRejectClass)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH = VH(
        LayoutInflater.from(parent.context).inflate(R.layout.item_pending_class, parent, false)
    )

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = list[position]
        holder.check.setOnCheckedChangeListener(null)
        holder.check.isChecked = selectedIds.contains(item.id)
        holder.check.setOnCheckedChangeListener { _, checked -> onSelectionChanged(item.id, checked) }
        holder.title.text = item.title?.takeIf { it.isNotBlank() } ?: "کلاس بدون عنوان"
        holder.code.text = holder.itemView.context.getString(R.string.pcls_code_row, item.code ?: item.id.toString())
        holder.teacher.text = holder.itemView.context.getString(R.string.pcls_teacher_row, item.teacher_name?.takeIf { it.isNotBlank() } ?: "نامشخص")
        val total: Long? = item.teacher_session_total
        holder.price.text = if (total != null) {
            val formattedTotal: String = String.format(java.util.Locale.getDefault(), "%,d", total)
            holder.itemView.context.getString(R.string.pcls_fixed_price_row, formattedTotal)
        } else {
            holder.itemView.context.getString(R.string.pcls_price_row, String.format(java.util.Locale.getDefault(), "%,d", item.teacher_price ?: 0L))
        }
        holder.schedule.text = holder.itemView.context.getString(R.string.pcls_sched_row, item.days ?: "روز نامشخص", item.time ?: "ساعت نامشخص")
        val conflictIds = item.conflict_course_ids.orEmpty()
        val conflicts = if (conflictIds.isEmpty()) "" else
            "⚠️ تداخل با کلاس‌های ${conflictIds.joinToString("، ")}"
        val rejection = item.rejection_reason?.takeIf { it.isNotBlank() }?.let { "علت رد قبلی: $it" } ?: ""
        val scheduleWarning = if (item.schedule_check_available == false) holder.itemView.context.getString(R.string.pcls_schedule_unknown) else ""
        holder.issue.text = listOf(conflicts, scheduleWarning, rejection).filter { it.isNotBlank() }.joinToString("\n")
        holder.issue.visibility = if (holder.issue.text.isNullOrBlank()) View.GONE else View.VISIBLE
        holder.itemView.setOnClickListener { onReviewClick(item) }
        holder.btnApprove.setOnClickListener { onApproveClick(item.id) }
        holder.btnReject.setOnClickListener { onRejectClick(item.id) }
    }

    override fun getItemCount() = list.size
}
