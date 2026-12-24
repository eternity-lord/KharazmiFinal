package com.example.kharazmiadmin

import android.content.Context
import android.graphics.Color
import android.graphics.pdf.PdfDocument
import android.text.Layout
import android.text.StaticLayout
import android.text.TextDirectionHeuristics
import android.text.TextPaint
import androidx.core.content.res.ResourcesCompat
import java.io.ByteArrayOutputStream

/** Android provides real shaping and bidirectional layout for Persian text. */
internal object AnalyticalPdf {
    fun render(context: Context, lines: List<String>): ByteArray {
        val pdf = PdfDocument()
        try {
            val margin = 38
            val width = 595
            val height = 842
            val paint = TextPaint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply {
                textSize = 12f
                color = Color.BLACK
                typeface = ResourcesCompat.getFont(context, R.font.vazirmatn_regular)
            }
            var pageNumber = 1
            var page = pdf.startPage(PdfDocument.PageInfo.Builder(width, height, pageNumber).create())
            var y = margin
            fun finishPage() {
                page.canvas.drawText(pageNumber.toString(), margin.toFloat(), (height - 18).toFloat(), paint)
                pdf.finishPage(page)
            }
            for (line in lines) {
                val layout = StaticLayout.Builder.obtain(line, 0, line.length, paint, width - 2 * margin)
                    .setAlignment(Layout.Alignment.ALIGN_NORMAL).setTextDirection(TextDirectionHeuristics.RTL)
                    .setIncludePad(false).build()
                var fromLine = 0
                while (fromLine < layout.lineCount) {
                    var toLine = fromLine
                    val origin = layout.getLineTop(fromLine)
                    while (toLine < layout.lineCount && y + layout.getLineBottom(toLine) - origin <= height - margin) toLine++
                    if (toLine > fromLine) {
                        val used = layout.getLineBottom(toLine - 1) - origin
                        page.canvas.save()
                        page.canvas.clipRect(margin, y, width - margin, y + used)
                        page.canvas.translate(margin.toFloat(), (y - origin).toFloat())
                        layout.draw(page.canvas)
                        page.canvas.restore()
                        y += used + 5
                        fromLine = toLine
                    }
                    if (fromLine < layout.lineCount) {
                        finishPage()
                        page = pdf.startPage(PdfDocument.PageInfo.Builder(width, height, ++pageNumber).create())
                        y = margin
                    }
                }
            }
            finishPage()
            return ByteArrayOutputStream().use { output -> pdf.writeTo(output); output.toByteArray() }
        } finally {
            pdf.close()
        }
    }
}
