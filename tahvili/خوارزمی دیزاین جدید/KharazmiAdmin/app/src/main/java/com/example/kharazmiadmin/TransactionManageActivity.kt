package com.example.kharazmiadmin

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import android.widget.Toast
import androidx.core.net.toUri
import androidx.core.text.htmlEncode
import androidx.core.view.isVisible
import androidx.core.widget.doAfterTextChanged
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import com.google.android.material.tabs.TabLayout
import com.google.android.material.textfield.TextInputEditText
import com.google.android.material.textfield.TextInputLayout
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import org.json.JSONObject
import retrofit2.HttpException
import java.util.Locale

class TransactionManageActivity : BaseActivity() {

    private enum class Direction(val exportKey: String, val label: Int, val totalLabel: Int) {
        PAYMENTS("payments", R.string.txn_tab_payments, R.string.txn_total_payments),
        DEDUCTIONS("deductions", R.string.txn_tab_deductions, R.string.txn_total_deductions);

        fun includes(amount: Long): Boolean = if (this == PAYMENTS) amount > 0 else amount < 0
    }

    private lateinit var rv: RecyclerView
    private lateinit var api: TransactionApi
    private lateinit var tabs: TabLayout
    private lateinit var search: TextInputEditText
    private lateinit var status: TextView
    private lateinit var retry: MaterialButton
    private lateinit var totalLabel: TextView
    private lateinit var totalAmount: TextView
    private lateinit var exportExcel: MaterialButton
    private lateinit var exportPdf: MaterialButton
    private var direction = Direction.PAYMENTS
    private var matches: List<TransactionFullItem> = emptyList()
    private var currentList: List<TransactionFullItem> = emptyList()
    private var appliedSearch: String? = null
    private var loadJob: Job? = null
    private var loaded = false
    private var teacherMode = false
    private var canManage = false
    private var working = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_transaction_manage)
        val creds = getSharedPreferences("UserCreds", Context.MODE_PRIVATE)
        val role = creds.getString("USER_ROLE", "")
        val subRole = creds.getString("USER_SUB_ROLE", "")
        teacherMode = role == "teacher" || subRole == "teacher"
        canManage = subRole == "admin" && !teacherMode
        if (teacherMode) {
            findViewById<TextView>(R.id.tvHeaderTitle).setText(R.string.txn_teacher_title)
            findViewById<View>(R.id.transactionExports).isVisible = false
            findViewById<com.google.android.material.textfield.TextInputLayout>(R.id.transactionSearchInput)
                .hint = getString(R.string.txn_identity_hint)
        }
        rv = findViewById(R.id.rvReport)
        rv.layoutManager = LinearLayoutManager(this)
        api = RetrofitClient.getInstance(this).create(TransactionApi::class.java)
        search = findViewById(R.id.etTransactionSearch)
        status = findViewById(R.id.tvTransactionStatus)
        retry = findViewById(R.id.btnTransactionRetry)
        retry.setOnClickListener { loadData() }
        totalLabel = findViewById(R.id.tvTransactionTotalLabel)
        totalAmount = findViewById(R.id.tvTotalSum)
        exportExcel = findViewById(R.id.btnExportExcel)
        exportPdf = findViewById(R.id.btnExportPdf)
        tabs = findViewById(R.id.transactionTabs)
        tabs.isVisible = !teacherMode
        if (!teacherMode) {
            direction = Direction.entries.getOrElse(savedInstanceState?.getInt("transaction_tab") ?: 0) { Direction.PAYMENTS }
        }
        for (item in Direction.entries) tabs.addTab(tabs.newTab().setText(item.label), item == direction)
        tabs.addOnTabSelectedListener(object : TabLayout.OnTabSelectedListener {
            override fun onTabSelected(tab: TabLayout.Tab) {
                direction = Direction.entries[tab.position]
                renderTransactions()
                if (currentList.isNotEmpty()) rv.scrollToPosition(0)
            }
            override fun onTabUnselected(tab: TabLayout.Tab) = Unit
            override fun onTabReselected(tab: TabLayout.Tab) = Unit
        })
        exportExcel.setOnClickListener { exportCurrentExcel() }
        exportPdf.setOnClickListener { printCurrentPdf() }
        search.doAfterTextChanged { loadData(debounce = true) }
        loadData()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putInt("transaction_tab", direction.ordinal)
        super.onSaveInstanceState(outState)
    }

    private fun exportCurrentExcel() {
        if (currentList.isEmpty()) return
        val endpoint = "admin/transactions/list/excel".toUri().buildUpon()
            .appendQueryParameter("direction", direction.exportKey)
        appliedSearch?.let { endpoint.appendQueryParameter("search", it) }
        ReportExporter.exportToExcel(
            context = this,
            endpointUrl = endpoint.build().toString(),
            fileName = "transactions_${direction.exportKey}_${System.currentTimeMillis()}.xlsx",
            expectedHeader = "X-Transaction-Direction" to direction.exportKey,
            onStart = { Toast.makeText(this, R.string.txn_excel_start, Toast.LENGTH_SHORT).show() },
            onComplete = { Toast.makeText(this, R.string.txn_excel_done, Toast.LENGTH_SHORT).show() },
            onError = { message -> Toast.makeText(this, getString(R.string.txn_excel_error, message), Toast.LENGTH_LONG).show() }
        )
    }

    private fun printCurrentPdf() {
        if (currentList.isEmpty()) return
        val headers = listOf(R.string.txn_th_reference, R.string.classes_students, R.string.txn_th_class,
            R.string.txn_th_kind, R.string.txn_th_amount, R.string.txn_th_method, R.string.txn_th_date, R.string.txn_th_desc)
        val rows = currentList.map { item ->
            listOf(item.remittance_number?.toString() ?: "—", item.student_name, item.course_name,
                transactionKind(item), signedAmount(item.amount), item.payment_method ?: "—", item.date,
                item.description ?: "—").map { it.htmlEncode() }
        }
        ReportExporter.printPdfReport(this, getString(R.string.txn_report_filtered, getString(direction.label)),
            headers.map { getString(it) }, rows)
    }

    private fun loadData(debounce: Boolean = false) {
        if (working) return
        loadJob?.cancel()
        retry.isVisible = false
        val query = search.text?.toString()?.trim()?.takeIf { it.isNotEmpty() }
        loaded = false
        matches = emptyList()
        status.setText(R.string.txn_loading)
        status.isVisible = true
        renderTransactions()
        if (teacherMode && query == null) {
            status.setText(R.string.txn_teacher_search_prompt)
            return
        }
        loadJob = lifecycleScope.launch {
            try {
                if (debounce) delay(300)
                val result = if (teacherMode) api.getTeacherRemittances(requireNotNull(query)) else api.getTransactions(query)
                ensureActive()
                matches = result
                appliedSearch = query
                loaded = true
                renderTransactions()
            } catch (error: CancellationException) {
                throw error
            } catch (_: Exception) {
                ensureActive()
                status.setText(R.string.common_list_error)
                retry.isVisible = true
            }
        }
    }

    private fun renderTransactions() {
        currentList = matches.filter { direction.includes(it.amount) }
        Direction.entries.forEach { item ->
            val name = getString(item.label)
            tabs.getTabAt(item.ordinal)?.text = if (loaded)
                getString(R.string.txn_tab_count, name, matches.count { item.includes(it.amount) }) else name
        }
        rv.adapter = TransManageAdapter(currentList)
        totalLabel.setText(direction.totalLabel)
        totalAmount.text = if (loaded) getString(R.string.common_toman_format, currentList.sumOf { it.amount })
            else getString(R.string.ds_value_placeholder)
        exportExcel.isEnabled = currentList.isNotEmpty()
        exportPdf.isEnabled = currentList.isNotEmpty()
        if (loaded) {
            status.setText(R.string.txn_empty)
            status.isVisible = currentList.isEmpty()
        }
    }

    private fun signedAmount(amount: Long): String = String.format(Locale.getDefault(), "%+,d", amount)

    private fun transactionKind(item: TransactionFullItem): String {
        val kind = getString(when (item.type) {
            "session_charge" -> R.string.txn_kind_session
            "reversal" -> R.string.txn_kind_refund
            "settlement_payout" -> R.string.txn_kind_settlement
            else -> if (item.amount > 0) R.string.txn_kind_payment else R.string.txn_kind_deduction
        })
        val wallet = when (item.target_wallet) {
            "teacher" -> getString(R.string.invoice_wallet_teacher)
            "institute" -> getString(R.string.invoice_wallet_institute)
            else -> null
        }
        return if (wallet == null) kind else getString(R.string.txn_kind_wallet, kind, wallet)
    }

    // آداپتور داخلی
    inner class TransManageAdapter(private val list: List<TransactionFullItem>) : RecyclerView.Adapter<TransManageAdapter.VH>() {

        inner class VH(v: View) : RecyclerView.ViewHolder(v) {
            val tvName: TextView = v.findViewById(R.id.tvStudentName)
            val tvCourse: TextView = v.findViewById(R.id.tvCourseName)
            val tvAmount: TextView = v.findViewById(R.id.tvAmount)
            val tvDate: TextView = v.findViewById(R.id.tvDate)
            val tvKind: TextView = v.findViewById(R.id.tvTransactionKind)
            val tvPaymentMethod: TextView = v.findViewById(R.id.tvTransactionPaymentMethod)

            val btnDelete: MaterialButton = v.findViewById(R.id.btnDelete)
            val btnEdit: MaterialButton = v.findViewById(R.id.btnEdit)
            val btnPrint: MaterialButton = v.findViewById(R.id.btnPrint)
        }

        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
            val v = LayoutInflater.from(parent.context).inflate(R.layout.item_transaction_admin, parent, false)
            return VH(v)
        }

        override fun onBindViewHolder(holder: VH, position: Int) {
            val item = list[position]
            val remittanceStr = if (item.remittance_number != null) getString(R.string.txn_remit_row, item.remittance_number) else ""
            holder.tvName.text = "${item.student_name}$remittanceStr"
            val identity = EnrollmentLabels.classIdentity(holder.itemView.context, item.course_name, item.course_code, item.teacher_name)
            holder.tvCourse.text = listOfNotNull(identity, item.description?.takeIf { it.isNotBlank() }).joinToString("\n")
            holder.tvAmount.text = getString(R.string.txn_amount_row, signedAmount(item.amount))
            holder.tvKind.text = transactionKind(item)
            holder.tvDate.text = item.date
            val method = item.payment_method?.takeIf { it.isNotBlank() }
            holder.tvPaymentMethod.text = method?.let { getString(R.string.receipt_payment_method, it) }
            holder.tvPaymentMethod.visibility = if (method == null) View.GONE else View.VISIBLE

            holder.btnDelete.isVisible = canManage || teacherMode
            holder.btnEdit.isVisible = canManage
            holder.btnPrint.isVisible = !teacherMode

            val revert = teacherMode || (item.amount > 0 && item.type in listOf("deposit", "enrollment_payment"))
            val deleteAction = if (revert) R.string.redesign_txn_reverse else R.string.action_delete
            holder.btnDelete.setText(deleteAction)
            holder.btnDelete.contentDescription = getString(deleteAction)
            holder.btnDelete.setOnClickListener {
                if (working || (!canManage && !teacherMode)) return@setOnClickListener
                val warning = when {
                    revert -> R.string.txn_reverse_warning
                    item.amount < 0 -> R.string.txn_remove_deduction_msg
                    else -> R.string.txn_del_msg
                }
                val dialog = redesignAlertDialog(this@TransactionManageActivity)
                    .setTitle(if (revert) R.string.redesign_txn_reverse else R.string.txn_del_title)
                    .setMessage("${transactionLabel(item)}\n\n${getString(warning)}")
                    .setPositiveButton(deleteAction) { _, _ -> deleteItem(item.id, revert) }
                    .setNegativeButton(R.string.common_cancel, null)
                    .show()
                dialog.getButton(androidx.appcompat.app.AlertDialog.BUTTON_POSITIVE)
                    .setTextColor(UiColors.resolve(this@TransactionManageActivity, R.color.ds_danger_on_container))
            }

            // 2. ویرایش
            holder.btnEdit.setOnClickListener {
                showEditDialog(item)
            }

            // 3. چاپ مجدد
            holder.btnPrint.setOnClickListener {
                // FIX H16: فقط شناسه پاس داده می‌شود؛ InvoiceActivity جزئیات را تازه از سرور می‌گیرد (رفع TOCTOU).
                val intent = Intent(this@TransactionManageActivity, InvoiceActivity::class.java)
                intent.putExtra("MODE", "REPRINT")
                intent.putExtra("RECEIPT_ID", item.id.toString())
                startActivity(intent)
            }
        }

        override fun getItemCount(): Int {
            return list.size
        }
    }

    private fun transactionLabel(item: TransactionFullItem): String = listOf(
        getString(R.string.txn_removal_label, item.student_name,
            item.remittance_number?.toString() ?: item.id.toString(), signedAmount(item.amount)),
        EnrollmentLabels.classIdentity(this, item.course_name, item.course_code, item.teacher_name),
        transactionKind(item)
    ).joinToString("\n")

    private fun mutate(errorMessage: Int, action: suspend () -> Unit) {
        if (working || loadJob?.isActive == true) return
        working = true
        search.isEnabled = false
        retry.isVisible = false
        matches = emptyList()
        loaded = false
        status.setText(R.string.redesign_txn_working)
        status.isVisible = true
        renderTransactions()
        lifecycleScope.launch {
            try {
                action()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                val detail = if (error is HttpException) runCatching {
                    JSONObject(error.response()?.errorBody()?.string().orEmpty()).opt("detail") as? String
                }.getOrNull() else null
                Toast.makeText(this@TransactionManageActivity, detail ?: getString(errorMessage), Toast.LENGTH_LONG).show()
            } finally {
                working = false
                search.isEnabled = true
            }
            loadData()
        }
    }

    private fun deleteItem(id: Int, revert: Boolean) {
        if (!canManage && !(teacherMode && revert)) return
        mutate(R.string.txn_del_error) {
            val res = if (revert) api.removeRemittance(id) else api.deleteTransaction(id)
            Toast.makeText(this, getString(R.string.common_ok_msg, res.message), Toast.LENGTH_SHORT).show()
        }
    }

    private fun showEditDialog(item: TransactionFullItem) {
        if (!canManage || working) return
        val builder = redesignAlertDialog(this)
        val view = LayoutInflater.from(builder.context).inflate(R.layout.dialog_transaction_amount, null)
        val field = view.findViewById<TextInputLayout>(R.id.tilTransactionAmount)
        val input = view.findViewById<TextInputEditText>(R.id.etTransactionAmount)
        view.findViewById<TextView>(R.id.tvTransactionEditContext).text = transactionLabel(item)
        input.setText(item.amount.toString())
        val dialog = builder.setTitle(R.string.txn_edit_title)
            .setView(view)
            .setPositiveButton(R.string.action_save, null)
            .setNegativeButton(R.string.common_cancel, null)
            .show()
        dialog.getButton(androidx.appcompat.app.AlertDialog.BUTTON_POSITIVE).setOnClickListener {
            val raw = StudentProfileFormat.normalizePersianDigits(input.text?.toString().orEmpty()).trim()
            val newAmount = raw.toLongOrNull()
            if (newAmount == null) {
                field.error = getString(R.string.redesign_txn_invalid_amount)
                input.requestFocus()
                return@setOnClickListener
            }
            dialog.dismiss()
            updateItem(item.id, newAmount, item.description ?: "", item.date)
        }
    }

    private fun updateItem(id: Int, amount: Long, desc: String, date: String) {
        if (!canManage) return
        val data = TransactionUpdateData(amount, desc, date)
        mutate(R.string.txn_edit_error) {
            api.updateTransaction(id, data)
            Toast.makeText(this, R.string.txn_edit_done, Toast.LENGTH_SHORT).show()
            // Reload the canonical receipt; don't trust a local reconstruction of the transaction.
            startActivity(Intent(this, InvoiceActivity::class.java).apply {
                putExtra("MODE", "REPRINT")
                putExtra("RECEIPT_ID", id.toString())
                putExtra("IS_MODIFIED", true)
            })
        }
    }
}
