package com.example.kharazmiadmin

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.TextView
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.textfield.TextInputEditText
import com.google.android.material.tabs.TabLayout
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch

// مدل‌ها
data class SmsLogItem(val target_group: String, val message_text: String, val sent_count: Int, val date: String)


private val phoneTargets = linkedMapOf("manual" to R.string.phone_sms_manual, "students" to R.string.redesign_sms_students,
    "parents" to R.string.phone_sms_parents, "teachers" to R.string.redesign_sms_teachers, "absences" to R.string.phone_sms_absences)

private val smsTargets = linkedMapOf("all_students" to R.string.redesign_sms_students,
    "all_teachers" to R.string.redesign_sms_teachers, "debtors" to R.string.redesign_sms_debtors)

class SmsActivity : BaseActivity() {
    private lateinit var api: SmsApi
    private lateinit var history: RecyclerView
    private lateinit var state: PeopleLoadState
    private lateinit var sendStatus: TextView
    private lateinit var target: Button
    private lateinit var message: TextInputEditText
    private lateinit var review: Button
    private var loadingContacts = false
    private var targetGroup: String? = null
    private lateinit var groups: Map<String, Int>
    private lateinit var phone: TextInputEditText
    private lateinit var search: TextInputEditText
    private lateinit var date: TextInputEditText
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
        phone = findViewById(R.id.etPhoneSmsNumber)
        search = findViewById(R.id.etPhoneSmsSearch)
        date = findViewById(R.id.etPhoneSmsDate)
        val role = getSharedPreferences("UserCreds", MODE_PRIVATE).getString("USER_SUB_ROLE", "")
        groups = when (role) {
            "teacher" -> phoneTargets.filterKeys { it != "teachers" && it != "manual" }
            "admin" -> phoneTargets
            "secretary" -> emptyMap()
            else -> { finish(); return }
        }
        if (role == "teacher") tabs.removeTabAt(1)
        if (role == "secretary") tabs.removeTabAt(0)
        targetGroup = savedInstanceState?.getString("sms_target_group")?.takeIf { it in groups }
            ?: groups.keys.firstOrNull()
        target.setOnClickListener { chooseGroup() }
        renderGroup()
        tabs.addOnTabSelectedListener(object : TabLayout.OnTabSelectedListener {
            override fun onTabSelected(tab: TabLayout.Tab?) { showTab(if (role == "secretary") 1 else tab?.position ?: 0) }
            override fun onTabUnselected(tab: TabLayout.Tab?) = Unit
            override fun onTabReselected(tab: TabLayout.Tab?) { if (role == "secretary" || tab?.position == 1) fetchHistory() }
        })
        val tab = (savedInstanceState?.getInt("sms_tab") ?: 0).coerceIn(0, tabs.tabCount - 1)
        tabs.getTabAt(tab)?.select()
        showTab(if (role == "secretary") 1 else tab)
        review.setOnClickListener { reviewSms() }
        findViewById<View>(R.id.btnSmsRefreshHistory).setOnClickListener { fetchHistory() }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putString("sms_target_group", targetGroup)
        outState.putInt("sms_tab", findViewById<TabLayout>(R.id.tabLayoutSms).selectedTabPosition)
        super.onSaveInstanceState(outState)
    }

    override fun onRestoreInstanceState(savedInstanceState: Bundle) {
        super.onRestoreInstanceState(savedInstanceState)
        renderGroup()
    }

    private fun selectedGroup() = targetGroup?.takeIf { it in groups }

    private fun chooseGroup() {
        if (loadingContacts || groups.isEmpty()) return
        val options = groups.entries.toList()
        redesignAlertDialog(this)
            .setTitle(R.string.redesign_sms_choose_group)
            .setSingleChoiceItems(options.map { getString(it.value) }.toTypedArray(),
                options.indexOfFirst { it.key == targetGroup }) { dialog, which ->
                targetGroup = options[which].key
                dialog.dismiss()
                renderGroup()
            }
            .setNegativeButton(R.string.common_cancel, null)
            .show()
    }

    private fun renderGroup() {
        val group = selectedGroup()
        target.setText(group?.let(groups::get) ?: R.string.redesign_sms_choose_group)
        findViewById<View>(R.id.tilPhoneSmsNumber).visibility = if (group == "manual") View.VISIBLE else View.GONE
        findViewById<View>(R.id.tilPhoneSmsSearch).visibility = if (group != "manual") View.VISIBLE else View.GONE
        findViewById<View>(R.id.tilPhoneSmsDate).visibility = if (group == "absences") View.VISIBLE else View.GONE
        findViewById<View>(R.id.tilPhoneSmsBody).visibility = if (group != "absences") View.VISIBLE else View.GONE
    }

    private fun showTab(tab: Int) {
        findViewById<View>(R.id.llSendSmsContainer).visibility = if (tab == 0) View.VISIBLE else View.GONE
        findViewById<View>(R.id.llHistorySmsContainer).visibility = if (tab == 1) View.VISIBLE else View.GONE
        if (tab == 1) fetchHistory() else { historyJob?.cancel(); state.ready() }
    }

    private fun reviewSms() {
        if (loadingContacts) return
        val group = selectedGroup() ?: run { target.error = getString(R.string.redesign_sms_choose_group); return }
        val text = message.text.toString().trim()
        if (group != "absences" && text.isEmpty()) { message.error = getString(R.string.sms_write_msg); return }
        sendStatus.visibility = View.GONE
        if (group == "manual") {
            val number = PhoneSmsDrafts.normalize(phone.text?.toString())
                ?: run { phone.error = getString(R.string.phone_sms_invalid); return }
            PhoneSmsDrafts.review(this, listOf(PhoneSmsDraft("manual", getString(R.string.phone_sms_manual), number, text)))
            return
        }
        val term = search.text.toString().trim().ifEmpty { null }
        val day = date.text.toString().trim().takeIf { group == "absences" && it.isNotEmpty() }
        if (day != null && JalaliUtils.parseProjectDate(day) == null) {
            date.error = getString(R.string.redesign_hw_date_invalid); return
        }
        loadingContacts = true
        val controls = listOf(target, message, review, phone, search, date)
        controls.forEach { it.isEnabled = false }
        sendStatus.visibility = View.VISIBLE
        sendStatus.setText(R.string.phone_sms_loading)
        lifecycleScope.launch {
            try {
                val token = SecureLoginStore.getToken(this@SmsActivity)
                val rows = api.phoneRecipients(group, term, day)
                if (token.isBlank() || token != SecureLoginStore.getToken(this@SmsActivity)) return@launch
                ensureActive()
                sendStatus.visibility = View.GONE
                if (findViewById<View>(R.id.llSendSmsContainer).visibility != View.VISIBLE) return@launch
                PhoneSmsDrafts.select(this@SmsActivity, rows.map { row ->
                    val body = if (group == "absences") getString(R.string.phone_sms_absence_body, row.name, row.detail.orEmpty()) else text
                    PhoneSmsDraft(row.key, row.name, row.phone, body, row.detail)
                })
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                sendStatus.text = StudentProfileErrors.extractServerDetail(error) ?: getString(R.string.phone_sms_contacts_error)
            } finally {
                loadingContacts = false
                controls.forEach { it.isEnabled = true }
            }
        }
    }

    private fun fetchHistory() {
        if (historyJob?.isActive == true) return
        historyJob?.cancel()
        state.loading()
        historyJob = lifecycleScope.launch {
            try {
                val list = api.getHistory()
                ensureActive()
                history.adapter = SmsAdapter(list)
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
