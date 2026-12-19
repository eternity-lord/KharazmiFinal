package com.example.kharazmiadmin

import android.content.Intent
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import com.google.android.material.card.MaterialCardView
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import retrofit2.HttpException

class AuditDashboardActivity : BaseActivity() {

    private lateinit var rvAlerts: RecyclerView
    private lateinit var state: PeopleLoadState
    private lateinit var count: TextView
    private lateinit var btnRefresh: MaterialButton
    private lateinit var btnBack: MaterialButton

    private lateinit var api: AuditApi
    private var alerts: List<AuditAlert> = emptyList()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_audit_dashboard)

        initViews()
        setupApi()
        setupListeners()
        loadAlerts()
    }

    private fun initViews() {
        rvAlerts = findViewById(R.id.rvAuditAlerts)
        state = PeopleLoadState(this) { loadAlerts() }
        count = findViewById(R.id.tvAuditDashboardCount)
        btnRefresh = findViewById(R.id.btnAuditRefresh)
        btnBack = findViewById(R.id.btnAuditBack)

        rvAlerts.layoutManager = LinearLayoutManager(this)
    }

    private fun setupApi() {
        val retrofit = RetrofitClient.getInstance(this)
        api = retrofit.create(AuditApi::class.java)
    }

    private fun setupListeners() {
        btnRefresh.setOnClickListener {
            loadAlerts()
        }
        btnBack.setOnClickListener {
            finish()
        }
    }

    private fun loadAlerts() {
        if (!btnRefresh.isEnabled) return
        btnRefresh.isEnabled = false
        state.loading()
        lifecycleScope.launch {
            try {
                alerts = api.getSuspiciousPatterns().sortedBy {
                    when (it.severity.lowercase()) {
                        "high" -> 0
                        "medium" -> 1
                        "low" -> 2
                        else -> 3
                    }
                }
                renderAlerts()
                if (alerts.isEmpty()) state.show(R.string.redesign_alerts_empty, canRetry = false) else state.ready()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                val code = (error as? HttpException)?.code()
                when (code) {
                    401, 403 -> {
                        alerts = emptyList()
                        renderAlerts()
                        state.show(if (code == 403) R.string.audit_trail_forbidden else R.string.audit_trail_session_expired,
                            canRetry = false)
                    }
                    else -> state.failed(if (alerts.isEmpty()) R.string.redesign_alerts_error else R.string.redesign_alerts_stale)
                }
            } finally {
                btnRefresh.isEnabled = true
            }
        }
    }

    private fun renderAlerts() {
        count.visibility = if (alerts.isEmpty()) View.GONE else View.VISIBLE
        count.text = getString(R.string.redesign_alerts_count, alerts.size)
        rvAlerts.adapter = AuditAlertAdapter(alerts)
    }

    private fun severityLabel(alert: AuditAlert): Int = when (alert.severity.lowercase()) {
        "high" -> R.string.redesign_alert_high
        "medium" -> R.string.redesign_alert_medium
        "low" -> R.string.redesign_alert_low
        else -> R.string.redesign_alert_unknown
    }

    private fun alertType(alert: AuditAlert): Int = when (alert.type) {
        "suspicious_attendance" -> R.string.redesign_alert_type_time
        "rapid_deletion" -> R.string.redesign_alert_type_deleted
        "perfect_attendance" -> R.string.redesign_alert_type_attendance
        else -> R.string.redesign_alert_type_other
    }

    private fun showAlert(item: AuditAlert) {
        val builder = redesignAlertDialog(this)
            .setTitle(alertType(item))
            .setMessage(listOf(getString(severityLabel(item)), item.description,
                getString(R.string.redesign_alert_entity, item.entityName, item.entityId),
                getString(R.string.redesign_alert_detected, item.detectedAt),
                getString(R.string.redesign_alerts_note)).joinToString("\n\n"))
            .setPositiveButton(R.string.audit_trail_dialog_ok, null)
        if (item.entityId > 0) when (item.type) {
            "perfect_attendance" -> builder.setNeutralButton(R.string.redesign_alert_open_class) { _, _ ->
                startActivity(Intent(this, ClassDetailActivity::class.java).putExtra("CLASS_ID", item.entityId))
            }
            "rapid_deletion" -> builder.setNeutralButton(R.string.redesign_alert_open_transaction) { _, _ ->
                startActivity(Intent(this, AuditTrailActivity::class.java).putExtra("AUDIT_TRANSACTION_ID", item.entityId))
            }
        }
        builder.show()
    }

    inner class AuditAlertAdapter(private val items: List<AuditAlert>) :
        RecyclerView.Adapter<AuditAlertAdapter.VH>() {

        inner class VH(view: View) : RecyclerView.ViewHolder(view) {
            val card: MaterialCardView = view.findViewById(R.id.cardAlert)
            val tvType: TextView = view.findViewById(R.id.tvAlertType)
            val tvSeverity: TextView = view.findViewById(R.id.tvAlertSeverity)
            val tvTitle: TextView = view.findViewById(R.id.tvAlertTitle)
            val tvDesc: TextView = view.findViewById(R.id.tvAlertDesc)
            val tvEntity: TextView = view.findViewById(R.id.tvAlertEntity)
            val tvDetected: TextView = view.findViewById(R.id.tvAlertDetected)
            val details: MaterialButton = view.findViewById(R.id.btnAuditAlertDetails)
        }

        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
            val v = LayoutInflater.from(parent.context)
                .inflate(R.layout.item_audit_alert, parent, false)
            return VH(v)
        }

        override fun getItemCount(): Int = items.size

        override fun onBindViewHolder(holder: VH, position: Int) {
            val item = items[position]
            holder.tvType.setText(R.string.redesign_alert_review_required)
            holder.tvSeverity.setText(severityLabel(item))
            holder.tvTitle.setText(alertType(item))
            holder.tvDesc.text = item.description
            holder.tvEntity.text = getString(R.string.redesign_alert_entity, item.entityName, item.entityId)
            holder.tvDetected.text = getString(R.string.redesign_alert_detected, item.detectedAt)

            // Color-code based on severity
            val context = holder.itemView.context
            val (bgColor, strokeColor, severityColor) = when (item.severity.lowercase()) {
                "high" -> Triple(
                    UiColors.resolve(context, R.color.ds_danger_container),
                    UiColors.resolve(context, R.color.ds_danger),
                    UiColors.resolve(context, R.color.ds_danger_on_container)
                )
                "medium" -> Triple(
                    UiColors.resolve(context, R.color.ds_warning_container),
                    UiColors.resolve(context, R.color.ds_warning),
                    UiColors.resolve(context, R.color.ds_warning_on_container)
                )
                "low" -> Triple(
                    UiColors.resolve(context, R.color.ds_success_container),
                    UiColors.resolve(context, R.color.ds_success),
                    UiColors.resolve(context, R.color.ds_success_on_container)
                )
                else -> Triple(
                    UiColors.resolve(context, R.color.ds_neutral_container),
                    UiColors.resolve(context, R.color.ds_border_strong),
                    UiColors.resolve(context, R.color.ds_text_secondary)
                )
            }
            holder.card.setCardBackgroundColor(bgColor)
            holder.card.strokeColor = strokeColor
            holder.card.strokeWidth = resources.getDimensionPixelSize(R.dimen.stroke_hairline)
            holder.tvSeverity.setTextColor(severityColor)
            holder.tvSeverity.setBackgroundColor(bgColor)

            holder.details.contentDescription = getString(R.string.redesign_alert_details_named, getString(alertType(item)), item.entityName)
            holder.details.setOnClickListener { showAlert(item) }
        }
    }
}
