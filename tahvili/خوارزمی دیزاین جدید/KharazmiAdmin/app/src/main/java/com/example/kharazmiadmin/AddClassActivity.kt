package com.example.kharazmiadmin

import android.content.Intent
import android.os.Bundle
import android.widget.ArrayAdapter
import android.widget.AutoCompleteTextView
import android.widget.Button
import android.widget.ListView
import android.widget.TextView
import android.view.View
import android.widget.Toast
import androidx.core.widget.doAfterTextChanged
import androidx.lifecycle.lifecycleScope
import com.google.android.material.textfield.TextInputEditText
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST


class AddClassActivity : BaseActivity() {

    private var selectedTeacherId: Int = -1
    private data class TeacherChoice(val id: Int, val label: String) {
        override fun toString(): String = label
    }
    private var teachers: List<TeacherChoice>? = null
    private var loadingTeachers = false
    private var selectedColor: String = "#FFFFFF"

    // ✅ متغیر برای تشخیص اینکه آیا ادمین دارد کلاس می‌سازد یا معلم
    private var isAdminMode: Boolean = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_add_class)

        // ✅ دریافت وضعیت ادمین از صفحه قبل
        isAdminMode = intent.getBooleanExtra("IS_ADMIN_MODE", false)

        setupDropdowns()
        setupColorPicker()

        val autoTeacherId = intent.getIntExtra("AUTO_TEACHER_ID", -1)
        val autoTeacherName = intent.getStringExtra("AUTO_TEACHER_NAME")

        val teacherPicker = findViewById<Button>(R.id.btnPickClassTeacher)
        if (autoTeacherId != -1) {
            selectedTeacherId = autoTeacherId
            teacherPicker.text = autoTeacherName ?: getString(R.string.common_person_unknown)
            teacherPicker.isEnabled = false
        } else {
            teacherPicker.setOnClickListener {
                teachers?.let(::showTeacherPicker) ?: fetchTeachers(teacherPicker)
            }
        }

        findViewById<Button>(R.id.btnSubmitClass).setOnClickListener {
            submitClass()
        }
    }

    private fun setupDropdowns() {
        val grades = arrayOf("اول ", "دوم ", "سوم ", "چهارم ", "پنجم ", "ششم ",
            "هفتم", "هشتم", "نهم",
            "دهم", "یازدهم", "دوازدهم",
            "کنکور", "فارغ‌التحصیل", "مشاوره", "آزمون", "سایر")
        findViewById<AutoCompleteTextView>(R.id.acGrade).setAdapter(ArrayAdapter(this, android.R.layout.simple_dropdown_item_1line, grades))

        val eduTypes = arrayOf("تقویتی", "تیزهوشان", "کنکور", "المپیاد")
        findViewById<AutoCompleteTextView>(R.id.acEduType).setAdapter(ArrayAdapter(this, android.R.layout.simple_dropdown_item_1line, eduTypes))
    }

    private fun setupColorPicker() {
        val btnColor = findViewById<Button>(R.id.btnColorPicker)
        btnColor.setOnClickListener {
            val colors = arrayOf(getString(R.string.aclass_color_white), getString(R.string.aclass_color_green), getString(R.string.aclass_color_blue), getString(R.string.aclass_color_yellow))
            val colorCodes = arrayOf("#FFFFFF", "#E8F5E9", "#E3F2FD", "#FFFDE7")

            redesignAlertDialog(this)
                .setTitle(getString(R.string.aclass_color_title))
                .setItems(colors) { _, which ->
                    selectedColor = colorCodes[which]
                    btnColor.backgroundTintList = android.content.res.ColorStateList.valueOf(android.graphics.Color.parseColor(selectedColor))
                }
                .show()
        }
    }

    private fun fetchTeachers(picker: Button) {
        if (loadingTeachers) return
        loadingTeachers = true
        picker.isEnabled = false
        val api = RetrofitClient.getInstance(this).create(AddClassApi::class.java)
        lifecycleScope.launch {
            try {
                val choices = withContext(Dispatchers.IO) { api.getTeachers() }.map { teacher ->
                    TeacherChoice(teacher.id, "${teacher.first_name.orEmpty()} ${teacher.last_name.orEmpty()}"
                        .trim().ifEmpty { getString(R.string.common_person_unknown) })
                }
                teachers = choices
                showTeacherPicker(choices)
            } catch (cancelled: kotlinx.coroutines.CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                showTeacherPickerMessage(R.string.common_list_error)
            } finally {
                loadingTeachers = false
                picker.isEnabled = true
            }
        }
    }

    private fun showTeacherPickerMessage(message: Int) {
        redesignAlertDialog(this)
            .setTitle(R.string.rebuild_class_teacher)
            .setMessage(message)
            .setPositiveButton(R.string.common_cancel, null)
            .show()
    }

    private fun showTeacherPicker(choices: List<TeacherChoice>) {
        if (choices.isEmpty()) {
            showTeacherPickerMessage(R.string.aclass_no_teachers)
            return
        }
        val content = layoutInflater.inflate(R.layout.dialog_pick_class_teacher, null)
        val input = content.findViewById<TextInputEditText>(R.id.etClassTeacherSearch)
        val list = content.findViewById<ListView>(R.id.lvClassTeachers)
        val empty = content.findViewById<TextView>(R.id.tvClassTeachersEmpty)
        val adapter = ArrayAdapter<TeacherChoice>(this, android.R.layout.simple_list_item_1, mutableListOf())
        list.adapter = adapter
        list.emptyView = empty
        fun render(query: String) {
            adapter.clear()
            adapter.addAll(choices.filter { it.label.contains(query.trim(), ignoreCase = true) })
        }
        render("")
        input.doAfterTextChanged { render(it?.toString().orEmpty()) }
        val dialog = redesignAlertDialog(this)
            .setTitle(R.string.rebuild_class_teacher)
            .setView(content)
            .setNegativeButton(R.string.common_cancel, null)
            .create()
        list.setOnItemClickListener { _, _, position, _ ->
            val teacher = adapter.getItem(position) ?: return@setOnItemClickListener
            selectedTeacherId = teacher.id
            findViewById<Button>(R.id.btnPickClassTeacher).apply {
                text = teacher.label
                error = null
            }
            dialog.dismiss()
        }
        dialog.show()
    }

    private fun submitClass() {
        val titleField = findViewById<TextInputEditText>(R.id.etClassTitle)
        val title = titleField.text.toString()
        val perStudentField = findViewById<TextInputEditText>(R.id.etTeacherPrice)
        val totalField = findViewById<TextInputEditText>(R.id.etTeacherSessionTotal)
        val priceStr = perStudentField.text.toString().trim()
        val totalStr = totalField.text.toString().trim()

        if (title.isEmpty()) {
            titleField.error = getString(R.string.redesign_create_class_missing_title)
            titleField.requestFocus()
            return
        }
        if (selectedTeacherId == -1) {
            findViewById<Button>(R.id.btnPickClassTeacher).apply {
                error = getString(R.string.redesign_create_class_missing_teacher)
                requestFocus()
            }
            return
        }

        // FIX: Bug 22 - reject negatives, malformed numbers and overflow without NumberFormatException.
        val price = InputValidation.nonNegativeAmount(priceStr)
        val total = InputValidation.nonNegativeAmount(totalStr)
        if (priceStr.isNotEmpty() && totalStr.isNotEmpty()) {
            totalField.error = getString(R.string.aclass_teacher_price_choose_one)
            return
        }
        if (priceStr.isNotEmpty() && price == null) {
            perStudentField.error = getString(R.string.aclass_price_error)
            return
        }
        if (totalStr.isNotEmpty() && total == null) {
            totalField.error = getString(R.string.aclass_price_error)
            return
        }

        val data = ClassSubmitData(
            title = title,
            code = "", // سرور به صورت خودکار کد ترتیبی ۶ رقمی اختصاص خواهد داد
            teacher_id = selectedTeacherId,
            education_type = findViewById<AutoCompleteTextView>(R.id.acEduType).text.toString(),
            grade_level = findViewById<AutoCompleteTextView>(R.id.acGrade).text.toString(),
            gender_type = "", // جنسیت با نخستین ثبت‌نام دارای جنسیت مشخص تعیین می‌شود.
            days_of_week = "نامشخص",
            class_time = "نامشخص",
            teacher_session_price = price,
            teacher_session_total = total,
            bg_color = selectedColor,
            is_admin_created = isAdminMode
        )

        val retrofit = RetrofitClient.getInstance(this)
        val api = retrofit.create(AddClassApi::class.java)

        val submit = findViewById<Button>(R.id.btnSubmitClass)
        fun executeSubmit(override: Boolean) {
            if (!submit.isEnabled) return
            submit.isEnabled = false
            // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
            lifecycleScope.launch(Dispatchers.IO) {
                try {
                    val response = api.createClass(data, override)
                    withContext(Dispatchers.Main) {
                        if (response.status == "warning") {
                            redesignAlertDialog(this@AddClassActivity)
                                .setTitle(getString(R.string.aclass_conflict_title))
                                .setMessage(getString(R.string.aclass_conflict_msg, response.message))
                                .setPositiveButton(getString(R.string.invoice_confirm_yes)) { _, _ ->
                                    submit.isEnabled = true
                                    executeSubmit(override = true)
                                }
                                .setNegativeButton(R.string.action_cancel) { _, _ -> submit.isEnabled = true }
                                .setOnCancelListener { submit.isEnabled = true }
                                .show()
                        } else {
                            check(response.status == "success" && response.id > 0)
                            // پس از ثبت موفق، هم ادمین و هم مربی مستقیماً بدون اتلاف وقت به صفحه افزودن دانش‌آموز منتقل می‌شوند
                            val intent = Intent(this@AddClassActivity, ClassSetupActivity::class.java)
                            intent.putExtra("CLASS_ID", response.id)
                            intent.putExtra("CLASS_NAME", title)
                            startActivity(intent)
                            finish()
                        }
                    }
                } catch (e: Exception) {
                    // FIX: Bug 19 - cancellation is not a network/UI error.
                    if (e is kotlinx.coroutines.CancellationException) throw e
                    withContext(Dispatchers.Main) {
                        submit.isEnabled = true
                        Toast.makeText(this@AddClassActivity, getString(R.string.aclass_submit_error), Toast.LENGTH_LONG).show()
                    }
                }
            }
        }

        executeSubmit(override = false)
    }
}
