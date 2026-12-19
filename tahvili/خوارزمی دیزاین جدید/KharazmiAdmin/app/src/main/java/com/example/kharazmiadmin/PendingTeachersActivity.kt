package com.example.kharazmiadmin

import android.graphics.BitmapFactory
import android.os.Bundle
import android.util.Base64
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.ImageView
import android.widget.TextView
import android.widget.Toast
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import kotlinx.coroutines.launch
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path

// مدل داده معلم
data class TeacherPending(
    val id: Int,
    // FIX(null-data): لیست «در انتظار تایید» برای معلم بدون موبایل/نام ناقص null برمی‌گرداند —
    // null‌پذیر تا یک رکورد ناقص کل لیست را نشکند (fallback در adapter).
    val first_name: String? = null,
    val last_name: String? = null,
    val mobile: String? = null,
    val profile_image: String?,
    // FIX(teacher-approval): شعبه‌ی درخواست — سرور برای رکوردهای بدون انتساب null می‌دهد.
    @com.google.gson.annotations.SerializedName("branch_id") val branchId: Int? = null,
    @com.google.gson.annotations.SerializedName("branch_name") val branchName: String? = null
)

data class ApproveResponse(val message: String)


class PendingTeachersActivity : BaseActivity() {

    private lateinit var api: PendingApi
    private lateinit var rvPending: RecyclerView
    private lateinit var state: PeopleLoadState
    private var loadJob: kotlinx.coroutines.Job? = null
    private var working = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_pending_teachers)
        rvPending = findViewById(R.id.rvPendingTeachers)
        rvPending.layoutManager = LinearLayoutManager(this)
        state = PeopleLoadState(this) { fetchPendingList() }
        api = RetrofitClient.getInstance(this).create(PendingApi::class.java)
    }

    override fun onResume() {
        super.onResume()
        fetchPendingList()
    }

    private fun fetchPendingList() {
        if (working) return
        loadJob?.cancel()
        state.loading()
        rvPending.adapter = null
        loadJob = lifecycleScope.launch {
            try {
                val list = api.getPendingTeachers()
                if (list.isEmpty()) {
                    state.show(R.string.ptch_empty, canRetry = false)
                } else {
                    rvPending.adapter = PendingAdapter(list,
                        onApproveClick = { confirmDecision(it, approve = true) },
                        onRejectClick = { confirmDecision(it, approve = false) })
                    state.ready()
                }
            } catch (cancelled: kotlinx.coroutines.CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                android.util.Log.e("PendingTeachersActivity", "fetchPendingList failed", error)
                state.failed(R.string.ptch_load_error)
            }
        }
    }

    private fun confirmDecision(teacher: TeacherPending, approve: Boolean) {
        if (working || loadJob?.isActive == true) return
        val action = if (approve) R.string.redesign_pending_teacher_approve else R.string.redesign_pending_teacher_reject
        val message = if (approve) R.string.redesign_pending_teacher_approve_message else R.string.redesign_pending_teacher_reject_message
        val branch = teacher.branchName?.takeIf { it.isNotBlank() } ?: getString(R.string.ptch_no_branch)
        val dialog = redesignAlertDialog(this)
            .setTitle(action)
            .setMessage(getString(message, teacher.displayName(this), branch))
            .setPositiveButton(action) { _, _ -> submitDecision(teacher.id, approve) }
            .setNegativeButton(R.string.common_cancel, null)
            .show()
        if (!approve) dialog.getButton(androidx.appcompat.app.AlertDialog.BUTTON_POSITIVE)
            .setTextColor(UiColors.resolve(this, R.color.ds_danger_on_container))
    }

    private fun submitDecision(teacherId: Int, approve: Boolean) {
        if (working) return
        working = true
        state.show(R.string.redesign_pending_teacher_working, canRetry = false)
        rvPending.adapter = null
        lifecycleScope.launch {
            try {
                val result = if (approve) api.approveTeacher(teacherId) else api.rejectTeacher(teacherId)
                CacheManager.clearByPrefix(this@PendingTeachersActivity, "person_list_TEACHER")
                Toast.makeText(this@PendingTeachersActivity, result.message, Toast.LENGTH_LONG).show()
            } catch (cancelled: kotlinx.coroutines.CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                val message = if (approve) R.string.ptch_op_error else R.string.ptch_del_error
                Toast.makeText(this@PendingTeachersActivity, message, Toast.LENGTH_LONG).show()
            } finally {
                working = false
            }
            fetchPendingList()
        }
    }
}

private fun TeacherPending.displayName(context: android.content.Context): String =
    "${first_name.orEmpty()} ${last_name.orEmpty()}".trim()
        .ifEmpty { context.getString(R.string.common_person_unknown) }

// آداپتور آپدیت شده
class PendingAdapter(
    private val list: List<TeacherPending>,
    private val onApproveClick: (TeacherPending) -> Unit,
    private val onRejectClick: (TeacherPending) -> Unit
) : RecyclerView.Adapter<PendingAdapter.VH>() {

    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val name: TextView = v.findViewById(R.id.tvName)
        val mobile: TextView = v.findViewById(R.id.tvMobile)
        // FIX(teacher-approval): خط شعبه در کارت درخواست
        val branch: TextView = v.findViewById(R.id.tvBranch)
        val avatar: ImageView = v.findViewById(R.id.imgAvatar)
        val btnApprove: Button = v.findViewById(R.id.btnApprove)
        val btnReject: Button = v.findViewById(R.id.btnReject) // ✅ دکمه قرمز
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
        val v = LayoutInflater.from(parent.context).inflate(R.layout.item_pending, parent, false)
        return VH(v)
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = list[position]
        // FIX(null-data): نام/موبایل ناقص نباید «null» نشان دهد یا binding را بشکند.
        val ctx = holder.itemView.context
        holder.name.text = item.displayName(ctx)
        holder.mobile.text = item.mobile?.takeIf { it.isNotBlank() } ?: ctx.getString(R.string.pcon_unset)
        // FIX(teacher-approval): شعبه‌ی درخواست نمایش داده می‌شود؛ رکورد بدون انتساب → «بدون شعبه»
        holder.branch.text = ctx.getString(
            R.string.ptch_branch_row,
            item.branchName?.takeIf { it.isNotBlank() } ?: ctx.getString(R.string.ptch_no_branch)
        )

        holder.avatar.setImageResource(android.R.drawable.ic_menu_my_calendar)
        if (item.profile_image != null) {
            try {
                val imageBytes = Base64.decode(item.profile_image, Base64.DEFAULT)
                val decodedImage = BitmapFactory.decodeByteArray(imageBytes, 0, imageBytes.size)
                if (decodedImage != null) holder.avatar.setImageBitmap(decodedImage)
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e; }
        }

        // کلیک روی تایید
        holder.btnApprove.setOnClickListener {
            onApproveClick(item)
        }

        // کلیک روی رد کردن
        holder.btnReject.setOnClickListener {
            onRejectClick(item)
        }
    }

    override fun getItemCount() = list.size
}
