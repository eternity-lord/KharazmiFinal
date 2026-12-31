package com.example.kharazmiadmin

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.view.View
import android.view.inputmethod.InputMethodManager
import android.widget.ScrollView
import android.widget.ImageView
import android.widget.Toast
import androidx.lifecycle.lifecycleScope
import com.bumptech.glide.Glide
import com.google.android.material.button.MaterialButton
import com.google.android.material.materialswitch.MaterialSwitch
import com.google.android.material.textfield.TextInputEditText
import com.google.android.material.textfield.TextInputLayout
import com.google.gson.JsonElement
import com.google.gson.JsonNull
import com.google.gson.JsonObject
import com.google.gson.JsonPrimitive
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
    private data class Field(val key: String, val view: Int, val label: Int)
    private val identity = listOf(Field("name", R.id.etName, R.string.redesign_institute_name),
        Field("phone", R.id.etPhone, R.string.redesign_institute_phone),
        Field("official_email", R.id.etEmail, R.string.redesign_institute_email_label),
        Field("address", R.id.etAddress, R.string.redesign_institute_address),
        Field("manager_contact_name", R.id.etInstituteManagerName, R.string.tdash_manager_name),
        Field("manager_contact_phone", R.id.etInstituteManagerPhone, R.string.tdash_manager_phone))
    private val printing = listOf(Field("card_number", R.id.etStatementCard, R.string.iset_statement_card),
        Field("footer_text", R.id.etInstituteFooter, R.string.wave6_footer))
    private val classes = listOf(Field("live_session_max_minutes", R.id.etLiveMaxMinutes, R.string.redesign_institute_minutes))
    private val alerts = listOf(Field("teacher_settlement_alert_days", R.id.etTeacherSettlementAlertDays, R.string.redesign_institute_days))
    private data class Section(val key: String, val label: Int, val button: Int, val fields: List<Field>)
    private val sections = listOf(
        Section("identity", R.string.rebuild_institute_contact, R.id.btnSaveInstituteIdentity, identity),
        Section("print", R.string.rebuild_institute_statement, R.id.btnSaveInstitutePrint, printing),
        Section("classes", R.string.rebuild_institute_limits, R.id.btnSaveInstituteClasses, classes),
        Section("alerts", R.string.wave6_alerts, R.id.btnSaveInstituteAlerts, alerts)
    )
    private lateinit var teacherAccess: MaterialSwitch
    private lateinit var imgLogo: ImageView
    private lateinit var logoAction: MaterialButton
    private lateinit var printPreview: MaterialButton
    private lateinit var state: PeopleLoadState
    private lateinit var api: InstituteSettingsApi
    private var baseline: JsonObject? = null
    private var busy = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (getSharedPreferences("UserCreds", MODE_PRIVATE).getString("USER_SUB_ROLE", null) != "admin" ||
            SecureLoginStore.getToken(this).isBlank()) {
            finish()
            return
        }
        setContentView(R.layout.activity_institute_settings)
        input(printing.first()).setRawInputType(android.text.InputType.TYPE_CLASS_NUMBER)
        imgLogo = findViewById(R.id.imgLogo)
        logoAction = findViewById(R.id.btnInstituteLogo)
        printPreview = findViewById(R.id.btnInstitutePrintPreview)
        teacherAccess = findViewById(R.id.switchInstituteTeachers)
        api = RetrofitClient.getInstance(this).create(InstituteSettingsApi::class.java)
        state = PeopleLoadState(this) { fetchSettings() }
        logoAction.setOnClickListener { if (!busy && baseline != null) showImageSelectDialog() }
        printPreview.setOnClickListener { previewPrint() }
        findViewById<View>(R.id.btnInstituteSectionJump).setOnClickListener { chooseSection() }
        sections.forEach { section -> findViewById<MaterialButton>(section.button).setOnClickListener { reviewSettings(section) } }
        fetchSettings()
    }

    private fun chooseSection() {
        val targets = listOf(
            R.string.rebuild_institute_contact to R.id.instituteSectionIdentity,
            R.string.rebuild_institute_statement to R.id.instituteSectionPrint,
            R.string.rebuild_institute_limits to R.id.instituteSectionClasses,
            R.string.wave6_alerts to R.id.instituteSectionAlerts,
            R.string.rebuild_institute_logo to R.id.instituteSectionLogo,
        )
        currentFocus?.takeIf { it is TextInputEditText }?.let { field ->
            getSystemService(InputMethodManager::class.java)?.hideSoftInputFromWindow(field.windowToken, 0)
            field.clearFocus()
        }
        redesignAlertDialog(this).setTitle(R.string.wave6_jump_section)
            .setItems(targets.map { getString(it.first) }.toTypedArray()) { _, index ->
                val target = findViewById<View>(targets[index].second)
                val scroll = findViewById<ScrollView>(R.id.instituteSettingsScroll)
                scroll.post { scroll.scrollTo(0, target.top) }
            }.setNegativeButton(R.string.common_cancel, null).show()
    }

    private fun modelJson(model: InstituteSettings) = JsonObject().apply {
        addProperty("name", model.name)
        addProperty("phone", model.phone)
        addProperty("address", model.address)
        addProperty("manager_contact_name", model.managerContactName)
        addProperty("manager_contact_phone", model.managerContactPhone)
        addProperty("official_email", model.official_email)
        addProperty("card_number", model.card_number)
        addProperty("footer_text", model.footer_text)
        addProperty("live_session_max_minutes", model.liveSessionMaxMinutes)
        addProperty("teachers_active", model.teachers_active)
        addProperty("teacher_settlement_alert_days", model.teacherSettlementAlertDays)
    }
    private fun JsonObject.field(key: String): JsonElement = get(key) ?: JsonNull.INSTANCE
    private fun JsonElement.text(): String = if (isJsonNull) "" else asString
    private fun input(field: Field): TextInputEditText = findViewById(field.view)

    private fun fetchSettings() = runWork(R.string.iset_load_error, canRetry = true) {
        val data = api.getSettings()
        if (baseline == null) {
            val snapshot = modelJson(data)
            baseline = snapshot
            sections.forEach { bindSection(it, snapshot) }
        }
        // A logo refresh must not replace any section's baseline or draft.
        bindLogo(data.logo_path)
        state.ready()
    }

    private fun bindSection(section: Section, snapshot: JsonObject) {
        section.fields.forEach { field ->
            inputLayout(input(field)).error = null
            input(field).setText(snapshot.field(field.key).text())
        }
        if (section.key == "classes") {
            val value = snapshot.field("teachers_active")
            teacherAccess.isChecked = !value.isJsonNull && value.asBoolean
        }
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

    private fun reviewSettings(section: Section) {
        val original = baseline ?: return
        if (busy) return
        val changes = JsonObject()
        val expected = JsonObject()
        val rows = mutableListOf<String>()
        fun addChange(key: String, value: JsonElement, label: Int) {
            val before = original.field(key)
            expected.add(key, before)
            changes.add(key, value)
            rows.add(getString(R.string.redesign_institute_diff, getString(label), describe(before, key), describe(value, key)))
        }
        section.fields.forEach { field ->
            val view = input(field)
            inputLayout(view).error = null
            val raw = view.text?.toString().orEmpty()
            val before = original.field(field.key)
            if (raw == before.text()) return@forEach
            val value = validateInput(field, raw) ?: return
            if (value != before) addChange(field.key, value, field.label)
        }
        if (section.key == "classes") {
            val before = original.field("teachers_active")
            if (teacherAccess.isChecked != (!before.isJsonNull && before.asBoolean))
                addChange("teachers_active", JsonPrimitive(teacherAccess.isChecked), R.string.wave6_teacher_access)
        }
        if (rows.isEmpty()) { state.show(R.string.redesign_institute_no_changes, canRetry = false); return }
        if (section.key == "classes" && changes.has("teachers_active") && !teacherAccess.isChecked)
            rows.add(getString(R.string.wave6_teacher_access_warning))
        if (section.key == "alerts") rows.add(getString(R.string.wave6_alert_only))
        redesignAlertDialog(this).setTitle(getString(R.string.wave6_section_review, getString(section.label)))
            .setMessage(rows.joinToString("\n\n"))
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(R.string.action_save) { _, _ -> saveSettings(section, changes, expected) }.show()
    }

    private fun describe(value: JsonElement, key: String): String {
        if (value.isJsonNull || value.text().isEmpty()) return getString(R.string.ds_value_placeholder)
        if (key == "teachers_active") return getString(if (value.asBoolean) R.string.wave6_on else R.string.wave6_off)
        return if (key == "card_number") "\u2066${value.asString}\u2069" else value.asString
    }

    private fun validateInput(field: Field, inputText: String): JsonElement? {
        val value = inputText.trim()
        fun invalid(message: Int): JsonElement? {
            showFieldError(input(field), message)
            return null
        }
        return when (field.key) {
            "name" -> if (value.length in 1..120) JsonPrimitive(value) else invalid(R.string.wave6_text_length)
            "address" -> if (value.length in 1..600) JsonPrimitive(value) else invalid(R.string.wave6_text_length)
            "manager_contact_name" -> if (value.length <= 120) JsonPrimitive(value) else invalid(R.string.wave6_text_length)
            "phone", "manager_contact_phone" -> {
                if (field.key == "manager_contact_phone" && value.isEmpty()) return JsonPrimitive("")
                val number = InputValidation.normalizeDigits(value)
                if (number.length <= 40 && number.matches(Regex("[0-9+() -]+")) && number.count { it in '0'..'9' } in 7..20)
                    JsonPrimitive(number) else invalid(R.string.wave6_phone_invalid)
            }
            "official_email" -> if (value.isBlank() || (value.length <= 254 && android.util.Patterns.EMAIL_ADDRESS.matcher(value).matches()))
                JsonPrimitive(value) else invalid(R.string.redesign_institute_email)
            "card_number" -> {
                val card = InputValidation.normalizeStatementCard(value)
                if (InputValidation.isStatementCardValid(card)) JsonPrimitive(card) else invalid(R.string.iset_statement_card_invalid)
            }
            "live_session_max_minutes", "teacher_settlement_alert_days" -> {
                val live = field.key == "live_session_max_minutes"
                val number = InputValidation.normalizeDigits(value).toIntOrNull()
                val max = if (live) 1440 else 3650
                if (number != null && number in 1..max) JsonPrimitive(number)
                else invalid(if (live) R.string.wave6_live_range else R.string.iset_warn_range)
            }
            else -> JsonPrimitive(value)
        }
    }

    private fun previewPrint() {
        if (busy || baseline == null) return
        val cardField = printing.first()
        val card = validateInput(cardField, input(cardField).text?.toString().orEmpty()) ?: return
        val cardLine = if (card.asString.isBlank()) getString(R.string.wave6_preview_card_missing)
            else getString(R.string.wave6_preview_card, describe(card, cardField.key))
        val sample = getString(R.string.wave6_print_sample, input(identity[0]).text, input(identity[1]).text,
            input(identity[3]).text, cardLine, input(printing[1]).text)
        redesignAlertDialog(this).setTitle(R.string.wave6_print_preview).setMessage(sample)
            .setPositiveButton(R.string.btn_dismiss, null).show()
    }

    private fun inputLayout(field: TextInputEditText): TextInputLayout =
        generateSequence(field.parent) { it.parent }.filterIsInstance<TextInputLayout>().first()

    private fun showFieldError(field: TextInputEditText, message: Int) {
        inputLayout(field).error = getString(message)
        field.requestFocus()
    }

    private fun saveSettings(section: Section, changes: JsonObject, expected: JsonObject) = runWork(R.string.iset_save_error) {
        val patch = JsonObject().apply { add("changes", changes); add("expected", expected) }
        val result = try {
            api.updateSection(section.key, RequestBody.create(MediaType.parse("application/json"), patch.toString()))
        } catch (error: retrofit2.HttpException) {
            if (error.code() != 409) throw error
            state.show(R.string.wave6_conflict, canRetry = false)
            redesignAlertDialog(this).setTitle(section.label).setMessage(R.string.wave6_conflict)
                .setNegativeButton(R.string.common_cancel, null)
                .setPositiveButton(R.string.wave6_reload_section) { _, _ -> refreshSection(section) }.show()
            return@runWork
        }
        val current = baseline ?: return@runWork
        result.values.entrySet().forEach { (key, value) -> current.add(key, value) }
        bindSection(section, current)
        invalidateSettings()
        state.show(R.string.wave6_section_saved, canRetry = false)
    }

    private fun refreshSection(section: Section) = runWork(R.string.iset_load_error) {
        val remote = modelJson(api.getSettings())
        val current = baseline ?: return@runWork
        section.fields.forEach { current.add(it.key, remote.field(it.key)) }
        if (section.key == "classes") current.add("teachers_active", remote.field("teachers_active"))
        bindSection(section, current)
        state.ready()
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
        val controls = sections.flatMap { section -> section.fields.map(::input) + findViewById<MaterialButton>(section.button) } +
            listOf(teacherAccess, printPreview, logoAction)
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
