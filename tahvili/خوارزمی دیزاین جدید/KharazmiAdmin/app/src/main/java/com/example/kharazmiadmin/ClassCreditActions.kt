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
internal data class ClassCreditOptions(
    val source_title: String,
    val teacher_name: String,
    val offers: List<ClassCreditOffer>,
    val transfers: List<ClassCreditApproval>,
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
        val labels = choices.offers.map { offer ->
            activity.getString(R.string.class_credit_offer, offer.destination_title, wallet(activity, offer.wallet),
                (offer.remittance_number ?: offer.receipt_id).toString(), StudentProfileFormat.formatCurrency(offer.max_amount))
        } + active.map {
            activity.getString(R.string.class_credit_active, it.destination_title.orEmpty(),
                wallet(activity, it.wallet), StudentProfileFormat.formatCurrency(it.amount))
        }
        val context = activity.getString(R.string.class_credit_context, choices.source_title, choices.teacher_name)
        val dialog = redesignAlertDialog(activity).setTitle(context).setNegativeButton(R.string.common_cancel, null)
        if (labels.isEmpty()) dialog.setMessage(R.string.class_credit_empty)
        else dialog.setItems(labels.toTypedArray()) { _, index ->
            val offer = choices.offers.getOrNull(index)
            val approval = if (offer == null) active[index - choices.offers.size] else null
            confirm(activity, api, context, labels[index], offer, approval)
        }
        dialog.show()
    }

    private fun confirm(activity: BaseActivity, api: ClassCreditApi, context: String, summary: String,
        offer: ClassCreditOffer?, approval: ClassCreditApproval?) {
        val fields = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            val inset = (24 * resources.displayMetrics.density).toInt()
            setPaddingRelative(inset, 0, inset, inset)
        }
        val amount = offer?.let { EditText(activity).apply {
            setHint(R.string.class_credit_amount)
            inputType = InputType.TYPE_CLASS_NUMBER
            filters = arrayOf(InputFilter.LengthFilter(19))
            setText(it.max_amount.toString())
            fields.addView(this)
        } }
        val reason = EditText(activity).apply {
            setHint(R.string.class_credit_reason)
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE
            filters = arrayOf(InputFilter.LengthFilter(300))
            fields.addView(this)
        }
        val intro = activity.getString(if (offer == null) R.string.class_credit_revoke_confirm else R.string.class_credit_confirm)
        val dialog = redesignAlertDialog(activity).setTitle(context)
            .setMessage(listOf(summary, intro).joinToString("\n\n"))
            .setView(ScrollView(activity).apply { addView(fields) })
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(if (offer == null) R.string.class_credit_revoke else R.string.class_credit_approve, null)
            .create()
        dialog.show()
        val confirmButton = dialog.getButton(DialogInterface.BUTTON_POSITIVE)
        var decision: ClassCreditDecision? = null
        confirmButton.setOnClickListener {
            val explanation = reason.text.toString().trim()
            val value = amount?.text?.map { it.digitToIntOrNull()?.digitToChar() ?: it }?.joinToString("")?.toLongOrNull()
            if (explanation.isEmpty() || (offer != null && (value == null || value !in 1L..offer.max_amount))) {
                Toast.makeText(activity, R.string.class_credit_invalid, Toast.LENGTH_LONG).show()
                return@setOnClickListener
            }
            if (offer != null && (decision?.amount != value || decision?.reason != explanation)) {
                decision = ClassCreditDecision(offer.receipt_id, offer.destination_enrollment_id,
                    value ?: return@setOnClickListener, explanation, UUID.randomUUID().toString())
            }
            confirmButton.isEnabled = false
            dialog.getButton(DialogInterface.BUTTON_NEGATIVE).isEnabled = false
            dialog.setCancelable(false)
            activity.lifecycleScope.launch {
                try {
                    val payload = decision
                    if (payload != null) api.approve(payload)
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
