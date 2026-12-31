package com.example.kharazmiadmin

import android.content.Intent
import android.content.DialogInterface
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import android.widget.ScrollView
import android.widget.Button
import android.widget.EditText
import android.widget.ImageButton
import android.widget.TextView
import android.widget.Toast
import android.widget.CheckBox
import android.widget.LinearLayout
import android.content.Context
import androidx.appcompat.app.AlertDialog
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.widget.doAfterTextChanged
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.Query
import retrofit2.http.Path
import retrofit2.HttpException
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

// ==========================================
// API Interface Specific to this Activity
// ==========================================
data class MembershipSuspensionInput(val suspended: Boolean)

interface ClassSetupNetworkApi {
    @PATCH("teacher/enrollments/{id}/suspension")
    suspend fun setMembershipSuspension(@Path("id") id: Int, @Body body: MembershipSuspensionInput): SimpleResponse

    @DELETE("teacher/enrollments/{id}")
    suspend fun removeOwnMember(@Path("id") id: Int): SimpleResponse

    @GET("students/search_simple")
    suspend fun searchStudents(@Query("query") q: String): List<StudentSearchItem>

    @POST("enrollments/add")
    suspend fun addEnrollment(@Body data: AddStudentToClassData): AddStudentResponse

    @POST("enrollments/add_bulk")
    suspend fun addEnrollmentsBulk(@Body data: BulkEnrollmentData): BulkEnrollmentResponse

    @GET("classes/{id}/full_report")
    suspend fun getClassReport(@Path("id") id: Int): FullClassReport
}



class ClassSetupActivity : BaseActivity() {
    private var isSuspended: Boolean = false

    private var classId: Int = -1
    private var className: String = ""

    // FIX(search): نتایج آخرین جست‌وجو — کلیک handler از id واقعی API استفاده می‌کند (نه parse متن)
    private lateinit var rv: RecyclerView
    private lateinit var api: ClassSetupNetworkApi
    private lateinit var listApi: ClassListApi
    private lateinit var invoiceApi: InvoiceApi
    private var currentStudentsList: List<StudentItem> = emptyList() // جدید 🆕

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_class_setup)

        classId = intent.getIntExtra("CLASS_ID", -1)
        className = intent.getStringExtra("CLASS_NAME") ?: ""
        isSuspended = intent.getBooleanExtra("IS_SUSPENDED", false)
        findViewById<TextView>(R.id.tvHeaderTitle).text = getString(R.string.csetup_header, className)

        rv = findViewById(R.id.rvAddedStudents)
        rv.layoutManager = LinearLayoutManager(this)

        val retrofit = RetrofitClient.getInstance(this)
        api = retrofit.create(ClassSetupNetworkApi::class.java)
        listApi = retrofit.create(ClassListApi::class.java)
        invoiceApi = retrofit.create(InvoiceApi::class.java)

        findViewById<Button>(R.id.btnAddStudent).setOnClickListener {
            showAddDialog()
        }

        findViewById<Button>(R.id.btnFinalizeClass).apply {
            if (intent.getBooleanExtra("ROSTER_ONLY", false)) visibility = View.GONE
            else setOnClickListener { finalizeClassFlow() }
        }

        refreshStudentList()
    }

    private fun finalizeClassFlow() {
        if (currentStudentsList.isEmpty()) {
            redesignAlertDialog(this)
                .setTitle(getString(R.string.csetup_empty_title))
                .setMessage(getString(R.string.csetup_empty_msg))
                .setPositiveButton(getString(R.string.btn_dismiss), null)
                .show()
            return
        }

        val role = getSharedPreferences("UserCreds", MODE_PRIVATE).getString("USER_ROLE", null)
        if (role != "teacher") {
            showClassConfirmation()
            return
        }

        val finalizeButton = findViewById<Button>(R.id.btnFinalizeClass)
        if (!finalizeButton.isEnabled) return
        finalizeButton.isEnabled = false
        val originalLabel = finalizeButton.text
        finalizeButton.setText(R.string.csetup_preview_loading)
        lifecycleScope.launch {
            try {
                val preview = listApi.getClassDetails(classId, includeSetupPreview = true).setup_preview
                if (preview == null) {
                    Toast.makeText(this@ClassSetupActivity, R.string.csetup_preview_error, Toast.LENGTH_LONG).show()
                } else if (preview.student_count == 0) {
                    Toast.makeText(this@ClassSetupActivity, R.string.csetup_preview_no_active_students, Toast.LENGTH_LONG).show()
                } else {
                    showPricePreview(preview)
                }
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                val message = enrollmentError(error, getString(R.string.csetup_preview_error))
                Toast.makeText(this@ClassSetupActivity, message, Toast.LENGTH_LONG).show()
            } finally {
                finalizeButton.text = originalLabel
                finalizeButton.isEnabled = true
            }
        }
    }

    private fun showPricePreview(preview: ClassSetupPricePreview) {
        val numbers = java.text.NumberFormat.getIntegerInstance(Locale.forLanguageTag("fa-IR"))
        val message = listOf(
            getString(R.string.csetup_preview_basis, numbers.format(preview.student_count)),
            getString(R.string.csetup_preview_teacher, numbers.format(preview.teacher_share)),
            getString(R.string.csetup_preview_institute, numbers.format(preview.institute_share)),
        ).joinToString("\n")
        redesignAlertDialog(this)
            .setTitle(R.string.csetup_preview_title)
            .setMessage(message)
            .setPositiveButton(R.string.csetup_preview_continue) { _, _ -> showClassConfirmation(preview) }
            .setNegativeButton(R.string.common_cancel, null)
            .show()
    }

    private fun showClassConfirmation(preview: ClassSetupPricePreview? = null) {
        val confirmDialog = redesignAlertDialog(this)
            .setTitle(getString(R.string.csetup_confirm_title))
            .setMessage(getString(R.string.csetup_confirm_msg))
            .setPositiveButton(getString(R.string.common_yes)) { _, _ -> showClassSummaryPage(preview) }
            .setNegativeButton(getString(R.string.common_no), null)
            .create()

        confirmDialog.show()
        // رنگ‌بندی دکمه‌ها به سبز و قرمز متریال
        confirmDialog.getButton(AlertDialog.BUTTON_POSITIVE).setTextColor(UiColors.resolve(this@ClassSetupActivity, R.color.status_success))
        confirmDialog.getButton(AlertDialog.BUTTON_NEGATIVE).setTextColor(UiColors.resolve(this@ClassSetupActivity, R.color.status_danger))
    }

    private fun showClassSummaryPage(preview: ClassSetupPricePreview?) {
        val retrofit = RetrofitClient.getInstance(this)
        val detailsApi = retrofit.create(ClassDetailApi::class.java)

        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.

        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val fullReport = detailsApi.getClassReport(classId)
                val studentsFull = detailsApi.getClassStudentsFull(classId)

                withContext(Dispatchers.Main) {
                    val teacherName = fullReport.info.teacher_name
                    val gradeLevel = getString(R.string.csetup_grade_unknown)
                    val totalStudents = studentsFull.students.size
                    val studentNames = studentsFull.students.joinToString("، ") { it.student_name }
                    
                    val teacherPrice = preview?.teacher_share ?: studentsFull.students.firstOrNull()?.total_tuition ?: 0L
                    val instituteShare = preview?.institute_share ?: fullReport.info.total_revenue

                    val summaryMessage = """
                        |${getString(R.string.csetup_sum_teacher, teacherName)}
                        |${getString(R.string.csetup_sum_grade, gradeLevel)}
                        |${getString(R.string.csetup_sum_count, totalStudents)}
                        |${getString(R.string.csetup_sum_names, studentNames)}
                        |${getString(R.string.csetup_sum_tprice, String.format("%,d", teacherPrice))}
                        |${getString(R.string.csetup_sum_iprice, String.format("%,d", instituteShare))}
                    """.trimMargin()

                    val summaryDialog = redesignAlertDialog(this@ClassSetupActivity)
                        .setTitle(getString(R.string.csetup_sum_title))
                        .setMessage(summaryMessage)
                        .setPositiveButton(getString(R.string.csetup_sum_send)) { _, _ ->
                            // FIX (گروه۳/آیتم۱۵): «رفتن به کلاس‌های منتظر تایید» معلم را به
                            // `PendingClassesActivity` می‌برد؛ آن صفحه صفِ **تأیید ادمین** است
                            // (رد/تایید کلاس‌ها) و در پنل معلم معنایی ندارد ⇒ دکمهٔ میانی فقط
                            // برای ادمین ساخته می‌شود. پیام و دکمهٔ «باشه» برای همه می‌ماند.
                            // چک نقش، همان الگوی موجودِ این فایل است (UserCreds → USER_SUB_ROLE؛
                            // در آداپتر دانش‌آموزانِ همین Activity دکمهٔ حذف برای منشی GONE می‌شود).
                            val credsPrefs = getSharedPreferences("UserCreds", Context.MODE_PRIVATE)
                            val subRole = credsPrefs.getString("USER_SUB_ROLE", "admin") ?: "admin"

                            val sentDialogBuilder = redesignAlertDialog(this@ClassSetupActivity)
                                .setTitle(getString(R.string.csetup_sent_title))
                                .setMessage(getString(R.string.csetup_sent_msg))
                                .setPositiveButton(getString(R.string.common_ok)) { _, _ ->
                                    finish()
                                }
                                .setCancelable(false)

                            if (subRole == "admin") {
                                sentDialogBuilder.setNeutralButton(getString(R.string.csetup_sent_go)) { _, _ ->
                                    val intent = Intent(this@ClassSetupActivity, PendingClassesActivity::class.java)
                                    startActivity(intent)
                                    finish()
                                }
                            }

                            sentDialogBuilder.show()
                        }
                        .setNegativeButton(getString(R.string.csetup_sent_edit), null)
                        .create()

                    summaryDialog.show()
                    summaryDialog.getButton(AlertDialog.BUTTON_POSITIVE).setTextColor(UiColors.resolve(this@ClassSetupActivity, R.color.status_success))
                    summaryDialog.getButton(AlertDialog.BUTTON_NEGATIVE).setTextColor(UiColors.resolve(this@ClassSetupActivity, R.color.status_danger))
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                android.util.Log.e("ClassSetupActivity", "showClassSummaryPage failed", e)
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@ClassSetupActivity, getString(R.string.csetup_sum_error), Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    private fun showAddDialog() {
        val builder = redesignAlertDialog(this)
        val view = LayoutInflater.from(builder.context).inflate(R.layout.dialog_search_student, null)
        val input = view.findViewById<EditText>(R.id.etClassStudentSearch)
        val searchBox = view.findViewById<View>(R.id.tilClassStudentSearch)
        val choices = view.findViewById<LinearLayout>(R.id.llStudentMultiSelect)
        val scroll = view.findViewById<ScrollView>(R.id.svClassStudentChoices)
        val status = view.findViewById<TextView>(R.id.tvBulkSelectionSummary)
        val selectedStudents = linkedMapOf<Int, StudentSearchItem>()
        var results = emptyList<StudentSearchItem>()
        var searchStatus: Int? = R.string.csetup_search_minimum
        var reviewMode = false
        var searchJob: Job? = null
        val dialog = builder
            .setTitle(R.string.csetup_search_title)
            .setView(view)
            .setPositiveButton(R.string.csetup_search_add) { _, _ ->
                val ids = selectedStudents.keys.toList()
                when (ids.size) {
                    0 -> Unit
                    1 -> addToClass(ids.first())
                    else -> addMultipleToClass(ids)
                }
            }
            .setNegativeButton(R.string.common_cancel, null)
            .setNeutralButton(R.string.csetup_review_selection, null)
            .create()
        dialog.setOnDismissListener { searchJob?.cancel() }
        dialog.show()
        dialog.window?.let {
            it.setLayout(it.attributes.width, ViewGroup.LayoutParams.MATCH_PARENT)
            it.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN)
        }
        val add = dialog.getButton(DialogInterface.BUTTON_POSITIVE)
        val review = dialog.getButton(DialogInterface.BUTTON_NEUTRAL)
        fun updateFooter() {
            val count = selectedStudents.size
            add.isEnabled = count > 0
            add.text = if (count == 0) getString(R.string.csetup_search_add) else getString(R.string.csetup_add_selected, count)
            review.isEnabled = reviewMode || count > 0
            review.text = getString(if (reviewMode) R.string.csetup_back_to_search else R.string.csetup_review_selection)
        }
        fun renderChoices() {
            val label = if (reviewMode) {
                if (selectedStudents.isEmpty()) R.string.csetup_no_pick else R.string.csetup_review_selection
            } else searchStatus
            status.visibility = if (label == null) View.GONE else View.VISIBLE
            label?.let { status.setText(it) }
            choices.removeAllViews()
            val students = if (reviewMode) selectedStudents.values.toList() else results
            for (student in students) {
                val row = CheckBox(this)
                row.text = student.name // The server display name includes the national code.
                row.minHeight = resources.getDimensionPixelSize(R.dimen.min_touch_target)
                row.isChecked = student.id in selectedStudents
                row.setOnCheckedChangeListener { _, checked ->
                    if (checked) selectedStudents[student.id] = student else {
                        selectedStudents.remove(student.id)
                        if (reviewMode) {
                            choices.removeView(row)
                            if (selectedStudents.isEmpty()) status.setText(R.string.csetup_no_pick)
                        }
                    }
                    updateFooter()
                }
                choices.addView(row, ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
            scroll.scrollTo(0, 0)
        }
        review.setOnClickListener {
            reviewMode = !reviewMode
            if (reviewMode) {
                dialog.window?.let { WindowCompat.getInsetsController(it, view).hide(WindowInsetsCompat.Type.ime()) }
                input.clearFocus()
            }
            searchBox.visibility = if (reviewMode) View.GONE else View.VISIBLE
            renderChoices()
            updateFooter()
        }
        input.doAfterTextChanged { text ->
            searchJob?.cancel()
            val query = text?.toString()?.trim().orEmpty()
            results = emptyList()
            searchStatus = if (query.length < 2) R.string.csetup_search_minimum else R.string.csetup_search_loading
            if (!reviewMode) renderChoices()
            if (query.length >= 2) searchJob = lifecycleScope.launch {
                delay(300L)
                val fetched = try { api.searchStudents(query) }
                catch (e: CancellationException) { throw e }
                catch (e: Exception) {
                    android.util.Log.e("ClassSetupActivity", "Student search failed", e)
                    null
                }
                ensureActive()
                results = fetched.orEmpty().distinctBy { it.id }
                searchStatus = when {
                    fetched == null -> R.string.csetup_search_error
                    results.isEmpty() -> R.string.csetup_search_empty
                    else -> null
                }
                if (!reviewMode) renderChoices()
            }
        }
        renderChoices()
        updateFooter()
    }

    private fun enrollmentError(error: Exception, fallback: String): String {
        if (error is HttpException) {
            val body = error.response()?.errorBody()?.string().orEmpty()
            val detail = try {
                val value = org.json.JSONObject(body).opt("detail")
                if (value is String) value else value?.toString().orEmpty()
            } catch (_: Exception) { "" }
            if (detail.isNotBlank()) return "$fallback (HTTP ${error.code()}): $detail"
        }
        return "$fallback: ${error.message ?: "خطای شبکه"}"
    }

    private fun addToClass(studentId: Int) {
        val today = SimpleDateFormat("yyyy/MM/dd", Locale.US).format(Date())

        val data = AddStudentToClassData(
            student_id = studentId,
            course_id = classId,
            register_date = today,
            shift = "-",
            total_tuition = 0,
            paid_amount = 0,
            payment_method = "-",
            receiver = "-",
            without_base_tuition = true
        )

        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.

        lifecycleScope.launch(Dispatchers.IO) {
            try {
                if (isSuspended) {
                    withContext(Dispatchers.Main) {
                        Toast.makeText(this@ClassSetupActivity, getString(R.string.common_class_activate), Toast.LENGTH_LONG).show()
                    }
                    return@launch
                }
                val result = api.addEnrollment(data)
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@ClassSetupActivity, getString(R.string.common_ok_msg, result.message), Toast.LENGTH_SHORT).show()
                    
                    // ابطال کش مربوط به کلاس
                    CacheManager.clear(this@ClassSetupActivity, "class_report_$classId")
                    CacheManager.clear(this@ClassSetupActivity, "class_students_full_$classId")
                    
                    refreshStudentList()
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@ClassSetupActivity, enrollmentError(e, getString(R.string.csetup_add_error)), Toast.LENGTH_LONG).show()
                }
            }
        }
    }

    private fun addMultipleToClass(studentIds: List<Int>) {
        val data = BulkEnrollmentData(
            student_ids = studentIds,
            course_id = classId,
            register_date = SimpleDateFormat("yyyy/MM/dd", Locale.US).format(Date()),
            shift = "-",
            total_tuition = 0,
            paid_amount = 0,
            payment_method = "-",
            receiver = "-",
            without_base_tuition = true
        )

        lifecycleScope.launch(Dispatchers.IO) {
            try {
                if (isSuspended) {
                    withContext(Dispatchers.Main) {
                        Toast.makeText(this@ClassSetupActivity, getString(R.string.common_class_activate), Toast.LENGTH_LONG).show()
                    }
                    return@launch
                }
                val result = api.addEnrollmentsBulk(data)
                withContext(Dispatchers.Main) {
                    val reasons = result.rejected.joinToString("؛ ") { "${it.student_id}: ${it.reason}" }
                    val detail = if (reasons.isEmpty()) "" else "\n$reasons"
                    Toast.makeText(
                        this@ClassSetupActivity,
                        getString(R.string.csetup_bulk_summary, result.added_count, result.rejected_count) + detail,
                        Toast.LENGTH_LONG
                    ).show()
                    CacheManager.clear(this@ClassSetupActivity, "class_report_$classId")
                    CacheManager.clear(this@ClassSetupActivity, "class_students_full_$classId")
                    refreshStudentList()
                }
            } catch (e: Exception) {
                if (e is kotlinx.coroutines.CancellationException) throw e
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@ClassSetupActivity, enrollmentError(e, getString(R.string.csetup_bulk_error)), Toast.LENGTH_LONG).show()
                }
            }
        }
    }

    private fun refreshStudentList() {
        val status = findViewById<TextView>(R.id.classSetupRosterStatus)
        status.visibility = View.VISIBLE
        status.setText(R.string.redesign_roster_loading)
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val details = listApi.getClassDetails(classId)
                withContext(Dispatchers.Main) {
                    status.setText(R.string.redesign_roster_empty)
                    status.visibility = if (details.students.isEmpty()) View.VISIBLE else View.GONE
                    currentStudentsList = details.students
                    val creds = getSharedPreferences("UserCreds", MODE_PRIVATE)
                    val teacher = creds.getString("USER_SUB_ROLE", null) == "teacher" ||
                        creds.getString("USER_ROLE", null) == "teacher"
                    rv.adapter = ClassSetupStudentAdapter(details.students, ::promptRemoveStudent,
                        if (teacher && !isSuspended) ::promptMembershipSuspension else null)
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                withContext(Dispatchers.Main) { status.setText(R.string.redesign_roster_error) }
                android.util.Log.e("ClassSetupActivity", "refreshStudentList failed", e)
            }
        }
    }

    private fun promptMembershipSuspension(item: StudentItem) {
        val suspended = !item.membership_suspended
        redesignAlertDialog(this)
            .setTitle(if (suspended) R.string.csetup_suspend_member else R.string.csetup_resume_member)
            .setMessage(getString(if (suspended) R.string.csetup_suspend_member_confirm else
                R.string.csetup_resume_member_confirm, item.student_name))
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(R.string.common_yes) { _, _ ->
                lifecycleScope.launch {
                    try {
                        val result = api.setMembershipSuspension(item.enrollment_id, MembershipSuspensionInput(suspended))
                        CacheManager.clear(this@ClassSetupActivity, "class_report_$classId")
                        CacheManager.clear(this@ClassSetupActivity, "class_students_full_$classId")
                        Toast.makeText(this@ClassSetupActivity, result.message, Toast.LENGTH_SHORT).show()
                        refreshStudentList()
                    } catch (e: kotlinx.coroutines.CancellationException) {
                        throw e
                    } catch (e: Exception) {
                        Toast.makeText(this@ClassSetupActivity,
                            enrollmentError(e, getString(R.string.csetup_suspend_member_error)), Toast.LENGTH_LONG).show()
                    }
                }
            }.show()
    }

    private fun promptRemoveStudent(item: StudentItem) {
        redesignAlertDialog(this)
            .setTitle(getString(R.string.csetup_del_title))
            .setMessage(getString(R.string.csetup_del_msg, item.student_name))
            .setPositiveButton(getString(R.string.action_delete)) { _, _ -> removeStudentFromClass(item) }
            .setNegativeButton(getString(R.string.action_cancel), null)
            .show()
    }

    private fun removeStudentFromClass(item: StudentItem) {
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val prefs = getSharedPreferences("UserCreds", MODE_PRIVATE)
                if (prefs.getString("USER_ROLE", null) == "teacher" || prefs.getString("USER_SUB_ROLE", null) == "teacher") {
                    api.removeOwnMember(item.enrollment_id)
                } else invoiceApi.deleteEnrollment(item.enrollment_id)
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@ClassSetupActivity, getString(R.string.csetup_del_done, item.student_name), Toast.LENGTH_SHORT).show()
                    
                    // ابطال کش مربوط به کلاس
                    CacheManager.clear(this@ClassSetupActivity, "class_report_$classId")
                    CacheManager.clear(this@ClassSetupActivity, "class_students_full_$classId")
                    
                    refreshStudentList()
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                withContext(Dispatchers.Main) {
                    if (isSuspended) {
                        Toast.makeText(this@ClassSetupActivity, getString(R.string.common_class_activate), Toast.LENGTH_LONG).show()
                    } else {
                        Toast.makeText(this@ClassSetupActivity, enrollmentError(e, getString(R.string.csetup_del_error)), Toast.LENGTH_LONG).show()
                    }
                }
            }
        }
    }
}

class ClassSetupStudentAdapter(
    private val list: List<StudentItem>,
    private val onRemove: (StudentItem) -> Unit,
    private val onSuspension: ((StudentItem) -> Unit)? = null
) : RecyclerView.Adapter<ClassSetupStudentAdapter.VH>() {

    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val tvName: TextView = v.findViewById(R.id.tvStudentName)
        val tvDebt: TextView = v.findViewById(R.id.tvStudentDebt)
        val btnSuspend: TextView = v.findViewById(R.id.btnSuspendMember)
        val btnRemove: ImageButton = v.findViewById(R.id.btnRemoveStudent)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
        val v = LayoutInflater.from(parent.context).inflate(R.layout.item_class_setup_student, parent, false)
        return VH(v)
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = list[position]
        holder.tvName.text = "${position + 1}. ${item.student_name}"
        holder.tvName.alpha = if (item.is_suspended) 0.55f else 1f
        holder.btnSuspend.visibility = if (onSuspension != null && (!item.profile_suspended || item.membership_suspended)) View.VISIBLE else View.GONE
        holder.btnSuspend.setText(if (item.membership_suspended) R.string.csetup_resume_member else R.string.csetup_suspend_member)
        holder.btnSuspend.setOnClickListener { onSuspension?.invoke(item) }
        holder.tvDebt.text = holder.itemView.context.getString(R.string.csetup_debt_row, String.format(Locale("en", "US"), "%,d", item.debt))

        holder.tvName.setOnClickListener {
            val intent = Intent(holder.itemView.context, StudentProfileActivity::class.java)
            intent.putExtra("STUDENT_ID", item.student_id)
            holder.itemView.context.startActivity(intent)
        }

        val context = holder.itemView.context
        val credsPrefs = context.getSharedPreferences("UserCreds", Context.MODE_PRIVATE)
        val subRole = credsPrefs.getString("USER_SUB_ROLE", "admin") ?: "admin"
        if (subRole == "secretary") {
            holder.btnRemove.visibility = View.GONE
        }

        holder.btnRemove.setOnClickListener { onRemove(item) }
    }

    override fun getItemCount() = list.size
}
