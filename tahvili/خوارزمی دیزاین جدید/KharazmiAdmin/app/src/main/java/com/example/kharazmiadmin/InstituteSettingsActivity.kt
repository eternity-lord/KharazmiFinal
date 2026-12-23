package com.example.kharazmiadmin

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.widget.ImageView
import android.widget.Toast
import androidx.lifecycle.lifecycleScope
import com.bumptech.glide.Glide
import com.google.android.material.button.MaterialButton
import com.google.android.material.textfield.TextInputEditText
import com.google.android.material.textfield.TextInputLayout
import com.google.gson.JsonNull
import com.google.gson.JsonObject
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.MediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody
import java.io.ByteArrayOutputStream

class InstituteSettingsActivity : BaseActivity() {
    private lateinit var etName: TextInputEditText
    private lateinit var etPhone: TextInputEditText
    private lateinit var etEmail: TextInputEditText
    private lateinit var etAddress: TextInputEditText
    private lateinit var etStatementCard: TextInputEditText
    private lateinit var etLiveMaxMinutes: TextInputEditText
    private lateinit var etTeacherSettlementAlertDays: TextInputEditText
    private lateinit var imgLogo: ImageView
    private lateinit var logoAction: MaterialButton
    private lateinit var btnSave: MaterialButton
    private lateinit var state: PeopleLoadState
    private lateinit var api: InstituteSettingsApi
    private var baseline: InstituteSettings? = null
    private var busy = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_institute_settings)
        etName = findViewById(R.id.etName)
        etPhone = findViewById(R.id.etPhone)
        etEmail = findViewById(R.id.etEmail)
        etAddress = findViewById(R.id.etAddress)
        etStatementCard = findViewById(R.id.etStatementCard)
        // Numeric keyboard without filtering Persian digits pasted into the text field.
        etStatementCard.setRawInputType(android.text.InputType.TYPE_CLASS_NUMBER)
        etLiveMaxMinutes = findViewById(R.id.etLiveMaxMinutes)
        etTeacherSettlementAlertDays = findViewById(R.id.etTeacherSettlementAlertDays)
        imgLogo = findViewById(R.id.imgLogo)
        logoAction = findViewById(R.id.btnInstituteLogo)
        btnSave = findViewById(R.id.btnSave)
        api = RetrofitClient.getInstance(this).create(InstituteSettingsApi::class.java)
        state = PeopleLoadState(this) { fetchSettings(preserveEdits = baseline != null) }
        logoAction.setOnClickListener { if (!busy && baseline != null) showImageSelectDialog() }
        btnSave.setOnClickListener { reviewSettings() }
        fetchSettings()
    }

    private fun fetchSettings(preserveEdits: Boolean = false) = runWork(R.string.iset_load_error, canRetry = true) {
        val data = api.getSettings()
        baseline = data
        if (!preserveEdits) {
            etName.setText(data.name)
            etPhone.setText(data.phone)
            etEmail.setText(data.official_email.orEmpty())
            etAddress.setText(data.address)
            etStatementCard.setText(InputValidation.normalizeStatementCard(data.card_number.orEmpty())
                .takeIf(InputValidation::isStatementCardValid).orEmpty())
            etLiveMaxMinutes.setText(data.liveSessionMaxMinutes?.toString().orEmpty())
            etTeacherSettlementAlertDays.setText(data.teacherSettlementAlertDays?.toString().orEmpty())
        }
        bindLogo(data.logo_path)
        state.ready()
    }

    private fun bindLogo(path: String?) {
        if (path.isNullOrBlank()) {
            Glide.with(this).clear(imgLogo)
            imgLogo.setImageResource(android.R.drawable.sym_def_app_icon)
            return
        }
        val base = RetrofitClient.getInstance(this).baseUrl().toString()
        val thumb = com.bumptech.glide.load.model.GlideUrl(base + "uploads/profiles/" + path,
            com.bumptech.glide.load.model.LazyHeaders.Builder()
                .addHeader("Authorization", "Bearer ${SecureLoginStore.getToken(this)}").build())
        Glide.with(this).load(thumb).placeholder(android.R.drawable.sym_def_app_icon)
            .error(android.R.drawable.sym_def_app_icon).fitCenter().into(imgLogo)
    }

    private fun reviewSettings() {
        val original = baseline ?: return
        if (busy) return
        val name = etName.text.toString().trim()
        val phone = InputValidation.normalizeDigits(etPhone.text.toString())
        val email = etEmail.text.toString().trim()
        val address = etAddress.text.toString().trim()
        val card = InputValidation.normalizeStatementCard(etStatementCard.text.toString())
        formFields().forEach { inputLayout(it).error = null }
        val liveText = InputValidation.normalizeDigits(etLiveMaxMinutes.text.toString())
        val settlementText = InputValidation.normalizeDigits(etTeacherSettlementAlertDays.text.toString())
        val live = liveText.toIntOrNull()
        val settlement = settlementText.toIntOrNull()
        when {
            name.isEmpty() -> { showFieldError(etName, R.string.redesign_institute_required); return }
            phone.isEmpty() -> { showFieldError(etPhone, R.string.redesign_institute_required); return }
            address.isEmpty() -> { showFieldError(etAddress, R.string.redesign_institute_required); return }
            email.isNotEmpty() && !android.util.Patterns.EMAIL_ADDRESS.matcher(email).matches() -> {
                showFieldError(etEmail, R.string.redesign_institute_email); return
            }
            !InputValidation.isStatementCardValid(card) -> { showFieldError(etStatementCard, R.string.iset_statement_card_invalid); return }
            (liveText.isNotBlank() || original.liveSessionMaxMinutes != null) && (live == null || live <= 0) -> { showFieldError(etLiveMaxMinutes, R.string.redesign_institute_live_invalid); return }
            (settlementText.isNotBlank() || original.teacherSettlementAlertDays != null) && (settlement == null || settlement !in 1..3650) -> { showFieldError(etTeacherSettlementAlertDays, R.string.iset_warn_range); return }
        }
        val next = original.copy(name = name, phone = phone, address = address, official_email = email,
            card_number = card, liveSessionMaxMinutes = live, teacherSettlementAlertDays = settlement)
        val missing = getString(R.string.ds_value_placeholder)
        val rows = buildList {
            fun diff(label: String, before: String?, after: String?) {
                if (before.orEmpty() != after.orEmpty()) add(getString(R.string.redesign_institute_diff, label,
                    before?.takeIf { it.isNotBlank() } ?: missing, after?.takeIf { it.isNotBlank() } ?: missing))
            }
            diff(getString(R.string.redesign_institute_name), original.name, next.name)
            diff(getString(R.string.redesign_institute_phone), original.phone, next.phone)
            diff(getString(R.string.redesign_institute_address), original.address, next.address)
            fun cardForReview(value: String?) = InputValidation.normalizeStatementCard(value.orEmpty())
                .takeIf { it.isNotBlank() && InputValidation.isStatementCardValid(it) }?.let { "\u2066$it\u2069" }
            diff(getString(R.string.iset_statement_card), cardForReview(original.card_number), cardForReview(next.card_number))
            diff(getString(R.string.redesign_institute_email_label), original.official_email, next.official_email)
            diff(getString(R.string.redesign_institute_minutes), original.liveSessionMaxMinutes?.toString(), live?.toString())
            diff(getString(R.string.redesign_institute_days), original.teacherSettlementAlertDays?.toString(), settlement?.toString())
        }
        if (rows.isEmpty()) { state.show(R.string.redesign_institute_no_changes, canRetry = false); return }
        redesignAlertDialog(this).setTitle(R.string.redesign_institute_review)
            .setMessage(rows.joinToString("\n\n"))
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(R.string.action_save) { _, _ -> if (baseline == original) saveSettings(next) }.show()
    }

    private fun formFields() = listOf(etName, etPhone, etEmail, etAddress, etStatementCard,
        etLiveMaxMinutes, etTeacherSettlementAlertDays)

    private fun inputLayout(field: TextInputEditText): TextInputLayout =
        generateSequence(field.parent) { it.parent }.filterIsInstance<TextInputLayout>().first()

    private fun showFieldError(field: TextInputEditText, message: Int) {
        inputLayout(field).error = getString(message)
        field.requestFocus()
    }

    private fun saveSettings(data: InstituteSettings) = runWork(R.string.iset_save_error) {
        // The current server gives omitted fields defaults; explicitly leave unrelated settings unchanged.
        val patch = JsonObject().apply {
            addProperty("name", data.name)
            addProperty("phone", data.phone)
            addProperty("official_email", data.official_email.orEmpty())
            addProperty("address", data.address)
            addProperty("live_session_max_minutes", data.liveSessionMaxMinutes)
            addProperty("teacher_settlement_alert_days", data.teacherSettlementAlertDays)
            addProperty("card_number", data.card_number.orEmpty())
            listOf("footer_text", "manager_mobile_1", "manager_mobile_2", "card_number_1",
                "card_holder_1", "card_number_2", "card_holder_2", "teachers_active").forEach { add(it, JsonNull.INSTANCE) }
        }
        api.updateSettings(RequestBody.create(MediaType.parse("application/json"), patch.toString()))
        baseline = data
        invalidateSettings()
        state.show(R.string.redesign_institute_saved, canRetry = false)
    }

    // --- مدیریت بارگذاری لوگو ---
    private fun showImageSelectDialog() {
        val options = arrayOf(getString(R.string.iset_opt_camera), getString(R.string.iset_opt_gallery))
        redesignAlertDialog(this)
            .setTitle(getString(R.string.iset_logo_title))
            .setItems(options) { _, which ->
                if (busy || baseline == null) return@setItems
                if (which == 0) {
                    if (checkSelfPermission(android.Manifest.permission.CAMERA) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                        requestPermissions(arrayOf(android.Manifest.permission.CAMERA), 101)
                    } else {
                        openCamera()
                    }
                } else {
                    openGallery()
                }
            }
            .show()
    }

    private fun openGallery() {
        val intent = Intent(Intent.ACTION_PICK)
        intent.type = "image/*"
        startActivityForResult(intent, 201)
    }

    private fun openCamera() {
        val intent = Intent(android.provider.MediaStore.ACTION_IMAGE_CAPTURE)
        startActivityForResult(intent, 202)
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == 101 && grantResults.isNotEmpty() && grantResults[0] == android.content.pm.PackageManager.PERMISSION_GRANTED) {
            openCamera()
        } else {
            Toast.makeText(this, getString(R.string.iset_no_camera), Toast.LENGTH_SHORT).show()
        }
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (resultCode == RESULT_OK) {
            if (requestCode == 201) { // Gallery
                val uri = data?.data
                if (uri != null) {
                    uploadImageUri(uri)
                }
            } else if (requestCode == 202) { // Camera
                val bitmap = data?.extras?.get("data") as? android.graphics.Bitmap
                if (bitmap != null) {
                    uploadImageBitmap(bitmap)
                }
            }
        }
    }

    private fun uploadImageUri(uri: Uri) {
        val type = contentResolver.getType(uri)
        val ext = when (type) {
            "image/jpeg" -> "jpg"
            "image/png" -> "png"
            "image/webp" -> "webp"
            else -> { state.show(R.string.redesign_institute_logo_format, canRetry = false); return }
        }
        reviewLogo {
            val contents = withContext(Dispatchers.IO) {
                contentResolver.openInputStream(uri)?.use { input ->
                    val output = ByteArrayOutputStream()
                    val buffer = ByteArray(8192)
                    while (true) {
                        ensureActive()
                        val size = input.read(buffer)
                        if (size < 0) break
                        if (output.size() + size > 5 * 1024 * 1024) return@withContext null
                        output.write(buffer, 0, size)
                    }
                    output.toByteArray()
                }
            }
            if ((contents == null || contents.isEmpty())) state.show(R.string.redesign_institute_logo_format, canRetry = false)
            else uploadLogo(contents, ext, type.orEmpty())
        }
    }

    private fun uploadImageBitmap(bitmap: android.graphics.Bitmap) = reviewLogo {
        val contents = withContext(Dispatchers.IO) {
            ByteArrayOutputStream().use { output ->
                if (bitmap.compress(android.graphics.Bitmap.CompressFormat.JPEG, 90, output)) output.toByteArray() else null
            }
        }
        if ((contents == null || contents.isEmpty()) || contents.size > 5 * 1024 * 1024)
            state.show(R.string.redesign_institute_logo_format, canRetry = false)
        else uploadLogo(contents, "jpg", "image/jpeg")
    }

    private fun reviewLogo(action: suspend () -> Unit) {
        if (busy || baseline == null) return
        redesignAlertDialog(this).setTitle(R.string.iset_logo_title)
            .setMessage(R.string.redesign_institute_logo_replace)
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(R.string.action_save) { _, _ -> runWork(R.string.iset_upload_error, action = action) }.show()
    }

    private suspend fun uploadLogo(contents: ByteArray, ext: String, mime: String) {
        val part = MultipartBody.Part.createFormData("file", "institute-logo.$ext", RequestBody.create(MediaType.parse(mime), contents))
        api.uploadLogo(part)
        invalidateSettings()
        try {
            // Update only the logo; do not overwrite unfinished text edits.
            val path = api.getSettings().logo_path
            baseline = baseline?.copy(logo_path = path)
            bindLogo(path)
            state.show(R.string.redesign_institute_logo_saved, canRetry = false)
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (_: Exception) {
            state.failed(R.string.redesign_institute_logo_refresh_error)
        }
    }

    private fun invalidateSettings() {
        CacheManager.clear(this, "institute_settings")
        CacheManager.clearByPrefix(this, "today_summary_admin_")
    }

    private fun runWork(error: Int, canRetry: Boolean = false, action: suspend () -> Unit) {
        if (busy) return
        busy = true
        val controls = formFields() + listOf(btnSave, logoAction)
        controls.forEach { it.isEnabled = false }
        state.loading()
        lifecycleScope.launch {
            try {
                action()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                state.show(error, canRetry)
            } finally {
                busy = false
                controls.forEach { it.isEnabled = baseline != null }
            }
        }
    }
}
