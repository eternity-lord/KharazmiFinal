package com.example.kharazmiadmin

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.ArrayAdapter
import android.widget.AutoCompleteTextView
import android.widget.Button
import android.widget.TextView
import android.widget.Toast
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.textfield.TextInputEditText
import com.google.android.material.tabs.TabLayout
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.ensureActive
import retrofit2.HttpException
import kotlinx.coroutines.launch
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST

// مدل‌ها
data class SmsRequest(val target_group: String, val message_text: String)
data class SmsResponse(val message: String, val count: Int)
data class SmsLogItem(val target_group: String, val message_text: String, val sent_count: Int, val date: String)


private val smsTargets = linkedMapOf("all_students" to R.string.redesign_sms_students,
    "all_teachers" to R.string.redesign_sms_teachers, "debtors" to R.string.redesign_sms_debtors)

class SmsActivity : BaseActivity() {
    private lateinit var api: SmsApi
    private lateinit var history: RecyclerView
    private lateinit var state: PeopleLoadState
    private lateinit var sendStatus: TextView
    private lateinit var target: AutoCompleteTextView
    private lateinit var message: TextInputEditText
    private lateinit var review: Button
    private var sending = false
    private var sendUncertain = false
    private var historyVerifiedAfterError = false
    private var historyJob: Job? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_sms)
        api = RetrofitClient.getInstance(this).create(SmsApi::class.java)
        history = findViewById(R.id.rvSmsHistory)
        history.layoutManager = LinearLayoutManager(this)
        state = PeopleLoadState(this) { fetchHistory() }
        sendStatus = findViewById(R.id.tvSmsSendStatus)
        target = findViewById(R.id.acTarget)
        message = findViewById(R.id.etMessage)
        review = findViewById(R.id.btnSendSms)
        val tabs = findViewById<TabLayout>(R.id.tabLayoutSms)
        target.setAdapter(ArrayAdapter(this, android.R.layout.simple_dropdown_item_1line, smsTargets.values.map { getString(it) }))
        sendUncertain = savedInstanceState?.getBoolean("sms_unconfirmed") == true
        if (sendUncertain) showSendStatus(R.string.redesign_sms_unknown)
        tabs.addOnTabSelectedListener(object : TabLayout.OnTabSelectedListener {
            override fun onTabSelected(tab: TabLayout.Tab?) { showTab(tab?.position ?: 0) }
            override fun onTabUnselected(tab: TabLayout.Tab?) = Unit
            override fun onTabReselected(tab: TabLayout.Tab?) { if (tab?.position == 1) fetchHistory() }
        })
        val tab = savedInstanceState?.getInt("sms_tab") ?: 0
        tabs.getTabAt(tab)?.select()
        showTab(tab)
        review.setOnClickListener { reviewSms() }
        findViewById<View>(R.id.btnSmsRefreshHistory).setOnClickListener { fetchHistory() }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putBoolean("sms_unconfirmed", sending || sendUncertain)
        outState.putInt("sms_tab", findViewById<TabLayout>(R.id.tabLayoutSms).selectedTabPosition)
        super.onSaveInstanceState(outState)
    }

    private fun showTab(tab: Int) {
        findViewById<View>(R.id.llSendSmsContainer).visibility = if (tab == 0) View.VISIBLE else View.GONE
        findViewById<View>(R.id.llHistorySmsContainer).visibility = if (tab == 1) View.VISIBLE else View.GONE
        if (tab == 1) fetchHistory() else { historyJob?.cancel(); state.ready() }
    }

    private fun reviewSms() {
        if (sending) return
        if (sendUncertain && !historyVerifiedAfterError) { showSendStatus(R.string.redesign_sms_unknown); return }
        val group = smsTargets.entries.firstOrNull { getString(it.value) == target.text.toString() }
        if (group == null) { target.error = getString(R.string.redesign_sms_choose_group); return }
        val text = message.text.toString().trim()
        if (text.isEmpty()) { message.error = getString(R.string.sms_write_msg); message.requestFocus(); return }
        val request = SmsRequest(group.key, text)
        val scope = getString(R.string.redesign_sms_review_body, getString(group.value), request.message_text)
        redesignAlertDialog(this)
            .setTitle(R.string.redesign_sms_review)
            .setMessage(scope + "\n\n" + getString(R.string.redesign_sms_simulation))
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(R.string.redesign_sms_confirm) { _, _ -> sendSms(request) }.show()
    }

    private fun sendSms(request: SmsRequest) {
        if (sending) return
        sending = true
        listOf(target, message, review).forEach { it.isEnabled = false }
        showSendStatus(R.string.redesign_sms_sending)
        lifecycleScope.launch {
            try {
                val result = api.sendSms(request)
                sendUncertain = false
                message.text?.clear()
                showSendStatus(getString(R.string.redesign_sms_registered, result.count))
                if (findViewById<TabLayout>(R.id.tabLayoutSms).selectedTabPosition == 1) fetchHistory(force = true)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                val code = (error as? HttpException)?.code()
                sendUncertain = code !in listOf(400, 401, 403, 422)
                historyVerifiedAfterError = false
                showSendStatus(if (sendUncertain) R.string.redesign_sms_unknown else R.string.redesign_sms_rejected)
            } finally {
                sending = false
                listOf(target, message, review).forEach { it.isEnabled = true }
            }
        }
    }

    private fun showSendStatus(message: Int) = showSendStatus(getString(message))

    private fun showSendStatus(message: CharSequence) {
        sendStatus.text = message
        sendStatus.visibility = View.VISIBLE
    }

    private fun fetchHistory(force: Boolean = false) {
        if (!force && historyJob?.isActive == true) return
        historyJob?.cancel()
        state.loading()
        historyJob = lifecycleScope.launch {
            try {
                val list = api.getHistory()
                ensureActive()
                history.adapter = SmsAdapter(list)
                if (sendUncertain) historyVerifiedAfterError = true
                if (list.isEmpty()) state.show(R.string.redesign_sms_empty, canRetry = false) else state.ready()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                ensureActive()
                state.failed(R.string.redesign_sms_history_error)
            }
        }
    }
}

class SmsAdapter(private val list: List<SmsLogItem>) : RecyclerView.Adapter<SmsAdapter.VH>() {
    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val target: TextView = v.findViewById(R.id.tvTarget)
        val msg: TextView = v.findViewById(R.id.tvMsg)
        val date: TextView = v.findViewById(R.id.tvDate)
        val count: TextView = v.findViewById(R.id.tvCount)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
        val v = LayoutInflater.from(parent.context).inflate(R.layout.item_sms, parent, false)
        return VH(v)
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = list[position]
        // تبدیل کد به فارسی برای نمایش
        val targetFa = holder.itemView.context.getString(smsTargets[item.target_group] ?: R.string.redesign_sms_group_unknown)
        holder.target.text = holder.itemView.context.getString(R.string.sms_to_row, targetFa)
        holder.msg.text = item.message_text
        holder.date.text = item.date.takeIf { it.isNotBlank() }?.let {
            holder.itemView.context.getString(R.string.redesign_portal_date, it)
        }.orEmpty()
        holder.date.visibility = if (item.date.isBlank()) View.GONE else View.VISIBLE
        holder.count.text = holder.itemView.context.getString(R.string.redesign_sms_history_count, item.sent_count)
    }

    override fun getItemCount() = list.size
}
