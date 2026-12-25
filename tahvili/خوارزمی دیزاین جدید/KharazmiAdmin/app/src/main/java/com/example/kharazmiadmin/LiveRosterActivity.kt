package com.example.kharazmiadmin

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import android.widget.Toast
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.DiffUtil
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.ListAdapter
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

// ==========================================
// 📇 صفحه‌ی «جزئیات زنده‌ی کلاس» برای ادمین/منشی
// لیست کامل دانش‌آموزان با وضعیت لحظه‌ای + دو آیکون تماس (خودش / والدین)
// Polling ساده با Handler؛ هر ۱۸ ثانیه. از داده‌ی شبکه‌ی لحظه‌ای استفاده می‌کند
// و از کش ذخیره نمی‌شود (چون داده زنده است).
// ==========================================

class LiveRosterActivity : BaseActivity() {

    private var liveSessionId: Int = -1
    private lateinit var api: LiveApi
    private lateinit var rv: RecyclerView
    private lateinit var tvClassInfo: TextView
    private lateinit var tvElapsed: TextView
    private lateinit var tvSummary: TextView
    private lateinit var tvEmpty: TextView
    private lateinit var adapter: LiveRosterAdapter
    private lateinit var stale: View
    private lateinit var refresh: View
    private var hasFreshResult = false

    private val handler = Handler(Looper.getMainLooper())
    // جلوگیری از انباشته‌شدن درخواست‌های هم‌زمان
    private val pollInFlight = java.util.concurrent.atomic.AtomicBoolean(false)
    private val pollRunnable = object : Runnable {
        override fun run() {
            if (!pollInFlight.get()) {
                fetchRoster()
            }
            handler.postDelayed(this, 18000) // 18 ثانیه
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_live_roster)

        liveSessionId = intent.getIntExtra("LIVE_SESSION_ID", -1)
        val classTitle = intent.getStringExtra("CLASS_TITLE") ?: ""

        tvClassInfo = findViewById(R.id.tvRosterClassInfo)
        tvElapsed = findViewById(R.id.tvRosterElapsed)
        tvSummary = findViewById(R.id.tvRosterSummary)
        tvEmpty = findViewById(R.id.tvRosterEmpty)
        rv = findViewById(R.id.rvRoster)
        rv.layoutManager = LinearLayoutManager(this)
        rv.itemAnimator = null
        stale = findViewById(R.id.tvLiveRosterStale)
        refresh = findViewById(R.id.btnLiveRosterRefresh)
        refresh.setOnClickListener { fetchRoster() }
        adapter = LiveRosterAdapter()
        rv.adapter = adapter

        tvClassInfo.text = getString(R.string.lrost_class_row, classTitle)

        api = RetrofitClient.getInstance(this).create(LiveApi::class.java)

    }

    override fun onStop() {
        handler.removeCallbacks(pollRunnable)
        super.onStop()
    }

    override fun onStart() {
        super.onStart()
        handler.post(pollRunnable)
    }

    private fun fetchRoster() {
        if (liveSessionId <= 0) {
            tvEmpty.setText(R.string.redesign_live_roster_missing_session)
            return
        }
        if (!pollInFlight.compareAndSet(false, true)) return
        refresh.isEnabled = false
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val data = api.getLiveRoster(liveSessionId)
                withContext(Dispatchers.Main) {
                    hasFreshResult = true
                    stale.visibility = View.GONE
                    tvClassInfo.text = getString(R.string.lrost_class_full, data.classTitle, data.teacherName)
                    tvElapsed.text = when (data.status) {
                        null, "LIVE" -> getString(R.string.lrost_elapsed, data.elapsedMinutes)
                        "CANCELLED" -> getString(R.string.live_roster_cancelled)
                        "PENDING_TEACHER_SHARE" -> getString(R.string.live_roster_pending)
                        else -> getString(R.string.live_roster_closed)
                    }
                    tvSummary.text = getString(R.string.lrost_summary, data.present, data.absent, data.undetermined)
                    tvEmpty.setText(R.string.redesign_live_roster_empty)
                    tvEmpty.visibility = if (data.students.isEmpty()) View.VISIBLE else View.GONE
                    adapter.submitList(data.students)
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                withContext(Dispatchers.Main) {
                    stale.visibility = if (hasFreshResult) View.VISIBLE else View.GONE
                    tvEmpty.setText(R.string.lrost_live_error)
                    tvEmpty.visibility = if (!hasFreshResult || adapter.currentList.isEmpty()) View.VISIBLE else View.GONE
                }
            } finally {
                withContext(Dispatchers.Main) {
                    pollInFlight.set(false)
                    refresh.isEnabled = true
                }
            }
        }
    }
}

class LiveRosterAdapter : ListAdapter<LiveRosterStudent, LiveRosterAdapter.VH>(DIFF) {

    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val name: TextView = v.findViewById(R.id.tvRosterName)
        val status: TextView = v.findViewById(R.id.tvRosterStatus)
        val studentPhone: TextView = v.findViewById(R.id.tvRosterStudentPhone)
        val parentPhone: TextView = v.findViewById(R.id.tvRosterParentPhone)
        val contactActions: View = v.findViewById(R.id.liveRosterContactActions)
        val btnCallStudent: MaterialButton = v.findViewById(R.id.btnCallStudent)
        val btnCallParent: MaterialButton = v.findViewById(R.id.btnCallParent)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
        val v = LayoutInflater.from(parent.context).inflate(R.layout.item_live_roster, parent, false)
        return VH(v)
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = getItem(position)
        holder.name.text = item.studentName

        // رنگ وضعیت وضعیت‌ها (بدون تغییر پالت برند/وضعیتی)
        when (item.status) {
            "Present", "Late" -> {
                holder.status.text = if (item.status == "Late") holder.itemView.context.getString(R.string.lrost_late) else holder.itemView.context.getString(R.string.lrost_present)
                holder.status.setTextColor(UiColors.resolve(holder.itemView.context, R.color.status_success))
            }
            "Absent" -> {
                holder.status.text = if (item.excused) holder.itemView.context.getString(R.string.lrost_excused) else holder.itemView.context.getString(R.string.lrost_absent)
                holder.status.setTextColor(UiColors.resolve(holder.itemView.context, R.color.status_danger))
            }
            else -> {
                holder.status.text = holder.itemView.context.getString(R.string.lrost_unknown)
                holder.status.setTextColor(UiColors.resolve(holder.itemView.context, R.color.status_warning))
            }
        }

        val context = holder.itemView.context
        val hasStudentPhone = item.studentMobile.isNotBlank()
        val hasParentPhone = item.parentMobile.isNotBlank()
        holder.studentPhone.text = context.getString(R.string.lrost_st_phone, item.studentMobile)
        holder.parentPhone.text = context.getString(R.string.lrost_par_phone, item.parentMobile)
        holder.studentPhone.visibility = if (hasStudentPhone) View.VISIBLE else View.GONE
        holder.parentPhone.visibility = if (hasParentPhone) View.VISIBLE else View.GONE
        holder.btnCallStudent.visibility = if (hasStudentPhone) View.VISIBLE else View.GONE
        holder.btnCallParent.visibility = if (hasParentPhone) View.VISIBLE else View.GONE
        holder.contactActions.visibility = if (hasStudentPhone || hasParentPhone) View.VISIBLE else View.GONE

        holder.btnCallStudent.setOnClickListener {
            call(holder.itemView, item.studentMobile)
        }
        holder.btnCallParent.setOnClickListener {
            call(holder.itemView, item.parentMobile)
        }

        holder.itemView.setOnClickListener {
            val intent = Intent(holder.itemView.context, StudentProfileActivity::class.java)
            intent.putExtra("STUDENT_ID", item.studentId)
            holder.itemView.context.startActivity(intent)
        }
    }

    private companion object {
        val DIFF = object : DiffUtil.ItemCallback<LiveRosterStudent>() {
            override fun areItemsTheSame(old: LiveRosterStudent, new: LiveRosterStudent) = old.studentId == new.studentId
            override fun areContentsTheSame(old: LiveRosterStudent, new: LiveRosterStudent) = old == new
        }
    }

    private fun call(view: View, phone: String) {
        if (phone.isNotEmpty()) {
            val intent = Intent(Intent.ACTION_DIAL, Uri.parse("tel:$phone"))
            view.context.startActivity(intent)
        } else {
            Toast.makeText(view.context, view.context.getString(R.string.lrost_no_phone), Toast.LENGTH_SHORT).show()
        }
    }
}
