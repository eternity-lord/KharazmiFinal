package com.example.kharazmiadmin

import android.content.Context
import android.content.DialogInterface
import android.text.InputFilter
import android.text.InputType
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Toast
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query
import java.util.UUID

internal interface ClassCreditApi {
    @GET("finance/class-credit-transfers")
    suspend fun options(@Query("source_enrollment_id") enrollment: Int): ClassCreditOptions

    @POST("finance/class-credit-transfers")
    suspend fun approve(@Body data: ClassCreditDecision): ClassCreditApproval

    @POST("finance/class-credit-refunds")
    suspend fun refund(@Body data: ClassCreditRefundDecision): ClassCreditRefundResult

    @POST("finance/class-credit-transfers/{id}/revoke")
    suspend fun revoke(@Path("id") id: Int, @Body data: ClassCreditReason): ClassCreditApproval
}

internal data class ClassCreditDecision(
    val receipt_id: Int,
    val destination_enrollment_id: Int,
    val amount: Long,
    val reason: String,
    val operation_key: String,
)
internal data class ClassCreditReason(val reason: String)
internal data class ClassCreditRefundDecision(val receipt_id: Int, val amount: Long, val reason: String, val operation_key: String)
internal data class ClassCreditRefundResult(val refund_transaction_id: Int)
internal data class ClassCreditRefundHistory(
    val receipt_id: Int,
    val remittance_number: Int?,
    val refund_transaction_id: Int,
    val amount: Long,
    val remaining_amount: Long,
    val wallet: String,
    val reason: String,
)
internal data class ClassCreditRefundOffer(val receipt_id: Int, val remittance_number: Int?, val wallet: String, val max_amount: Long)
internal data class ClassCreditOptions(
    val source_title: String,
    val teacher_name: String,
    val offers: List<ClassCreditOffer>,
    val transfers: List<ClassCreditApproval>,
    val refund_offers: List<ClassCreditRefundOffer>? = null,
    val refunds: List<ClassCreditRefundHistory>? = null,
)
internal data class ClassCreditOffer(
    val receipt_id: Int,
    val remittance_number: Int?,
    val destination_enrollment_id: Int,
    val destination_title: String,
    val wallet: String,
    val max_amount: Long,
)
internal data class ClassCreditApproval(
    val id: Int,
    val amount: Long,
    val wallet: String,
    val destination_title: String?,
    val revoked_at: String?,
)

internal object ClassCreditActions {
    fun attach(activity: BaseActivity, enrollmentId: Int) {
        if (enrollmentId <= 0 || !isAdmin(activity)) return
        val button = activity.findViewById<Button>(R.id.btnClassCreditActions)
        button.visibility = View.VISIBLE
        bind(activity, button, enrollmentId)
    }

    fun isAdmin(activity: BaseActivity): Boolean = activity.getSharedPreferences("UserCreds", Context.MODE_PRIVATE)
        .getString("USER_SUB_ROLE", null) == "admin"

    fun bind(activity: BaseActivity, button: Button, enrollmentId: Int) {
        button.setOnClickListener {
            button.isEnabled = false
            activity.lifecycleScope.launch {
                try {
                    val api = RetrofitClient.getInstance(activity).create(ClassCreditApi::class.java)
                    choose(activity, api, api.options(enrollmentId))
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (_: Exception) {
                    Toast.makeText(activity, R.string.class_credit_error, Toast.LENGTH_LONG).show()
                } finally {
                    button.isEnabled = true
                }
            }
        }
    }

    private fun wallet(activity: BaseActivity, wallet: String): String = activity.getString(
        if (wallet == "teacher") R.string.class_credit_wallet_teacher else R.string.class_credit_wallet_institute,
    )

    private fun choose(activity: BaseActivity, api: ClassCreditApi, choices: ClassCreditOptions) {
        val active = choices.transfers.filter { it.revoked_at == null }
        val refunds = choices.refund_offers.orEmpty()
        val refundLabels = refunds.map { offer ->
            activity.getString(R.string.class_credit_refund_offer, (offer.remittance_number ?: offer.receipt_id).toString(),
                wallet(activity, offer.wallet), StudentProfileFormat.formatCurrency(offer.max_amount))
        }
        val history = choices.refunds.orEmpty()
        val labels = refundLabels + choices.offers.map { offer ->
            activity.getString(R.string.class_credit_offer, offer.destination_title, wallet(activity, offer.wallet),
                (offer.remittance_number ?: offer.receipt_id).toString(), StudentProfileFormat.formatCurrency(offer.max_amount))
        } + active.map {
            activity.getString(R.string.class_credit_active, it.destination_title.orEmpty(),
                wallet(activity, it.wallet), StudentProfileFormat.formatCurrency(it.amount))
        } + history.map {
            activity.getString(R.string.class_credit_refund_history, (it.remittance_number ?: it.receipt_id).toString(),
                wallet(activity, it.wallet), StudentProfileFormat.formatCurrency(it.amount))
        }
        val context = activity.getString(R.string.class_credit_context, choices.source_title, choices.teacher_name)
        val dialog = redesignAlertDialog(activity).setTitle(context).setNegativeButton(R.string.common_cancel, null)
        if (labels.isEmpty()) dialog.setMessage(R.string.class_credit_empty)
        else dialog.setItems(labels.toTypedArray()) { _, index ->
            val refund = refunds.getOrNull(index)
            val offerIndex = index - refunds.size
            val offer = choices.offers.getOrNull(offerIndex)
            val approval = active.getOrNull(offerIndex - choices.offers.size)
            val past = history.getOrNull(offerIndex - choices.offers.size - active.size)
            if (past == null) confirm(activity, api, context, labels[index], offer, approval, refund)
            else redesignAlertDialog(activity).setTitle(labels[index])
                .setMessage(activity.getString(R.string.class_credit_refund_history_detail, past.refund_transaction_id.toString(),
                    StudentProfileFormat.formatCurrency(past.remaining_amount), past.reason))
                .setPositiveButton(android.R.string.ok, null).show()
        }
        dialog.show()
    }

    private fun confirm(activity: BaseActivity, api: ClassCreditApi, context: String, summary: String,
        offer: ClassCreditOffer?, approval: ClassCreditApproval?, refund: ClassCreditRefundOffer?) {
        val maxAmount = refund?.max_amount ?: offer?.max_amount
        val fields = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            val inset = (24 * resources.displayMetrics.density).toInt()
            setPaddingRelative(inset, 0, inset, inset)
        }
        val amount = maxAmount?.let { limit -> EditText(activity).apply {
            setHint(R.string.class_credit_amount)
            inputType = InputType.TYPE_CLASS_NUMBER
            filters = arrayOf(InputFilter.LengthFilter(19))
            setText(limit.toString())
            fields.addView(this)
        } }
        val reason = EditText(activity).apply {
            setHint(R.string.class_credit_reason)
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE
            filters = arrayOf(InputFilter.LengthFilter(300))
            fields.addView(this)
        }
        val (introId, confirmId) = when {
            refund != null -> R.string.class_credit_refund_confirm to R.string.class_credit_refund_action
            offer != null -> R.string.class_credit_confirm to R.string.class_credit_approve
            else -> R.string.class_credit_revoke_confirm to R.string.class_credit_revoke
        }
        val intro = activity.getString(introId)
        val dialog = redesignAlertDialog(activity).setTitle(context)
            .setMessage(listOf(summary, intro).joinToString("\n\n"))
            .setView(ScrollView(activity).apply { addView(fields) })
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(confirmId, null)
            .create()
        dialog.show()
        val confirmButton = dialog.getButton(DialogInterface.BUTTON_POSITIVE)
        var decision: ClassCreditDecision? = null
        var refundDecision: ClassCreditRefundDecision? = null
        confirmButton.setOnClickListener {
            val explanation = reason.text.toString().trim()
            val value = amount?.text?.map { it.digitToIntOrNull()?.digitToChar() ?: it }?.joinToString("")?.toLongOrNull()
            if (explanation.isEmpty() || (maxAmount != null && (value == null || value !in 1L..maxAmount))) {
                Toast.makeText(activity, R.string.class_credit_invalid, Toast.LENGTH_LONG).show()
                return@setOnClickListener
            }
            if (offer != null && (decision?.amount != value || decision?.reason != explanation)) {
                decision = ClassCreditDecision(offer.receipt_id, offer.destination_enrollment_id,
                    value ?: return@setOnClickListener, explanation, UUID.randomUUID().toString())
            }
            if (refund != null && (refundDecision?.amount != value || refundDecision?.reason != explanation)) {
                refundDecision = ClassCreditRefundDecision(refund.receipt_id, value ?: return@setOnClickListener,
                    explanation, UUID.randomUUID().toString())
            }
            confirmButton.isEnabled = false
            dialog.getButton(DialogInterface.BUTTON_NEGATIVE).isEnabled = false
            dialog.setCancelable(false)
            activity.lifecycleScope.launch {
                try {
                    val payload = decision
                    val cashRefund = refundDecision
                    if (cashRefund != null) api.refund(cashRefund)
                    else if (payload != null) api.approve(payload)
                    else if (approval != null) api.revoke(approval.id, ClassCreditReason(explanation))
                    dialog.dismiss()
                    Toast.makeText(activity, R.string.class_credit_done, Toast.LENGTH_SHORT).show()
                    activity.recreate()
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (_: Exception) {
                    Toast.makeText(activity, R.string.class_credit_error, Toast.LENGTH_LONG).show()
                } finally {
                    if (dialog.isShowing) {
                        dialog.setCancelable(true)
                        confirmButton.isEnabled = true
                        dialog.getButton(DialogInterface.BUTTON_NEGATIVE).isEnabled = true
                    }
                }
            }
        }
    }
}
