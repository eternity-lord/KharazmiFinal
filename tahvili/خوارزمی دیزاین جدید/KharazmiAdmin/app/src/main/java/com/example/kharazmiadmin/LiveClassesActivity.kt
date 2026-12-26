package com.example.kharazmiadmin

import android.content.Intent
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.DiffUtil
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.ListAdapter
import androidx.recyclerview.widget.RecyclerView
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

// ==========================================
// 📡 صفحه‌ی «کلاس‌های در حال برگزاری» (ادمین/منشی)
// Polling ساده با Handler؛ هر ۱۵ ثانیه. هیچ کش‌هایی روی این صفحه استفاده نمی‌شود
// چون داده لحظه‌ای است (بخش ۴ هماهنگی).
// ==========================================

class LiveClassesActivity : BaseActivity() {

    private lateinit var api: LiveApi
    private lateinit var rv: RecyclerView
    private lateinit var tvEmpty: TextView
    private lateinit var adapter: LiveClassesAdapter
    private lateinit var stale: View
    private lateinit var refresh: View
    private var hasFreshResult = false

    private val handler = Handler(Looper.getMainLooper())
    // جلوگیری از انباشته‌شدن درخواست‌های هم‌زمان (اگر درخواستی هنوز باز باشد، تیک بعدی رد می‌شود)
    private val pollInFlight = java.util.concurrent.atomic.AtomicBoolean(false)
    private val pollRunnable = object : Runnable {
        override fun run() {
            if (!pollInFlight.get()) {
                fetchLiveSessions()
            }
            handler.postDelayed(this, 15000) // 15 ثانیه
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_live_classes)

        rv = findViewById(R.id.rvLiveClasses)
        tvEmpty = findViewById(R.id.tvLiveEmpty)
        rv.layoutManager = LinearLayoutManager(this)
        rv.itemAnimator = null // Polling must not animate the list on every status correction.
        stale = findViewById(R.id.tvLiveClassesStale)
        refresh = findViewById(R.id.btnLiveClassesRefresh)
        refresh.setOnClickListener { fetchLiveSessions() }
        adapter = LiveClassesAdapter { item ->
            val intent = Intent(this, LiveRosterActivity::class.java)
            intent.putExtra("LIVE_SESSION_ID", item.liveSessionId)
            intent.putExtra("CLASS_TITLE", item.classTitle)
            startActivity(intent)
        }
        rv.adapter = adapter

        api = RetrofitClient.getInstance(this).create(LiveApi::class.java)

    }

    override fun onStop() {
        handler.removeCallbacks(pollRunnable)
        super.onStop()
    }

    override fun onStart() {
        super.onStart()
        // رفرش سریع هنگام بازگشت
        handler.post(pollRunnable)
    }

    private fun fetchLiveSessions() {
        if (!pollInFlight.compareAndSet(false, true)) return
        refresh.isEnabled = false
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val list = api.getLiveSessions()
                withContext(Dispatchers.Main) {
                    hasFreshResult = true
                    stale.visibility = View.GONE
                    tvEmpty.setText(R.string.redesign_live_classes_empty)
                    tvEmpty.visibility = if (list.isEmpty()) View.VISIBLE else View.GONE
                    adapter.submitList(list)

                    // تعداد زنده به عنوان عنوان
                    findViewById<TextView>(R.id.tvLiveClassesTitle).text =
                        getString(R.string.lclss_title_count, list.size)
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                withContext(Dispatchers.Main) {
                    stale.visibility = if (hasFreshResult) View.VISIBLE else View.GONE
                    tvEmpty.setText(R.string.lclss_poll_error)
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

class LiveClassesAdapter(
    private val onClick: (LiveSessionItem) -> Unit
) : ListAdapter<LiveSessionItem, LiveClassesAdapter.VH>(DIFF) {

    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val title: TextView = v.findViewById(R.id.tvLiveClassTitle)
        val teacher: TextView = v.findViewById(R.id.tvLiveTeacher)
        val elapsed: TextView = v.findViewById(R.id.tvLiveElapsed)
        val present: TextView = v.findViewById(R.id.tvLivePresent)
        val absent: TextView = v.findViewById(R.id.tvLiveAbsent)
        val undetermined: TextView = v.findViewById(R.id.tvLiveUndetermined)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
        val v = LayoutInflater.from(parent.context).inflate(R.layout.item_live_class, parent, false)
        return VH(v)
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = getItem(position)
        holder.title.text = holder.itemView.context.getString(R.string.lclss_class_row, item.classTitle, item.courseCode)
        holder.teacher.text = holder.itemView.context.getString(R.string.lclss_teacher_row, item.teacherName)
        holder.elapsed.text = holder.itemView.context.getString(R.string.lclss_elapsed, item.elapsedMinutes)
        holder.present.text = holder.itemView.context.getString(R.string.lclss_present, item.present)
        holder.absent.text = holder.itemView.context.getString(R.string.lclss_absent, item.absent)
        holder.undetermined.text = holder.itemView.context.getString(R.string.lclss_undet, item.undetermined)
        holder.itemView.setOnClickListener { onClick(item) }
    }

    private companion object {
        val DIFF = object : DiffUtil.ItemCallback<LiveSessionItem>() {
            override fun areItemsTheSame(old: LiveSessionItem, new: LiveSessionItem) = old.liveSessionId == new.liveSessionId
            override fun areContentsTheSame(old: LiveSessionItem, new: LiveSessionItem) = old == new
        }
    }
}
