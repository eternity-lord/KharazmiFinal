package com.example.kharazmiadmin

import android.content.Context
import android.graphics.Typeface
import android.os.Bundle
import android.print.PrintAttributes
import android.print.PrintManager
import android.text.TextUtils
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.view.isVisible
import androidx.lifecycle.lifecycleScope
import com.google.android.material.button.MaterialButton
import java.text.NumberFormat
import java.util.Locale
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import retrofit2.HttpException
import retrofit2.http.GET

internal data class InstituteTariffRow(val student_count: Int, val amount: Long)

internal interface InstituteTariffApi {
    @GET("config/share/tariff")
    suspend fun tariff(): List<InstituteTariffRow>
}

class InstituteTariffActivity : BaseActivity() {
    private val numbers = NumberFormat.getIntegerInstance(Locale.forLanguageTag("fa-IR"))
    private lateinit var rows: LinearLayout
    private lateinit var status: TextView
    private lateinit var retry: MaterialButton
    private lateinit var print: MaterialButton
    private var displayRows = emptyList<Pair<String, String>>()
    private var printView: WebView? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_institute_tariff)
        rows = findViewById(R.id.instituteTariffRows)
        status = findViewById(R.id.instituteTariffStatus)
        retry = findViewById(R.id.instituteTariffRetry)
        print = findViewById(R.id.instituteTariffPrint)
        findViewById<MaterialButton>(R.id.instituteTariffBack).setOnClickListener { finish() }
        retry.setOnClickListener { loadTariff() }
        print.setOnClickListener { printTariff() }
        loadTariff()
    }

    private fun loadTariff() {
        retry.isVisible = false
        print.isEnabled = false
        status.isVisible = true
        status.setText(R.string.institute_tariff_loading)
        rows.removeAllViews()
        displayRows = emptyList()
        lifecycleScope.launch {
            try {
                val tariff = RetrofitClient.getInstance(this@InstituteTariffActivity)
                    .create(InstituteTariffApi::class.java).tariff().sortedBy { it.student_count }
                if (tariff.isEmpty()) {
                    showLoadError(R.string.institute_tariff_empty)
                    return@launch
                }
                displayRows = tariff.map { row ->
                    val count = numbers.format(row.student_count)
                    val label = if (row.student_count == 15) {
                        getString(R.string.institute_tariff_last_count, count)
                    } else count
                    label to numbers.format(row.amount)
                }
                addRow(getString(R.string.institute_tariff_count), getString(R.string.institute_tariff_amount), heading = true)
                displayRows.forEach { (count, amount) -> addRow(count, amount) }
                status.isVisible = false
                print.isEnabled = true
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                val message = if (error is HttpException && error.code() == 404) {
                    R.string.institute_tariff_empty
                } else R.string.institute_tariff_error
                showLoadError(message)
            }
        }
    }

    private fun showLoadError(message: Int) {
        status.setText(message)
        retry.isVisible = true
    }

    private fun addRow(count: String, amount: String, heading: Boolean = false) {
        val row = layoutInflater.inflate(R.layout.item_institute_tariff, rows, false)
        row.findViewById<TextView>(R.id.tariffRowCount).apply {
            text = count
            if (heading) setTypeface(typeface, Typeface.BOLD)
        }
        row.findViewById<TextView>(R.id.tariffRowAmount).apply {
            text = amount
            if (heading) setTypeface(typeface, Typeface.BOLD)
        }
        rows.addView(row)
    }

    private fun printTariff() {
        if (displayRows.isEmpty()) return
        print.isEnabled = false
        val title = getString(R.string.institute_tariff_title)
        val cells = displayRows.joinToString("") { (count, amount) ->
            "<tr><td>${TextUtils.htmlEncode(count)}</td><td>${TextUtils.htmlEncode(amount)}</td></tr>"
        }
        val html = """
            <!doctype html><html lang="fa" dir="rtl"><head><meta charset="UTF-8">
            <style>
            body{font-family:sans-serif;margin:16mm;color:#111} table{width:100%;border-collapse:collapse}
            th,td{border:1px solid #666;text-align:center;padding:5px} tr{break-inside:avoid}
            </style></head><body><h1>${TextUtils.htmlEncode(title)}</h1>
            <p>${TextUtils.htmlEncode(getString(R.string.institute_tariff_intro))}</p>
            <table><thead><tr><th>${TextUtils.htmlEncode(getString(R.string.institute_tariff_count))}</th>
            <th>${TextUtils.htmlEncode(getString(R.string.institute_tariff_amount))}</th></tr></thead>
            <tbody>$cells</tbody></table></body></html>
        """.trimIndent()
        printView?.destroy()
        val web = WebView(this)
        printView = web
        web.webViewClient = object : WebViewClient() {
            override fun onPageFinished(view: WebView, url: String) {
                if (printView !== view || isFinishing || isDestroyed) return
                view.webViewClient = WebViewClient()
                val manager = getSystemService(Context.PRINT_SERVICE) as PrintManager
                manager.print(title, view.createPrintDocumentAdapter(title), PrintAttributes.Builder()
                    .setMediaSize(PrintAttributes.MediaSize.ISO_A4).build())
                print.isEnabled = true
            }
        }
        web.loadDataWithBaseURL(null, html, "text/html", "UTF-8", null)
    }

    override fun onDestroy() {
        printView?.destroy()
        printView = null
        super.onDestroy()
    }
}
