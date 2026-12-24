package com.example.kharazmiadmin

import android.os.Bundle
import android.text.InputType
import android.view.View
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import com.google.android.material.button.MaterialButton
import com.google.android.material.textfield.TextInputEditText
import com.google.android.material.textfield.TextInputLayout
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import retrofit2.HttpException

class RateAdviceActivity : AppCompatActivity() {
    private lateinit var api: RateAdviceApi
    private lateinit var state: PeopleLoadState
    private lateinit var form: View
    private lateinit var rows: LinearLayout
    private lateinit var description: TextInputEditText
    private lateinit var add: MaterialButton
    private lateinit var review: MaterialButton
    private var current: RateAdviceView? = null
    private var selectedBranch: Int? = null
    private var busy = false
    private var stale = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (getSharedPreferences("UserCreds", MODE_PRIVATE).getString("USER_SUB_ROLE", null) != "admin" ||
            SecureLoginStore.getToken(this).isBlank()) {
            finish()
            return
        }
        setContentView(R.layout.activity_rate_advice)
        selectedBranch = savedInstanceState?.getInt("adviceBranch")?.takeIf { it > 0 }
        form = findViewById(R.id.rateAdviceForm)
        rows = findViewById(R.id.rateAdviceRows)
        description = findViewById(R.id.rateAdviceDescription)
        add = findViewById(R.id.btnRateAdviceAdd)
        review = findViewById(R.id.btnRateAdviceReview)
        api = RetrofitClient.getInstance(this).create(RateAdviceApi::class.java)
        state = PeopleLoadState(this) { load() }
        add.setOnClickListener { if (!busy && rows.childCount < 20) addRow() }
        review.setOnClickListener { reviewDraft() }
        load()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        selectedBranch?.let { outState.putInt("adviceBranch", it) }
        super.onSaveInstanceState(outState)
    }

    private fun load(): Unit = work(R.string.rate_advice_load_error, retry = true) {
        val result = api.getRateAdvice(selectedBranch)
        state.ready()
        if (result.branch_id == null) {
            val choices = result.available_branches
            redesignAlertDialog(this).setTitle(R.string.rate_advice_pick_branch)
                .setItems(choices.map { it.name }.toTypedArray()) { _, index ->
                    selectedBranch = choices[index].id
                    load()
                }.setNegativeButton(R.string.common_cancel) { _, _ -> finish() }
                .setOnCancelListener { finish() }.show()
        } else {
            bind(result)
        }
    }

    private fun bind(view: RateAdviceView) {
        current = view
        stale = false
        findViewById<TextView>(R.id.rateAdviceBranch).text = getString(R.string.rate_advice_branch, view.branch_name)
        description.setText(view.notice?.description.orEmpty())
        rows.removeAllViews()
        view.notice?.rows?.forEach(::addRow) ?: addRow()
        form.visibility = View.VISIBLE
    }

    private fun addRow(value: RateAdviceRow? = null) {
        val row = layoutInflater.inflate(R.layout.item_rate_advice, rows, false)
        row.findViewById<TextInputLayout>(R.id.rateAdviceCountInput).editText?.apply {
            setRawInputType(InputType.TYPE_CLASS_NUMBER)
            setText(value?.attendees?.toString().orEmpty())
        }
        row.findViewById<TextInputLayout>(R.id.rateAdviceAmountInput).editText?.apply {
            setRawInputType(InputType.TYPE_CLASS_NUMBER)
            setText(value?.amount_toman?.toString().orEmpty())
        }
        row.findViewById<MaterialButton>(R.id.btnRateAdviceRemove).setOnClickListener {
            if (!busy && rows.childCount > 1) {
                rows.removeView(row)
                updateControls()
            }
        }
        rows.addView(row)
        updateControls()
    }

    private fun reviewDraft() {
        val baseline = current ?: return
        if (busy || stale) return
        val text = description.text?.toString().orEmpty().trim()
        val descriptionInput = findViewById<TextInputLayout>(R.id.rateAdviceDescriptionInput)
        descriptionInput.error = null
        if (text.isBlank()) {
            errorAt(descriptionInput, R.string.rate_advice_description_error)
            return
        }
        val entries = mutableListOf<RateAdviceRow>()
        val seen = mutableSetOf<Int>()
        for (i in 0 until rows.childCount) {
            val row = rows.getChildAt(i)
            val count = row.findViewById<TextInputLayout>(R.id.rateAdviceCountInput)
            val amount = row.findViewById<TextInputLayout>(R.id.rateAdviceAmountInput)
            count.error = null
            amount.error = null
            val attendees = InputValidation.normalizeDigits(count.editText?.text?.toString().orEmpty()).toIntOrNull()
            val toman = InputValidation.normalizeDigits(amount.editText?.text?.toString().orEmpty()).toLongOrNull()
            when {
                attendees == null || attendees !in 1..1000 -> { errorAt(count, R.string.rate_advice_count_error); return }
                !seen.add(attendees) -> { errorAt(count, R.string.rate_advice_duplicate); return }
                toman == null || toman !in 1L..1_000_000_000L -> { errorAt(amount, R.string.rate_advice_amount_error); return }
                else -> entries.add(RateAdviceRow(attendees, toman))
            }
        }
        val sorted = entries.sortedBy { it.attendees }
        val published = baseline.notice
        if (published != null && published.description == text && published.rows == sorted) {
            state.show(R.string.redesign_institute_no_changes, canRetry = false)
            return
        }
        val draft = RateAdviceDraft(baseline.branch_id ?: return, published?.revision, text, sorted)
        val preview = baseline.copy(notice = RateAdviceNotice("", text, sorted))
        redesignAlertDialog(this).setTitle(R.string.rate_advice_review).setMessage(preview.reviewText(this))
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(R.string.rate_advice_publish) { _, _ -> publish(draft) }.show()
    }

    private fun errorAt(input: TextInputLayout, message: Int) {
        input.error = getString(message)
        input.editText?.requestFocus()
    }

    private fun publish(draft: RateAdviceDraft) = work(R.string.rate_advice_save_error) {
        bind(api.publishRateAdvice(draft))
        state.show(R.string.rate_advice_saved, canRetry = false)
    }

    private fun updateControls() {
        add.isEnabled = !busy && rows.childCount < 20
        review.isEnabled = !busy && !stale
        description.isEnabled = !busy
        for (i in 0 until rows.childCount) {
            val row = rows.getChildAt(i)
            row.findViewById<TextInputLayout>(R.id.rateAdviceCountInput).isEnabled = !busy
            row.findViewById<TextInputLayout>(R.id.rateAdviceAmountInput).isEnabled = !busy
            row.findViewById<MaterialButton>(R.id.btnRateAdviceRemove).isEnabled = !busy && rows.childCount > 1
        }
    }

    private fun work(error: Int, retry: Boolean = false, action: suspend () -> Unit) {
        if (busy) return
        busy = true
        updateControls()
        state.loading()
        lifecycleScope.launch {
            try {
                action()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (failure: HttpException) {
                if (failure.code() == 409) stale = true
                val message = when (failure.code()) {
                    400 -> R.string.rate_advice_branch_error
                    409 -> R.string.rate_advice_conflict
                    else -> error
                }
                state.show(message, canRetry = retry)
            } catch (_: Exception) {
                state.show(error, canRetry = retry)
            } finally {
                busy = false
                updateControls()
            }
        }
    }
}
