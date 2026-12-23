package com.example.kharazmiadmin

import android.os.Bundle
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.Toast
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import java.util.Locale

// مدل داده منطبق با سرور
data class ShareConfigData(
    val count_1: Long, val count_2: Long, val count_3: Long, val count_4: Long, val count_5: Long,
    val count_6: Long, val count_7: Long, val count_8: Long, val count_9: Long, val count_10: Long,
    val count_11: Long, val count_12: Long, val count_13: Long, val count_14: Long, val count_15: Long
)


class ShareConfigActivity : BaseActivity() {

    private lateinit var fields: List<EditText>
    private lateinit var form: View
    private lateinit var save: Button
    private lateinit var state: PeopleLoadState
    private lateinit var api: ShareApi
    private var original: List<Long>? = null
    private var saving = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_share_config)
        fields = listOf(R.id.et1, R.id.et2, R.id.et3, R.id.et4, R.id.et5, R.id.et6, R.id.et7, R.id.et8,
            R.id.et9, R.id.et10, R.id.et11, R.id.et12, R.id.et13, R.id.et14, R.id.et15).map { findViewById<EditText>(it) }
        form = findViewById(R.id.shareConfigFields)
        save = findViewById(R.id.btnSaveShare)
        state = PeopleLoadState(this) { loadData() }
        api = RetrofitClient.getInstance(this).create(ShareApi::class.java)
        save.setOnClickListener { reviewChanges() }
        loadData()
    }

    private fun loadData() {
        original = null
        form.visibility = View.GONE
        save.isEnabled = false
        state.loading()
        lifecycleScope.launch {
            try {
                val data = api.getShares()
                val amounts = listOf(data.count_1, data.count_2, data.count_3, data.count_4, data.count_5, data.count_6,
                    data.count_7, data.count_8, data.count_9, data.count_10, data.count_11, data.count_12,
                    data.count_13, data.count_14, data.count_15)
                fields.zip(amounts).forEach { (input, amount) -> input.setText(amount.toString()) }
                original = amounts
                form.visibility = View.VISIBLE
                save.isEnabled = true
                state.ready()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                state.failed(R.string.shcfg_load_error)
            }
        }
    }

    private fun reviewChanges() {
        val before = original ?: return
        if (saving) return
        val proposed = fields.map { input ->
            val raw = StudentProfileFormat.normalizePersianDigits(input.text.toString()).trim()
            val amount = raw.toLongOrNull()
            if (amount == null || amount < 0) {
                input.error = getString(R.string.redesign_share_invalid)
                input.requestFocus()
                return
            }
            input.error = null
            amount
        }
        val changes = proposed.indices.filter { before[it] != proposed[it] }
        if (changes.isEmpty()) {
            state.show(R.string.redesign_share_no_changes, canRetry = false)
            return
        }
        val summary = changes.joinToString("\n\n") { idx ->
            val attendanceBand = if (idx == fields.lastIndex) getString(R.string.rebuild_share_band_capped)
                else getString(R.string.rebuild_share_band, idx + 1)
            getString(R.string.redesign_share_diff, attendanceBand, money(before[idx]), money(proposed[idx]))
        }
        redesignAlertDialog(this)
            .setTitle(R.string.redesign_share_review_title)
            .setMessage(getString(R.string.redesign_share_scope) + "\n\n" + summary)
            .setPositiveButton(R.string.action_save) { _, _ -> saveData(proposed) }
            .setNegativeButton(R.string.common_cancel, null)
            .show()
    }

    private fun money(amount: Long): String = String.format(Locale.getDefault(), "%,d", amount)

    private fun saveData(vals: List<Long>) {
        if (saving || original == null) return
        saving = true
        save.isEnabled = false
        fields.forEach { it.isEnabled = false }
        state.show(R.string.redesign_share_saving, canRetry = false)
        val data = ShareConfigData(vals[0], vals[1], vals[2], vals[3], vals[4], vals[5], vals[6], vals[7],
            vals[8], vals[9], vals[10], vals[11], vals[12], vals[13], vals[14])
        lifecycleScope.launch {
            try {
                val result = api.updateShares(data)
                Toast.makeText(this@ShareConfigActivity, getString(R.string.common_ok_msg, result.message), Toast.LENGTH_LONG).show()
                finish()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                // Keep the draft; retry is an explicit review, never an automatic second write.
                state.show(R.string.shcfg_save_error, canRetry = false)
                saving = false
                save.isEnabled = true
                fields.forEach { it.isEnabled = true }
            }
        }
    }
}
