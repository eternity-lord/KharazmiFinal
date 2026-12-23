package com.example.kharazmiadmin

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import android.widget.Toast
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path

// گروه‌های فیلتر اعلان — منطبق با typeهای واقعیِ تولیدشده در سرور
// (installment/payment = مالی، attendance = حضور و غیاب، بقیه ⇒ «سیستمی و کلاس»)
private val MONEY_TYPES = setOf("installment", "payment")
private val ATTENDANCE_TYPES = setOf("attendance", "missed_session_request", "missed_session_result")

// API Models for Notification Center
// FIX(admin-notifications): این ستون‌ها در دیتابیس nullable هستند (رکوردهای legacy) و سرور
// می‌تواند null برگرداند؛ با نوع non-null، Gson مقدار null را روی فیلد Kotlin می‌گذاشت و
// اولین استفاده (bind در adapter یا دیالوگ جزئیات) با NPE کرش می‌کرد.
data class NotificationItem(
    val id: Int,
    val type: String? = null,
    val title: String? = null,
    val body: String? = null,
    val is_read: Boolean? = null,
    val created_at: String? = null,
    val request_id: Int? = null
)

// FIX(admin-notifications): پاسخ endpoint شمارش خوانده‌نشده‌ها (GET /notifications/unread_count)
data class UnreadCountResponse(
    val unread: Int? = null,
    val total: Int? = null
)


class NotificationCenterActivity : BaseActivity() {
    private lateinit var rv: RecyclerView
    private lateinit var markAll: MaterialButton
    private lateinit var filter: MaterialButton
    private lateinit var count: TextView
    private lateinit var state: PeopleLoadState
    private lateinit var api: NotificationCenterApi
    private var items: List<NotificationItem>? = null
    private var unread: Int? = null
    private var busy = false
    private var selectedFilter = 0
    private val filters = listOf(R.string.notif_f_all, R.string.notif_f_att, R.string.notif_f_money,
        R.string.notif_f_sys, R.string.redesign_notif_unread)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_notification_list)
        selectedFilter = (savedInstanceState?.getInt("notification_filter") ?: 0).coerceIn(filters.indices)
        state = PeopleLoadState(this) { loadNotifications() }
        api = RetrofitClient.getInstance(this).create(NotificationCenterApi::class.java)
        rv = findViewById(R.id.rvNotifications)
        rv.layoutManager = LinearLayoutManager(this)
        markAll = findViewById(R.id.btnMarkAllRead)
        filter = findViewById(R.id.btnFilterNotifs)
        count = findViewById(R.id.tvUnreadCount)
        filter.setOnClickListener { showFilterDialog() }
        markAll.setOnClickListener {
            if (busy || items == null) return@setOnClickListener
            redesignAlertDialog(this)
                .setTitle(R.string.notif_readall_title)
                .setMessage(R.string.redesign_notif_all_scope)
                .setPositiveButton(R.string.redesign_notif_mark_all) { _, _ -> updateRead(null) }
                .setNegativeButton(R.string.common_cancel, null).show()
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putInt("notification_filter", selectedFilter)
        super.onSaveInstanceState(outState)
    }

    override fun onResume() {
        super.onResume()
        loadNotifications()
    }

    private fun loadNotifications() = runWork(R.string.notif_list_error) { refresh() }

    private suspend fun refresh() {
        val list = api.getNotifications()
        unread = try {
            api.getUnreadCount().unread
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (_: Exception) {
            null
        }
        items = list
        render()
    }

    private fun runWork(error: Int, action: suspend () -> Unit) {
        if (busy) return
        busy = true
        markAll.isEnabled = false
        filter.isEnabled = false
        state.loading()
        lifecycleScope.launch {
            try {
                action()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                state.failed(error)
            } finally {
                busy = false
                markAll.isEnabled = unread?.let { it > 0 } ?: items.orEmpty().any { it.is_read != true }
                filter.isEnabled = items != null
            }
        }
    }

    private fun updateRead(id: Int?) = runWork(R.string.notif_status_error) {
        if (id == null) api.markAllRead() else api.markRead(id)
        items = items?.map { if (id == null || it.id == id) it.copy(is_read = true) else it }
        unread = if (id == null) 0 else null
        render()
        // A failed readback must never trigger another write.
        try {
            refresh()
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (_: Exception) {
            state.failed(R.string.notif_list_error)
        }
    }

    private fun render() {
        val source = items ?: return
        count.text = unread?.let { getString(R.string.redesign_notif_count, it) }
            ?: getString(R.string.redesign_notif_count_unknown)
        count.visibility = View.VISIBLE
        filter.text = getString(R.string.notif_filter_on, getString(filters[selectedFilter]))
        val rows = source.filter { item ->
            when (selectedFilter) {
                1 -> item.type?.lowercase() in ATTENDANCE_TYPES
                2 -> item.type?.lowercase() in MONEY_TYPES
                3 -> item.type?.lowercase() !in MONEY_TYPES && item.type?.lowercase() !in ATTENDANCE_TYPES
                4 -> item.is_read != true
                else -> true
            }
        }
        rv.adapter = NotificationAdapter(rows) { if (!busy) showNotificationDetailDialog(it) }
        if (rows.isNotEmpty()) state.ready()
        else state.show(if (source.isEmpty()) R.string.notif_empty else R.string.notif_empty_filter, canRetry = false)
    }

    private fun showNotificationDetailDialog(item: NotificationItem) {
        if (item.type == "missed_session_request" && item.request_id != null) {
            MissedSessionDialogs(this).review(item.request_id) {
                lifecycleScope.launch {
                    try { api.markRead(item.id) } catch (e: kotlinx.coroutines.CancellationException) { throw e }
                    catch (_: Exception) { /* The decision is already saved on the server. */ }
                    loadNotifications()
                }
            }
            return
        }
        val dialog = redesignAlertDialog(this)
            .setTitle(item.title?.takeIf { it.isNotBlank() } ?: getString(R.string.notif_untitled))
            .setMessage(listOf(getString(notificationReadLabel(item.is_read)), item.created_at.orEmpty(), item.body.orEmpty())
                .filter { it.isNotBlank() }.joinToString("\n\n"))
            .setPositiveButton(R.string.btn_dismiss, null)
        if (item.is_read != true) dialog.setNeutralButton(R.string.redesign_notif_mark_read) { _, _ -> updateRead(item.id) }
        dialog.show()
    }

    private fun showFilterDialog() {
        redesignAlertDialog(this)
            .setTitle(R.string.notif_filter_title)
            .setSingleChoiceItems(filters.map { getString(it) }.toTypedArray(), selectedFilter) { dialog, which ->
                selectedFilter = which
                dialog.dismiss()
                render()
            }.setNegativeButton(R.string.btn_dismiss, null).show()
    }
}

private fun notificationReadLabel(read: Boolean?): Int =
    if (read == true) R.string.redesign_notif_read else R.string.redesign_notif_unread

class NotificationAdapter(
    private val list: List<NotificationItem>,
    private val onClick: (NotificationItem) -> Unit
) : RecyclerView.Adapter<NotificationAdapter.VH>() {

    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val title: TextView = v.findViewById(R.id.tvNotifTitle)
        val date: TextView = v.findViewById(R.id.tvNotifDate)
        val status: TextView = v.findViewById(R.id.tvNotifReadStatus)
        val body: TextView = v.findViewById(R.id.tvNotifBody)
        val unread: View = v.findViewById(R.id.vUnreadIndicator)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
        val v = LayoutInflater.from(parent.context).inflate(R.layout.item_notification, parent, false)
        return VH(v)
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = list[position]
        // FIX(admin-notifications): فیلدهای nullable با fallback امن (بدون NPE/متن null خالی)
        val ctx = holder.itemView.context
        holder.title.text = item.title?.takeIf { it.isNotBlank() } ?: ctx.getString(R.string.notif_untitled)
        holder.status.setText(notificationReadLabel(item.is_read))
        holder.date.text = item.created_at.orEmpty()
        holder.date.visibility = if (item.created_at.isNullOrBlank()) View.GONE else View.VISIBLE
        holder.body.text = item.body.orEmpty()
        holder.body.visibility = if (item.body.isNullOrBlank()) View.GONE else View.VISIBLE

        // کنترل دیداری نشانگر اعلان‌های خوانده نشده (is_read=NULL ⇒ خوانده‌نشده)
        if (item.is_read == true) {
            holder.unread.visibility = View.GONE
        } else {
            holder.unread.visibility = View.VISIBLE
        }

        holder.itemView.setOnClickListener { onClick(item) }
    }

    override fun getItemCount() = list.size
}
