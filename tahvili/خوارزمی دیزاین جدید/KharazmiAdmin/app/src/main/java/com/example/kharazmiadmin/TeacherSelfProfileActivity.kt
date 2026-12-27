package com.example.kharazmiadmin

import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import android.os.Bundle
import android.view.View
import android.widget.ImageView
import android.widget.TextView
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.lifecycle.lifecycleScope
import com.bumptech.glide.Glide
import com.bumptech.glide.load.engine.DiskCacheStrategy
import com.google.android.material.button.MaterialButton
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.MediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody
import java.io.ByteArrayOutputStream
import java.util.Calendar

class TeacherSelfProfileActivity : AppearanceActivity() {
    private lateinit var api: TeacherSelfProfileApi
    private lateinit var state: PeopleLoadState
    private lateinit var photo: ImageView
    private lateinit var change: MaterialButton
    private var profile: TeacherSelfProfile? = null
    private var busy = false
    private val pickPhoto = registerForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri != null && profile != null) preview(uri)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val creds = getSharedPreferences("UserCreds", MODE_PRIVATE)
        if ((creds.getString("USER_SUB_ROLE", "") != "teacher" && creds.getString("USER_ROLE", "") != "teacher") ||
            SecureLoginStore.getToken(this).isBlank()) {
            finish()
            return
        }
        setContentView(R.layout.activity_teacher_self_profile)
        findViewById<View>(R.id.btnOpenAppearance).setOnClickListener {
            startActivity(Intent(this, AppearanceSettingsActivity::class.java))
        }
        api = RetrofitClient.getInstance(this).create(TeacherSelfProfileApi::class.java)
        state = PeopleLoadState(this) { loadProfile() }
        photo = findViewById(R.id.selfTeacherPhoto)
        change = findViewById(R.id.btnSelfTeacherChangePhoto)
        change.setOnClickListener {
            if (!busy && profile != null) pickPhoto.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
        }
        loadProfile()
    }

    private fun loadProfile() = work(R.string.teacher_self_load_error, canRetry = true) {
        val value = api.getSelfProfile()
        profile = value
        nameText(R.id.selfTeacherName, value.name)
        nameText(R.id.selfTeacherMobile, value.mobile)
        nameText(R.id.selfTeacherNationalCode, value.national_code)
        val date = JalaliUtils.parseProjectDate(value.birth_date)?.let { day ->
            val (year, month, dateOfMonth) = JalaliUtils.gregorianToJalali(
                day.get(Calendar.YEAR), day.get(Calendar.MONTH) + 1, day.get(Calendar.DAY_OF_MONTH)
            )
            JalaliUtils.formatJalali(year, month, dateOfMonth)
        }
        nameText(R.id.selfTeacherBirth, date)
        findViewById<View>(R.id.selfTeacherDetails).visibility = View.VISIBLE
        bindPhoto(value)
        state.ready()
    }

    private fun nameText(id: Int, value: String?) {
        findViewById<TextView>(id).text = value?.takeIf { it.isNotBlank() } ?: getString(R.string.ds_value_placeholder)
    }

    private fun bindPhoto(value: TeacherSelfProfile) = TeacherAvatar.bind(this, photo, value.teacher_id, value.name)

    private fun preview(uri: Uri) = work(R.string.teacher_self_image_invalid) {
        val bytes = localJpeg(uri)
        val frame = layoutInflater.inflate(R.layout.dialog_teacher_photo_preview, null)
        val image = frame.findViewById<ImageView>(R.id.teacherPhotoPreview)
        val dialog = redesignAlertDialog(this).setTitle(R.string.teacher_self_review)
            .setView(frame)
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(R.string.teacher_self_save) { _, _ -> upload(bytes) }.create()
        dialog.setOnDismissListener { Glide.with(applicationContext).clear(image) }
        dialog.show()
        Glide.with(this).load(bytes).fitCenter().skipMemoryCache(true).diskCacheStrategy(DiskCacheStrategy.NONE).into(image)
        state.ready()
    }

    private suspend fun localJpeg(uri: Uri): ByteArray = withContext(Dispatchers.IO) {
        // Glide decodes at the bounded size and adjusts source orientation before compression.
        val manager = Glide.with(applicationContext)
        val target = manager.asBitmap().load(uri).fitCenter().skipMemoryCache(true)
            .diskCacheStrategy(DiskCacheStrategy.NONE).submit(1280, 1280)
        try {
            val data = ByteArrayOutputStream()
            check(target.get().compress(Bitmap.CompressFormat.JPEG, 90, data))
            data.toByteArray()
        } finally {
            manager.clear(target)
        }
    }

    private fun upload(bytes: ByteArray) = work(R.string.teacher_self_upload_error) {
        val body = RequestBody.create(MediaType.parse("image/jpeg"), bytes)
        api.updateSelfPhoto(MultipartBody.Part.createFormData("file", "avatar.jpg", body))
        profile?.let(::bindPhoto)
        state.show(R.string.teacher_self_saved, canRetry = false)
    }

    private fun work(error: Int, canRetry: Boolean = false, action: suspend () -> Unit) {
        if (busy) return
        busy = true
        change.isEnabled = false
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
                change.isEnabled = profile != null
            }
        }
    }
}
