package com.example.kharazmiadmin

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.CheckBox
import android.widget.ProgressBar
import android.widget.ScrollView
import android.widget.TextView
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import com.google.android.material.card.MaterialCardView
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import retrofit2.HttpException
import java.text.NumberFormat

class DunningActivity : BaseActivity() {

    private lateinit var rvDrafts: RecyclerView
    private lateinit var tvEmpty: TextView
    private lateinit var progress: ProgressBar
    private lateinit var btnSelectAll: MaterialButton
    private lateinit var btnDeselectAll: MaterialButton
    private lateinit var btnRefresh: MaterialButton
    private lateinit var btnBack: MaterialButton
    private lateinit var fabSend: MaterialButton
    private lateinit var tvSelection: TextView
    private var busy = false
    private var listReady = false
    private lateinit var tvTitle: TextView

    private lateinit var api: DunningApi
    private var drafts: List<DunningDraft> = emptyList()
    private val selectedIds = mutableSetOf<Int>()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_dunning)

        initViews()
        setupApi()
        setupListeners()
        loadDrafts()
    }

    private fun initViews() {
        rvDrafts = findViewById(R.id.rvDunningDrafts)
        tvEmpty = findViewById(R.id.tvDunningEmpty)
        progress = findViewById(R.id.progressDunning)
        btnSelectAll = findViewById(R.id.btnSelectAll)
        btnDeselectAll = findViewById(R.id.btnDeselectAll)
        btnRefresh = findViewById(R.id.btnDunningRefresh)
        btnBack = findViewById(R.id.btnDunningBack)
        fabSend = findViewById(R.id.fabSend)
        tvSelection = findViewById(R.id.tvDunningSelection)
        tvTitle = findViewById(R.id.tvDunningTitle)

        rvDrafts.layoutManager = LinearLayoutManager(this)
        tvTitle.text = getString(R.string.dunning_title)
    }

    private fun setupApi() {
        val retrofit = RetrofitClient.getInstance(this)
        api = retrofit.create(DunningApi::class.java)
    }

    private fun setupListeners() {
        btnSelectAll.setOnClickListener {
            selectedIds.clear()
            selectedIds.addAll(drafts.map { it.installmentId })
            rvDrafts.adapter?.notifyDataSetChanged()
            updateFabCount()
        }
        btnDeselectAll.setOnClickListener {
            selectedIds.clear()
            rvDrafts.adapter?.notifyDataSetChanged()
            updateFabCount()
        }
        btnRefresh.setOnClickListener { loadDrafts() }
        btnBack.setOnClickListener { finish() }

        fabSend.setOnClickListener { reviewSelected() }
    }

    private fun setStatus(message: CharSequence?) {
        tvEmpty.text = message
        tvEmpty.visibility = if (message.isNullOrBlank()) View.GONE else View.VISIBLE
    }

    private fun updateFabCount() {
        tvSelection.text = getString(R.string.redesign_dunning_selected_count, selectedIds.size, drafts.size)
        fabSend.isEnabled = listReady && !busy && selectedIds.isNotEmpty()
        btnSelectAll.isEnabled = listReady && !busy && selectedIds.size < drafts.size
        btnDeselectAll.isEnabled = listReady && !busy && selectedIds.isNotEmpty()
        btnRefresh.isEnabled = !busy
    }

    private fun setLoading(isLoading: Boolean) {
        busy = isLoading
        progress.visibility = if (isLoading) View.VISIBLE else View.GONE
        rvDrafts.adapter?.notifyDataSetChanged()
        updateFabCount()
    }

    private fun loadDrafts() {
        if (busy) return
        listReady = false
        selectedIds.clear()
        drafts = emptyList()
        rvDrafts.adapter = null
        setStatus(getString(R.string.dunning_loading))
        setLoading(true)
        lifecycleScope.launch {
            try {
                drafts = api.getDrafts()
                rvDrafts.adapter = DunningAdapter(drafts)
                listReady = true
                setStatus(if (drafts.isEmpty()) getString(R.string.dunning_empty) else null)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                setStatus(getString(errorResource(error, R.string.redesign_dunning_fetch_error)))
            } finally {
                setLoading(false)
            }
        }
    }

    private fun reviewSelected() {
        if (busy || !listReady) return
        val batch = drafts.filter { it.installmentId in selectedIds }
        if (batch.isEmpty()) return
        val message = batch.joinToString("\n\n") { draft ->
            getString(R.string.redesign_dunning_preview_row, draft.studentName, draft.parentMobile,
                draft.dueDate, draft.suggestedMessage, formatAmount(draft.amount))
        }
        redesignAlertDialog(this)
            .setTitle(getString(R.string.redesign_dunning_review_title, batch.size))
            .setMessage(getString(R.string.redesign_dunning_preview_note) + "\n\n" + message)
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(R.string.redesign_dunning_confirm) { _, _ -> sendSelected(batch.map { it.installmentId }) }
            .show()
    }

    private fun sendSelected(idsToSend: List<Int>) {
        if (busy || !listReady || idsToSend.isEmpty()) return
        setStatus(getString(R.string.dunning_sending))
        setLoading(true)
        lifecycleScope.launch {
            val feedback = try {
                val resp = api.sendBatch(DunningSendRequest(idsToSend))
                getString(R.string.redesign_dunning_result, resp.sentCount, resp.skippedCount)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                getString(errorResource(error, R.string.redesign_dunning_send_unknown))
            } finally {
                setLoading(false)
            }
            // Refresh before another selection; a timeout is not evidence nothing was recorded.
            findViewById<TextView>(R.id.tvDunningResult).apply {
                text = feedback
                visibility = View.VISIBLE
            }
            findViewById<ScrollView>(R.id.dunningControls).scrollTo(0, 0)
            loadDrafts()
        }
    }

    private fun formatAmount(amount: Long): String =
        getString(R.string.rebuild_dunning_amount, NumberFormat.getIntegerInstance().format(amount))

    private fun errorResource(error: Exception, fallback: Int): Int = when ((error as? HttpException)?.code()) {
        401 -> R.string.redesign_dunning_session
        403 -> R.string.redesign_dunning_role
        else -> fallback
    }

    inner class DunningAdapter(private val items: List<DunningDraft>) :
        RecyclerView.Adapter<DunningAdapter.VH>() {

        inner class VH(view: View) : RecyclerView.ViewHolder(view) {
            val card: MaterialCardView = view.findViewById(R.id.cardDunning)
            val cbSelect: CheckBox = view.findViewById(R.id.cbSelect)
            val tvStudentName: TextView = view.findViewById(R.id.tvStudentName)
            val tvAmount: TextView = view.findViewById(R.id.tvAmount)
            val tvCategory: TextView = view.findViewById(R.id.tvCategory)
            val tvDueDate: TextView = view.findViewById(R.id.tvDueDate)
            val tvParentMobile: TextView = view.findViewById(R.id.tvParentMobile)
            val tvSmsPreview: TextView = view.findViewById(R.id.tvSmsPreview)
        }

        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
            val v = LayoutInflater.from(parent.context).inflate(R.layout.item_dunning_draft, parent, false)
            return VH(v)
        }

        override fun getItemCount(): Int = items.size

        override fun onBindViewHolder(holder: VH, position: Int) {
            val item = items[position]
            holder.tvStudentName.text = item.studentName
            holder.tvAmount.text = formatAmount(item.amount)
            holder.tvDueDate.text = getString(R.string.redesign_dunning_due, item.dueDate)
            holder.tvParentMobile.text = getString(R.string.redesign_dunning_recipient, item.parentMobile)
            holder.tvSmsPreview.text = item.suggestedMessage

            // Category badge & colors
            val (label, bgColor, strokeColor) = when (item.category) {
                "upcoming" -> Triple(
                    getString(R.string.dunning_filter_upcoming),
                    UiColors.resolve(holder.itemView.context, R.color.status_info_deep),
                    UiColors.resolve(holder.itemView.context, R.color.status_info)
                )
                "overdue" -> Triple(
                    getString(R.string.dunning_filter_overdue),
                    UiColors.resolve(holder.itemView.context, R.color.status_warning_deep),
                    UiColors.resolve(holder.itemView.context, R.color.status_warning)
                )
                "critical" -> Triple(
                    getString(R.string.dunning_filter_critical),
                    UiColors.resolve(holder.itemView.context, R.color.ds_danger_deep),
                    UiColors.resolve(holder.itemView.context, R.color.status_danger)
                )
                else -> Triple(
                    item.category,
                    UiColors.resolve(holder.itemView.context, R.color.status_neutral_deep),
                    UiColors.resolve(holder.itemView.context, R.color.text_secondary)
                )
            }
            // compute days string for overlay? preview already includes, but add status line
            val statusText = when (item.category) {
                "upcoming" -> "🔵 $label"
                "overdue" -> "⚠️ $label"
                "critical" -> "🔴 $label"
                else -> label
            }
            holder.tvCategory.text = statusText
            holder.tvCategory.setBackgroundColor(bgColor)
            holder.tvCategory.setTextColor(UiColors.resolve(holder.itemView.context, R.color.white))
            holder.card.strokeColor = strokeColor

            // Checkbox state - avoid triggering listener on recycle
            holder.cbSelect.setOnCheckedChangeListener(null)
            holder.cbSelect.isChecked = selectedIds.contains(item.installmentId)
            holder.cbSelect.isEnabled = !busy && listReady
            holder.cbSelect.contentDescription = getString(R.string.redesign_dunning_select_named, item.studentName, item.dueDate)
            holder.cbSelect.setOnCheckedChangeListener { _, isChecked ->
                if (isChecked) selectedIds.add(item.installmentId) else selectedIds.remove(item.installmentId)
                updateFabCount()
            }
            // Card click toggles selection
            holder.card.setOnClickListener {
                if (holder.cbSelect.isEnabled) holder.cbSelect.isChecked = !holder.cbSelect.isChecked
            }
        }
    }
}
