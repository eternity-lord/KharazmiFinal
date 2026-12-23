package com.example.kharazmiadmin

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.*
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import com.google.android.material.card.MaterialCardView
import com.google.android.material.textfield.TextInputEditText
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import retrofit2.HttpException
import retrofit2.http.*

// API Models for CRM
data class LeadCreateRequest(
    val name: String,
    val mobile: String,
    val interested_course: String,
    val source: String = "Web",
    val notes: String? = null,
    val next_follow_up: String? = null,
    val branch_id: Int? = null
)

data class LeadResponseModel(
    val id: Int,
    val name: String,
    val mobile: String,
    val interested_course: String,
    val source: String,
    val status: String,
    val notes: String? = null,
    val next_follow_up: String? = null,
    val created_at: String
)

data class LeadNoteRequest(
    val notes: String,
    val next_follow_up: String? = null,
    val status: String? = null
)


private val leadFilters = listOf(null, "NEW", "CONTACTED", "CONSULTATION", "WAITING", "REGISTERED", "LOST")
private fun leadLabel(status: String?): Int = when (status) {
    null -> R.string.redesign_crm_all
    "NEW" -> R.string.redesign_crm_new
    "CONTACTED" -> R.string.redesign_crm_contacted
    "CONSULTATION" -> R.string.redesign_crm_consultation
    "WAITING" -> R.string.redesign_crm_waiting
    "LOST" -> R.string.redesign_crm_lost
    "REGISTERED" -> R.string.redesign_crm_registered
    else -> R.string.redesign_crm_other
}

class CrmLeadsActivity : BaseActivity() {
    private lateinit var flipper: ViewFlipper
    private lateinit var rows: RecyclerView
    private lateinit var state: PeopleLoadState
    private lateinit var api: CrmNetworkApi
    private lateinit var add: Button
    private lateinit var filter: Button
    private lateinit var notes: TextInputEditText
    private lateinit var follow: TextInputEditText
    private lateinit var save: Button
    private lateinit var convert: Button
    private lateinit var back: Button
    private var leads: List<LeadResponseModel>? = null
    private var selection: LeadResponseModel? = null
    private var filterIndex = 0
    private var busy = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_crm_leads)
        filterIndex = (savedInstanceState?.getInt("lead_filter") ?: 0).coerceIn(leadFilters.indices)
        flipper = findViewById(R.id.crmFlipper)
        rows = findViewById(R.id.rvLeads)
        rows.layoutManager = LinearLayoutManager(this)
        state = PeopleLoadState(this) { loadLeads() }
        api = RetrofitClient.getInstance(this).create(CrmNetworkApi::class.java)
        add = findViewById(R.id.btnSubmitLead)
        filter = findViewById(R.id.btnCrmFilter)
        notes = findViewById(R.id.etLeadNotesInput)
        follow = findViewById(R.id.etLeadNextFollowUp)
        save = findViewById(R.id.btnSaveLeadNotes)
        convert = findViewById(R.id.btnConvertLead)
        back = findViewById(R.id.btnBackLeadsList)
        add.setOnClickListener { showAddDialog() }
        filter.setOnClickListener { showFilter() }
        back.setOnClickListener { if (!busy) closeDetails() }
        save.setOnClickListener { reviewFollowUp() }
        convert.setOnClickListener { reviewConversion() }
        loadLeads()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putInt("lead_filter", filterIndex)
        super.onSaveInstanceState(outState)
    }

    private fun showAddDialog() {
        if (busy) return
        val view = layoutInflater.inflate(R.layout.dialog_crm_lead, null)
        val name = view.findViewById<TextInputEditText>(R.id.etLeadName)
        val mobile = view.findViewById<TextInputEditText>(R.id.etLeadMobile)
        val course = view.findViewById<TextInputEditText>(R.id.etLeadCourse)
        val dialog = redesignAlertDialog(this).setTitle(R.string.redesign_crm_add).setView(view)
            .setNegativeButton(R.string.common_cancel, null).setPositiveButton(R.string.action_save, null).create()
        dialog.setOnShowListener {
            dialog.getButton(android.content.DialogInterface.BUTTON_POSITIVE).setOnClickListener {
                val nameValue = name.text.toString().trim()
                val phone = InputValidation.normalizeDigits(mobile.text.toString())
                val courseValue = course.text.toString().trim()
                when {
                    nameValue.isEmpty() -> name.error = getString(R.string.crm_fill)
                    !phone.matches(Regex("0?9[0-9]{9}")) -> mobile.error = getString(R.string.portal_mobile_invalid)
                    courseValue.isEmpty() -> course.error = getString(R.string.crm_fill)
                    else -> {
                        val branch = getSharedPreferences("UserCreds", Context.MODE_PRIVATE).getInt("USER_BRANCH_ID", 1)
                        val req = LeadCreateRequest(nameValue, phone, courseValue, branch_id = branch)
                        dialog.dismiss()
                        runWork(R.string.redesign_crm_unknown, canRetry = true) { api.createLead(req); refresh() }
                    }
                }
            }
        }
        dialog.show()
    }

    private fun showFilter() {
        redesignAlertDialog(this).setTitle(R.string.redesign_crm_filter)
            .setSingleChoiceItems(leadFilters.map { getString(leadLabel(it)) }.toTypedArray(), filterIndex) { dialog, which ->
                filterIndex = which
                dialog.dismiss()
                renderList()
            }.setNegativeButton(R.string.btn_dismiss, null).show()
    }

    private fun loadLeads() = runWork(R.string.crm_leads_error, canRetry = true) { refresh() }

    private suspend fun refresh() {
        leads = api.getLeadsList()
        renderList()
    }

    private fun renderList() {
        val code = leadFilters[filterIndex]
        filter.text = getString(R.string.redesign_crm_filter_selected, getString(leadLabel(code)))
        val source = leads ?: return
        val visible = source.filter { code == null || code == it.status }
        findViewById<TextView>(R.id.tvCrmListCount).apply {
            text = getString(R.string.rebuild_crm_list_count, visible.size, source.size)
            visibility = View.VISIBLE
        }
        rows.adapter = LeadsAdapter(visible) { if (!busy) showLeadDetails(it) }
        if (visible.isEmpty()) state.show(if (source.isEmpty()) R.string.crm_lead_empty else R.string.redesign_crm_filter_empty, canRetry = false)
        else state.ready()
    }

    private fun showLeadDetails(lead: LeadResponseModel) {
        state.ready()
        selection = lead
        flipper.displayedChild = 1
        findViewById<TextView>(R.id.tvLeadDetailName).text = getString(R.string.crm_det_name, lead.name)
        findViewById<TextView>(R.id.tvLeadDetailMobile).text = getString(R.string.crm_det_mobile, lead.mobile)
        findViewById<TextView>(R.id.tvLeadDetailCourse).text = getString(R.string.crm_det_course, lead.interested_course)
        findViewById<TextView>(R.id.tvLeadDetailStatus).text = getString(R.string.crm_det_status, getString(leadLabel(lead.status)))
        notes.setText(lead.notes.orEmpty())
        follow.setText(lead.next_follow_up.orEmpty())
        findViewById<View>(R.id.crmConversionCard).visibility = if (lead.status == "REGISTERED") View.GONE else View.VISIBLE
    }

    private fun closeDetails() {
        selection = null
        flipper.displayedChild = 0
        renderList()
    }

    private fun reviewFollowUp() {
        val lead = selection ?: return
        val details = notes.text.toString().trim()
        val date = InputValidation.normalizeDigits(follow.text.toString())
        if (details.isBlank()) { notes.error = getString(R.string.crm_note_empty); return }
        if (date.isNotBlank() && JalaliUtils.parseProjectDate(date) == null) {
            follow.error = getString(R.string.redesign_hw_date_invalid); return
        }
        val status = if (lead.status == "NEW") "CONTACTED" else null
        val request = LeadNoteRequest(details, date.ifBlank { null }, status)
        val actualNext = request.next_follow_up ?: lead.next_follow_up ?: getString(R.string.crm_unset)
        val effect = status?.let { "\n\n" + getString(R.string.rebuild_crm_note_effect, getString(leadLabel(it))) }.orEmpty()
        redesignAlertDialog(this).setTitle(R.string.redesign_crm_review_follow)
            .setMessage(getString(R.string.redesign_crm_follow_snapshot, lead.name, actualNext, request.notes, lead.mobile) + effect)
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(R.string.action_save) { _, _ ->
                if (selection?.id == lead.id) runWork(R.string.crm_note_error) {
                    api.addNotes(lead.id, request)
                    closeDetails()
                    refresh()
                }
            }.show()
    }

    private fun reviewConversion() {
        val lead = selection?.takeUnless { it.status == "REGISTERED" } ?: return
        redesignAlertDialog(this).setTitle(R.string.crm_conv_title)
            .setMessage(getString(R.string.redesign_crm_convert_scope, lead.name, lead.mobile, lead.interested_course))
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(R.string.crm_conv_yes) { _, _ ->
                if (selection?.id == lead.id) runWork(R.string.redesign_crm_unknown, canRetry = true) {
                    api.convertLead(lead.id)
                    CacheManager.clearByPrefix(this, "person_list_STUDENT")
                    closeDetails()
                    refresh()
                }
            }.show()
    }

    private fun runWork(error: Int, canRetry: Boolean = false, action: suspend () -> Unit) {
        if (busy) return
        busy = true
        val controls = listOf(add, filter, save, convert, back, notes, follow)
        controls.forEach { it.isEnabled = false }
        state.loading()
        lifecycleScope.launch {
            try {
                action()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                state.show(error, canRetry)
            } finally {
                busy = false
                controls.forEach { it.isEnabled = true }
            }
        }
    }
}

class LeadsAdapter(
    private val list: List<LeadResponseModel>,
    private val onClick: (LeadResponseModel) -> Unit
) : RecyclerView.Adapter<LeadsAdapter.VH>() {

    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val name: TextView = v.findViewById(R.id.tvLeadName)
        val course: TextView = v.findViewById(R.id.tvLeadCourse)
        val followUp: TextView = v.findViewById(R.id.tvLeadFollowUp)
        val status: TextView = v.findViewById(R.id.tvLeadStatus)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
        val v = LayoutInflater.from(parent.context).inflate(R.layout.item_lead, parent, false)
        return VH(v)
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = list[position]
        holder.name.text = holder.itemView.context.getString(R.string.common_person_row, item.name)
        holder.course.text = holder.itemView.context.getString(R.string.crm_row_course, item.interested_course)
        holder.followUp.text = holder.itemView.context.getString(R.string.crm_row_follow, item.next_follow_up ?: holder.itemView.context.getString(R.string.crm_unset))
        holder.status.setText(leadLabel(item.status))
        
        holder.itemView.setOnClickListener { onClick(item) }
    }

    override fun getItemCount() = list.size
}
