package com.example.kharazmiadmin

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import android.widget.ImageView
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import androidx.core.view.isVisible
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import retrofit2.http.Body
import retrofit2.http.POST

// مدل داده
data class HistoryRequest(val course_id: Int)
data class SessionHistoryItem(
    val session_id: Int, val date: String,
    val attendees: Int, val cost_per_student: Long, val total_cost: Long,
    val status: String? = "Finished",
    val start_time: String? = null,
    val end_time: String? = null,
    val session_code: Int? = null
)


class SessionHistoryActivity : BaseActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_session_history)

        val classId = intent.getIntExtra("CLASS_ID", -1)
        val rv = findViewById<RecyclerView>(R.id.rvHistory)
        rv.layoutManager = LinearLayoutManager(this)

        val state = findViewById<View>(R.id.sessionHistoryState)
        val message = findViewById<TextView>(R.id.sessionHistoryMessage)
        val retry = findViewById<View>(R.id.sessionHistoryRetry)
        if (classId == -1) {
            message.setText(R.string.redesign_history_missing_class)
            return
        }

        fun loadHistory() {
            state.isVisible = true
            retry.isVisible = false
            rv.isVisible = false
            message.setText(R.string.redesign_history_loading)
            lifecycleScope.launch {
                try {
                    val api = RetrofitClient.getInstance(this@SessionHistoryActivity).create(HistoryApi::class.java)
                    val list = api.getHistory(HistoryRequest(classId))
                    state.isVisible = list.isEmpty()
                    if (list.isEmpty()) {
                        message.setText(R.string.shist_empty)
                    } else {
                        rv.adapter = HistoryAdapter(list)
                        rv.isVisible = true
                    }
                } catch (e: CancellationException) {
                    throw e
                } catch (_: Exception) {
                    message.setText(R.string.shist_error)
                    retry.isVisible = true
                }
            }
        }
        retry.setOnClickListener { loadHistory() }
        loadHistory()
    }
}

class HistoryAdapter(private val list: List<SessionHistoryItem>) : RecyclerView.Adapter<HistoryAdapter.VH>() {
    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val date: TextView = v.findViewById(R.id.tvDate)
        val code: TextView = v.findViewById(R.id.tvHistorySessionCode)
        val attendees: TextView = v.findViewById(R.id.tvAttendees)
        val cost: TextView = v.findViewById(R.id.tvCost)
        val tvStatus: TextView = v.findViewById(R.id.tvStatus)
        val imgStatusIcon: ImageView = v.findViewById(R.id.imgStatusIcon)
        val tvTime: TextView = v.findViewById(R.id.tvTime)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
        val v = LayoutInflater.from(parent.context).inflate(R.layout.item_session_history, parent, false)
        return VH(v)
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = list[position]
        holder.date.text = holder.itemView.context.getString(R.string.shist_date, item.date)
        holder.code.isVisible = item.session_code != null
        holder.code.text = item.session_code?.let { holder.itemView.context.getString(R.string.redesign_history_code, it) }
        holder.attendees.text = holder.itemView.context.getString(R.string.shist_att, item.attendees)
        holder.cost.text = holder.itemView.context.getString(R.string.shist_cost, String.format("%,d", item.cost_per_student))

        // 🆕 نمایش زمان واقعی شروع/پایان جلسه (برای کلاس‌های زنده)
        if (!item.start_time.isNullOrEmpty()) {
            holder.tvTime.visibility = View.VISIBLE
            val end = item.end_time ?: ""
            holder.tvTime.text = if (end.isNotEmpty()) holder.itemView.context.getString(R.string.shist_time_full, item.start_time, end) else holder.itemView.context.getString(R.string.shist_time_start, item.start_time)
        } else {
            holder.tvTime.visibility = View.GONE
        }

        // نمایش بصری دقیق بر اساس وضعیت جلسه (عادی، اصلاح‌شده، حذف‌شده)
        val statusVal = item.status ?: "Finished"
        when (statusVal.lowercase()) {
            "finished" -> {
                holder.tvStatus.text = holder.itemView.context.getString(R.string.shist_st_done)
                holder.tvStatus.setTextColor(UiColors.resolve(holder.itemView.context, R.color.status_success))
                holder.imgStatusIcon.setImageResource(android.R.drawable.checkbox_on_background)
                holder.imgStatusIcon.imageTintList = android.content.res.ColorStateList.valueOf(UiColors.resolve(holder.itemView.context, R.color.status_success))
            }
            "modified" -> {
                holder.tvStatus.text = holder.itemView.context.getString(R.string.shist_st_modified)
                holder.tvStatus.setTextColor(UiColors.resolve(holder.itemView.context, R.color.status_warning))
                holder.imgStatusIcon.setImageResource(android.R.drawable.ic_menu_edit)
                holder.imgStatusIcon.imageTintList = android.content.res.ColorStateList.valueOf(UiColors.resolve(holder.itemView.context, R.color.status_warning))
            }
            "deleted" -> {
                holder.tvStatus.text = holder.itemView.context.getString(R.string.shist_st_deleted)
                holder.tvStatus.setTextColor(UiColors.resolve(holder.itemView.context, R.color.status_danger))
                holder.imgStatusIcon.setImageResource(android.R.drawable.ic_delete)
                holder.imgStatusIcon.imageTintList = android.content.res.ColorStateList.valueOf(UiColors.resolve(holder.itemView.context, R.color.status_danger))
            }
            else -> {
                holder.tvStatus.text = statusVal
                holder.tvStatus.setTextColor(UiColors.resolve(holder.itemView.context, R.color.text_secondary))
                holder.imgStatusIcon.setImageResource(android.R.drawable.checkbox_off_background)
                holder.imgStatusIcon.imageTintList = android.content.res.ColorStateList.valueOf(UiColors.resolve(holder.itemView.context, R.color.text_secondary))
            }
        }
    }

    override fun getItemCount() = list.size
}
