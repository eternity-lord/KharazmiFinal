package com.example.kharazmiadmin

import android.content.ActivityNotFoundException
import android.content.ClipData
import android.content.ContentValues
import android.content.DialogInterface
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.pdf.PdfDocument
import android.graphics.pdf.PdfRenderer
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.text.Layout
import android.text.StaticLayout
import android.text.TextDirectionHeuristics
import android.text.TextPaint
import android.widget.Button
import android.widget.ImageView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.annotation.RequiresApi
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import java.io.ByteArrayOutputStream
import java.io.IOException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Save and then open the same document. SDK 24–28 use the system document picker. */
internal class ReceiptPdfAction(private val activity: AppCompatActivity) {
    private var pendingDocument: ByteArray? = null
    private val createDocument = activity.registerForActivityResult(ActivityResultContracts.CreateDocument(PDF_TYPE)) { uri ->
        val pdf = pendingDocument
        pendingDocument = null
        if (uri != null && pdf != null) activity.lifecycleScope.launch {
            try {
                withContext(Dispatchers.IO) { writeDocument(uri, pdf) }
                openSavedDocument(uri, false)
            } catch (e: CancellationException) { throw e }
            catch (_: Exception) { toast(R.string.receipt_pdf_save_failed) }
        }
    }

    fun bind(button: Button, fileName: String, lines: suspend () -> List<String>) {
        button.setOnClickListener {
            if (pendingDocument != null) return@setOnClickListener
            button.isEnabled = false
            activity.lifecycleScope.launch {
                try {
                    val text = lines().joinToString("\n")
                    val pdf = withContext(Dispatchers.Default) { renderPdf(text) }
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                        val uri = withContext(Dispatchers.IO) { saveToDownloads(fileName, pdf) }
                        openSavedDocument(uri, true)
                    } else {
                        pendingDocument = pdf
                        createDocument.launch(fileName)
                    }
                } catch (e: CancellationException) { throw e }
                catch (_: Exception) {
                    pendingDocument = null
                    toast(R.string.receipt_pdf_save_failed)
                } finally { button.isEnabled = true }
            }
        }
    }

    @RequiresApi(Build.VERSION_CODES.Q)
    private fun saveToDownloads(fileName: String, pdf: ByteArray): Uri {
        val resolver = activity.contentResolver
        val values = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, fileName)
            put(MediaStore.MediaColumns.MIME_TYPE, PDF_TYPE)
            put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS)
            put(MediaStore.MediaColumns.IS_PENDING, 1)
        }
        val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values) ?: throw IOException("Could not create PDF")
        try {
            writeDocument(uri, pdf)
            val done = ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING, 0) }
            if (resolver.update(uri, done, null, null) != 1) throw IOException("Could not publish PDF")
            return uri
        } catch (e: Exception) {
            runCatching { resolver.delete(uri, null, null) }
            throw e
        }
    }

    private fun writeDocument(uri: Uri, pdf: ByteArray) {
        val stream = activity.contentResolver.openOutputStream(uri, "w") ?: throw IOException("No output stream")
        stream.use { it.write(pdf) }
    }

    private fun openSavedDocument(uri: Uri, inDownloads: Boolean) {
        val view = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, PDF_TYPE)
            clipData = ClipData.newRawUri(null, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        try {
            activity.startActivity(view)
            toast(if (inDownloads) R.string.receipt_pdf_saved_downloads else R.string.receipt_pdf_saved)
        } catch (_: ActivityNotFoundException) { openInApp(uri) }
        catch (_: SecurityException) { openInApp(uri) }
    }

    private fun openInApp(uri: Uri) {
        val image = ImageView(activity).apply {
            adjustViewBounds = true
            contentDescription = activity.getString(R.string.receipt_pdf_preview)
        }
        val dialog = AlertDialog.Builder(activity).setTitle(R.string.receipt_pdf_preview).setView(image)
            .setNegativeButton(R.string.common_ok, null).setNeutralButton(R.string.receipt_pdf_previous, null)
            .setPositiveButton(R.string.receipt_pdf_next, null).create()
        dialog.show()
        val previous = dialog.getButton(DialogInterface.BUTTON_NEUTRAL)
        val next = dialog.getButton(DialogInterface.BUTTON_POSITIVE)
        var current = 0
        fun showPage(index: Int) {
            previous.isEnabled = false
            next.isEnabled = false
            activity.lifecycleScope.launch {
                try {
                    val (bitmap, count) = withContext(Dispatchers.IO) { renderPreview(uri, index) }
                    if (!dialog.isShowing) return@launch
                    current = index
                    image.setImageBitmap(bitmap)
                    dialog.setTitle(activity.getString(R.string.receipt_pdf_page, index + 1, count))
                    previous.isEnabled = index > 0
                    next.isEnabled = index + 1 < count
                } catch (e: CancellationException) { throw e }
                catch (_: Exception) {
                    if (dialog.isShowing) {
                        dialog.dismiss()
                        toast(R.string.receipt_pdf_saved_cannot_open)
                    }
                }
            }
        }
        previous.setOnClickListener { showPage(current - 1) }
        next.setOnClickListener { showPage(current + 1) }
        showPage(0)
    }

    private fun renderPreview(uri: Uri, index: Int): Pair<Bitmap, Int> {
        val fd = activity.contentResolver.openFileDescriptor(uri, "r") ?: throw IOException("No PDF descriptor")
        val renderer = try { PdfRenderer(fd) } catch (e: Exception) { fd.close(); throw e }
        try {
            val page = renderer.openPage(index)
            try {
                val bitmap = Bitmap.createBitmap(page.width * 2, page.height * 2, Bitmap.Config.ARGB_8888)
                bitmap.eraseColor(Color.WHITE)
                page.render(bitmap, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                return bitmap to renderer.pageCount
            } finally { page.close() }
        } finally { renderer.close() }
    }

    private fun renderPdf(text: String): ByteArray {
        val layout = StaticLayout.Builder.obtain(text, 0, text.length, TextPaint().apply {
            isAntiAlias = true
            color = Color.BLACK
            textSize = 12f
        }, PAGE_WIDTH - 2 * MARGIN).setAlignment(Layout.Alignment.ALIGN_NORMAL)
            .setTextDirection(TextDirectionHeuristics.RTL).setLineSpacing(5f, 1f).build()
        val pdf = PdfDocument()
        try {
            var line = 0
            var pageNumber = 1
            while (line < layout.lineCount) {
                val top = layout.getLineTop(line)
                var next = line + 1
                while (next < layout.lineCount && layout.getLineTop(next + 1) - top <= PAGE_HEIGHT - 2 * MARGIN) next++
                val page = pdf.startPage(PdfDocument.PageInfo.Builder(PAGE_WIDTH, PAGE_HEIGHT, pageNumber++).create())
                try {
                    val canvas = page.canvas
                    canvas.drawColor(Color.WHITE)
                    canvas.clipRect(MARGIN, MARGIN, PAGE_WIDTH - MARGIN, MARGIN + layout.getLineTop(next) - top)
                    canvas.translate(MARGIN.toFloat(), (MARGIN - top).toFloat())
                    layout.draw(canvas)
                } finally { pdf.finishPage(page) }
                line = next
            }
            return ByteArrayOutputStream().use { pdf.writeTo(it); it.toByteArray() }
        } finally { pdf.close() }
    }

    private fun toast(message: Int) = Toast.makeText(activity, message, Toast.LENGTH_LONG).show()

    private companion object {
        const val PDF_TYPE = "application/pdf"
        const val PAGE_WIDTH = 320
        const val PAGE_HEIGHT = 480
        const val MARGIN = 18
    }
}
