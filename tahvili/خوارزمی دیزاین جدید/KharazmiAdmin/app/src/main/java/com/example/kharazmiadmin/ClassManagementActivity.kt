package com.example.kharazmiadmin

import android.content.Intent
import android.content.Context
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import android.widget.CheckBox
import androidx.appcompat.content.res.AppCompatResources
import androidx.core.text.BidiFormatter
import androidx.core.text.TextDirectionHeuristicsCompat
import androidx.core.view.isVisible
import androidx.core.widget.doAfterTextChanged
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import com.google.android.material.card.MaterialCardView
import com.google.android.material.chip.Chip
import com.google.android.material.textfield.TextInputEditText
import com.google.android.material.textfield.TextInputLayout
import java.text.NumberFormat
import java.util.Locale
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import android.widget.Button
import android.content.res.ColorStateList

class ClassManagementActivity : BaseActivity() {

    companion object {
        private const val EXTRA_ATTENDANCE_ENTRY = "class_list_attendance_entry"

        fun forAttendance(context: Context): Intent = Intent(context, ClassManagementActivity::class.java)
            .putExtra(EXTRA_ATTENDANCE_ENTRY, true)
    }

    private val attendanceEntry by lazy { intent.getBooleanExtra(EXTRA_ATTENDANCE_ENTRY, false) }

    private lateinit var rvClasses: RecyclerView
    private lateinit var adapter: ClassAdapter
    private lateinit var classSearch: TextInputEditText
    private lateinit var teacherSearch: TextInputEditText
    private lateinit var studentSearch: TextInputEditText
    private var teacherHasResults = false
    private var clearingStudent = false
    private val numbers = NumberFormat.getIntegerInstance(Locale.forLanguageTag("fa-IR"))
    private lateinit var classSearchStatus: TextView
    private var classSearchJob: Job? = null
    private var isAdminUser: Boolean = false

    // وضعیت انتخاب گروهی کلاس‌ها (جدید)
    private var isMultiSelectMode = false
    private val selectedClassIds = HashSet<Int>()
    private lateinit var llClassBulkContainer: LinearLayout
    private lateinit var btnBulkSuspend: Button
    private lateinit var fabAddClass: Button

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_class_management)

        val credsPrefs = getSharedPreferences("UserCreds", Context.MODE_PRIVATE)
        val userRole = credsPrefs.getString("USER_ROLE", "")
        val subRole = credsPrefs.getString("USER_SUB_ROLE", null)
        isAdminUser = userRole == "admin" && subRole == "admin"

        llClassBulkContainer = findViewById(R.id.llClassBulkContainer)
        btnBulkSuspend = findViewById(R.id.btnBulkSuspend)
        fabAddClass = findViewById(R.id.fabAddClass)

        // Setup List
        rvClasses = findViewById(R.id.rvClasses)
        rvClasses.layoutManager = LinearLayoutManager(this)
        adapter = ClassAdapter(emptyList())
        rvClasses.adapter = adapter

        if (attendanceEntry) {
            findViewById<TextView>(R.id.tvClassManagementTitle).setText(R.string.ds_main_menu_class_attendance)
        } else {
            fabAddClass.setOnClickListener {
                val intent = Intent(this, AddClassActivity::class.java).putExtra("IS_ADMIN_MODE", userRole == "admin")
                startActivity(intent)
            }
        }
        renderAddClassButton()

        classSearchStatus = findViewById(R.id.tvClassSearchStatus)
        classSearch = findViewById(R.id.etSearchClass)
        teacherSearch = findViewById(R.id.etClassSearchTeacher)
        studentSearch = findViewById(R.id.etClassSearchStudent)
        teacherSearch.isSaveEnabled = false
        studentSearch.isSaveEnabled = false
        teacherSearch.setText(savedInstanceState?.getString("classTeacher"))
        teacherHasResults = savedInstanceState?.getBoolean("classTeacherHasResults") ?: false
        studentSearch.setText(savedInstanceState?.getString("classStudent"))
        showPeopleFields()
        teacherSearch.doAfterTextChanged {
            teacherHasResults = false
            clearingStudent = true
            studentSearch.text?.clear()
            clearingStudent = false
            showPeopleFields()
            resetMultiSelect()
            fetchClasses(debounce = true)
        }
        studentSearch.doAfterTextChanged {
            if (clearingStudent) return@doAfterTextChanged
            resetMultiSelect()
            fetchClasses(debounce = true)
        }
        classSearch.doAfterTextChanged { fetchClasses(debounce = true) }
        listOf(teacherSearch, studentSearch).forEach { field ->
            field.setOnEditorActionListener { _, action, _ ->
                if (action != EditorInfo.IME_ACTION_SEARCH) return@setOnEditorActionListener false
                (getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager)
                    .hideSoftInputFromWindow(field.windowToken, 0)
                fetchClasses()
                true
            }
        }

        // دکمه تعلیق گروهی کلاس‌ها (مخصوص ادمین ارشد)
        btnBulkSuspend.setOnClickListener {
            if (!isAdminUser) {
                Toast.makeText(this, getString(R.string.cmgmt_no_access), Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }

            if (selectedClassIds.isEmpty()) {
                Toast.makeText(this, getString(R.string.cmgmt_no_pick), Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }

            showBulkSuspendConfirmationDialog()
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putString("classTeacher", teacherSearch.text?.toString())
        outState.putString("classStudent", studentSearch.text?.toString())
        outState.putBoolean("classTeacherHasResults", teacherHasResults)
    }

    private fun peopleFilter() = ClassPeopleFilter(
        true, teacherSearch.text?.toString(), studentSearch.text?.toString(), teacherHasResults,
    )

    private fun showPeopleFields() {
        val showStudent = peopleFilter().showStudent
        findViewById<View>(R.id.classStudentSearchField).isVisible = showStudent
        findViewById<TextInputLayout>(R.id.classTeacherSearchField).helperText =
            if (showStudent) null else getString(R.string.class_people_teacher_first)
    }

    override fun onResume() {
        super.onResume()
        resetMultiSelect()
        fetchClasses()
    }

    fun fetchClasses(debounce: Boolean = false) {
        classSearchJob?.cancel()
        val query = classSearch.text?.toString()?.trim()?.takeIf { it.isNotEmpty() }
        val people = peopleFilter()
        val api = RetrofitClient.getInstance(this).create(ClassApi::class.java)
        if (debounce) adapter.updateList(emptyList())
        classSearchStatus.setText(R.string.cmgmt_search_loading)
        classSearchStatus.isVisible = true

        classSearchJob = lifecycleScope.launch {
            try {
                if (debounce) delay(300)
                val classes = api.getAllClasses(query, people.teacher, people.student, people.activeOnly)
                ensureActive()
                if (people.teacher != null && classes.isNotEmpty()) {
                    teacherHasResults = true
                    showPeopleFields()
                }
                adapter.updateList(classes)
                if (classes.isNotEmpty()) rvClasses.scrollToPosition(0)
                classSearchStatus.setText(R.string.cmgmt_search_empty)
                classSearchStatus.isVisible = classes.isEmpty()
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                ensureActive()
                classSearchStatus.setText(R.string.common_list_error)
            }
        }
    }

    // صف تأیید ادمین: تصمیم گروهی با علت رد قابل audit است.
    private fun bulkApprove(courseIds: List<Int>) {
        lifecycleScope.launch(Dispatchers.IO) {
            RetrofitClient.getInstance(this@ClassManagementActivity).create(ClassApi::class.java)
                .bulkApprove(BulkClassDecisionRequest(courseIds))
            withContext(Dispatchers.Main) { fetchClasses() }
        }
    }

    private fun bulkReject(courseIds: List<Int>, rejectionReason: String) {
        lifecycleScope.launch(Dispatchers.IO) {
            RetrofitClient.getInstance(this@ClassManagementActivity).create(ClassApi::class.java)
                .bulkReject(BulkClassDecisionRequest(courseIds, rejectionReason))
            withContext(Dispatchers.Main) { fetchClasses() }
        }
    }

    // ویرایش زمان‌بندی/ظرفیت/انتقال معلم فقط از endpoint ادمین و با guardهای سرور.
    private fun updateClass(courseId: Int, request: AdminClassUpdateRequest) {
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                RetrofitClient.getInstance(this@ClassManagementActivity).create(ClassApi::class.java)
                    .updateClass(courseId, request)
                withContext(Dispatchers.Main) { fetchClasses() }
            } catch (error: Exception) {
                if (error is kotlinx.coroutines.CancellationException) throw error
                withContext(Dispatchers.Main) { Toast.makeText(this@ClassManagementActivity, "ویرایش کلاس انجام نشد", Toast.LENGTH_SHORT).show() }
            }
        }
    }

    private fun resetMultiSelect() {
        isMultiSelectMode = false
        selectedClassIds.clear()
        llClassBulkContainer.visibility = View.GONE
        renderAddClassButton()
    }

    private fun renderAddClassButton() {
        fabAddClass.isVisible = !attendanceEntry && !isMultiSelectMode
    }

    private fun showBulkSuspendConfirmationDialog() {
        val count = selectedClassIds.size
        redesignAlertDialog(this)
            .setTitle(getString(R.string.cmgmt_bulk_title))
            .setMessage(getString(R.string.cmgmt_bulk_msg, count))
            .setPositiveButton(getString(R.string.cmgmt_bulk_yes)) { _, _ ->
                performBulkClassSuspension()
            }
            .setNegativeButton(getString(R.string.action_cancel), null)
            .show()
    }

    private fun performBulkClassSuspension() {
        val retrofit = RetrofitClient.getInstance(this)
        val api = retrofit.create(ClassApi::class.java)

        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.

        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val res = api.suspendBulkClasses(BulkSuspendRequest(selectedClassIds.toList()))
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@ClassManagementActivity, getString(R.string.common_ok_msg, res.message), Toast.LENGTH_LONG).show()
                    resetMultiSelect()
                    fetchClasses()
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@ClassManagementActivity, getString(R.string.cmgmt_bulk_error), Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    // --- List Adapter ---
    inner class ClassAdapter(
        private var classes: List<ClassListItem>,
        private val toggleSuspension: suspend (Int) -> SuspendResponse = { id ->
            RetrofitClient.getInstance(this@ClassManagementActivity).create(ClassApi::class.java).suspendClassAdmin(id)
        },
    ) : RecyclerView.Adapter<ClassAdapter.ClassViewHolder>() {
        private val pendingSuspensions = HashSet<Int>()

        fun updateList(newList: List<ClassListItem>) {
            classes = newList
            notifyDataSetChanged()
        }

        inner class ClassViewHolder(view: View) : RecyclerView.ViewHolder(view) {
            val tvTitle: TextView = view.findViewById(R.id.tvClassTitle)
            val tvCode: TextView = view.findViewById(R.id.tvClassCode)
            val tvTeacher: TextView = view.findViewById(R.id.tvTeacherName)
            val tvGradeLevel: Chip = view.findViewById(R.id.chipGradeLevel)
            val tvGender: Chip = view.findViewById(R.id.chipGender)
            val tvSessionCount: Chip = view.findViewById(R.id.chipSessionCount)
            val llStudentPreview: LinearLayout = view.findViewById(R.id.ll_student_preview)
            val tvTeacherDebt: TextView = view.findViewById(R.id.tvTeacherDebt)
            val tvInstituteDebt: TextView = view.findViewById(R.id.tvInstituteDebt)
            val tvDebtNote: TextView = view.findViewById(R.id.tvDebtSessionsNote)
            val btnRegisterInvoice: Button = view.findViewById(R.id.btnRegisterInvoice)
            val btnSuspend: MaterialButton = view.findViewById(R.id.btnSuspend)
            val llTopStudents: LinearLayout = view.findViewById(R.id.ll_top_students)
            val tvTopStudents: TextView = view.findViewById(R.id.tvTopStudents)
            val cbSelectClass: CheckBox = view.findViewById(R.id.cbSelectClass)
        }

        private fun updateSuspensionRow(id: Int, confirmed: Boolean? = null) {
            val position = classes.indexOfFirst { it.id == id }
            if (position < 0) return
            if (confirmed != null) {
                classes = classes.toMutableList().apply {
                    this[position] = this[position].copy(is_suspended = confirmed)
                }
            }
            notifyItemChanged(position)
        }

        private fun confirmSuspension(item: ClassListItem) {
            if (item.id in pendingSuspensions) return
            val unknown = getString(R.string.cmgmt_unknown)
            val code = item.code.takeIf { it.isNotBlank() }?.let {
                BidiFormatter.getInstance(true).unicodeWrap(it, TextDirectionHeuristicsCompat.LTR)
            } ?: unknown
            val teacher = item.teacher_name?.takeIf { it.isNotBlank() } ?: unknown
            val count = item.student_count?.takeIf { it >= 0 }?.let { numbers.format(it) } ?: unknown
            val dialog = redesignAlertDialog(this@ClassManagementActivity)
                .setTitle(if (item.is_suspended) R.string.cmgmt_confirm_activate else R.string.cmgmt_confirm_suspend)
                .setMessage(getString(R.string.cmgmt_suspend_details, item.title, code, teacher, count))
                .setNegativeButton(R.string.action_cancel, null)
                .setPositiveButton(if (item.is_suspended) R.string.cmgmt_activate else R.string.cmgmt_suspend) { _, _ ->
                    submitSuspension(item)
                }
                .show()
            dialog.window?.decorView?.layoutDirection = View.LAYOUT_DIRECTION_RTL
        }

        private fun submitSuspension(item: ClassListItem) {
            if (!isAdminUser || isMultiSelectMode || !classes.any { it.id == item.id && it.is_suspended == item.is_suspended } ||
                !pendingSuspensions.add(item.id)) return
            updateSuspensionRow(item.id)
            lifecycleScope.launch {
                var confirmed: Boolean? = null
                try {
                    val response = toggleSuspension(item.id)
                    confirmed = response.is_suspended
                    Toast.makeText(this@ClassManagementActivity, response.message, Toast.LENGTH_SHORT).show()
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (_: Exception) {
                    Toast.makeText(this@ClassManagementActivity, R.string.cmgmt_suspend_error, Toast.LENGTH_SHORT).show()
                } finally {
                    pendingSuspensions.remove(item.id)
                    // Keep the updated row visible in the current search, even in an active-only search.
                    updateSuspensionRow(item.id, confirmed)
                }
            }
        }

        private fun searchAndOpenStudentProfile(studentName: String, context: android.content.Context) {
            val intent = Intent(context, PersonListActivity::class.java)
            intent.putExtra("MODE", "STUDENT")
            intent.putExtra("SEARCH_QUERY", studentName)
            context.startActivity(intent)
        }

        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): ClassViewHolder {
            val card = LayoutInflater.from(parent.context).inflate(R.layout.item_class_row, parent, false) as MaterialCardView
            // Restore the class-management outline without altering the shared teacher dashboard row.
            card.setStrokeColor(ColorStateList.valueOf(UiColors.resolve(card.context, R.color.ds_accent)))
            card.strokeWidth = card.resources.getDimensionPixelSize(R.dimen.stroke_emphasis)
            return ClassViewHolder(card)
        }

        override fun onBindViewHolder(holder: ClassViewHolder, position: Int) {
            val item = classes[position]
            holder.tvTitle.text = item.title
            val codeLabel = getString(R.string.cmgmt_code_row, item.code)
            holder.tvCode.text = item.student_count?.let { count ->
                codeLabel + getString(R.string.today_attendance_meta_separator) +
                    getString(R.string.today_attendance_people, numbers.format(count))
            } ?: codeLabel
            holder.tvGradeLevel.text = item.grade_level
            // سیستم برای کلاس جنسیت ثبت نمی‌کند؛ فقط چیپ همین بنر ادمین مخفی می‌شود.
            // مدل/endpoint مشترک دست‌نخورده می‌ماند تا پنل معلم رفتار ناخواسته نگیرد.
            holder.tvGender.text = ""
            holder.tvGender.visibility = View.GONE
            holder.tvSessionCount.text = getString(R.string.cmgmt_sessions_row, item.session_count)

            // اعمال رنگ پس‌زمینه کارت کلاس بر اساس bg_color ثبت شده
            if (!item.bg_color.isNullOrEmpty()) {
                try {
                    (holder.itemView as? com.google.android.material.card.MaterialCardView)?.setCardBackgroundColor(
                        android.graphics.Color.parseColor(item.bg_color)
                    )
                } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                    // رنگ نامعتبر رد می‌شود
                }
            }

            // بررسی فعال بودن حالت انتخاب چندتایی برای کلاس‌ها
            if (isMultiSelectMode && isAdminUser) {
                holder.cbSelectClass.visibility = View.VISIBLE
                holder.cbSelectClass.setOnCheckedChangeListener(null)
                holder.cbSelectClass.isChecked = selectedClassIds.contains(item.id)
                holder.cbSelectClass.setOnCheckedChangeListener { _, isChecked ->
                    if (isChecked) {
                        selectedClassIds.add(item.id)
                    } else {
                        selectedClassIds.remove(item.id)
                    }
                    btnBulkSuspend.text = getString(R.string.cmgmt_bulk_btn, selectedClassIds.size)
                }
                holder.btnSuspend.visibility = View.GONE
            } else {
                holder.cbSelectClass.visibility = View.GONE
                holder.btnSuspend.visibility = if (isAdminUser) View.VISIBLE else View.GONE
            }

            holder.tvTeacher.text = getString(R.string.cmgmt_teacher_row, item.teacher_name ?: getString(R.string.cmgmt_unknown))

            holder.llStudentPreview.removeAllViews()
            if (item.students_preview.isNotEmpty()) {
                item.students_preview.take(10).forEach { name ->
                    val tv = TextView(holder.itemView.context)
                    tv.text = getString(R.string.common_bullet_row, name)
                    tv.textSize = 12f
                    tv.setTextColor(UiColors.resolve(holder.itemView.context, R.color.text_primary))
                    tv.setPadding(0, 4, 0, 4)
                    tv.isClickable = true
                    tv.setOnClickListener {
                        searchAndOpenStudentProfile(name, holder.itemView.context)
                    }
                    holder.llStudentPreview.addView(tv)
                }
            } else {
                val tv = TextView(holder.itemView.context)
                tv.text = getString(R.string.cmgmt_no_students)
                tv.textSize = 10f
                tv.setTextColor(UiColors.resolve(holder.itemView.context, R.color.text_secondary))
                holder.llStudentPreview.addView(tv)
            }

            if (item.students_preview.isNotEmpty()) {
                holder.llTopStudents.visibility = View.VISIBLE
                val topStudentsText = item.students_preview.take(10).joinToString("\n") { getString(R.string.common_bullet_row, it) }
                holder.tvTopStudents.text = topStudentsText
                holder.tvTopStudents.setOnClickListener {
                    val intent = Intent(holder.itemView.context, ClassDetailActivity::class.java)
                    intent.putExtra("CLASS_ID", item.id)
                    holder.itemView.context.startActivity(intent)
                }
            } else {
                holder.llTopStudents.visibility = View.GONE
            }

            holder.tvTeacherDebt.text = String.format("%,d", item.debt_to_teacher)
            holder.tvInstituteDebt.text = String.format("%,d", item.debt_to_institute)
            ClassBannerNotes.bindDebtNote(
                holder.tvDebtNote, item.unpaid_class_sessions, item.sessions_billed, item.debt_to_teacher, item.debt_to_institute
            )

            holder.itemView.alpha = if (item.is_suspended && !isAdminUser) 0.5f else 1.0f
            holder.btnSuspend.apply {
                setText(if (item.is_suspended) R.string.cmgmt_suspended else R.string.cmgmt_suspend)
                val buttonText = AppCompatResources.getColorStateList(context,
                    if (item.is_suspended) R.color.ds_button_danger_text else R.color.text_on_gold)
                setTextColor(buttonText)
                iconTint = buttonText
                backgroundTintList = if (item.is_suspended) {
                    AppCompatResources.getColorStateList(context, R.color.ds_button_danger_bg)
                } else {
                    ColorStateList.valueOf(UiColors.resolve(context, R.color.status_warning))
                }
                isEnabled = isAdminUser && !isMultiSelectMode && item.id !in pendingSuspensions
                if (isAdminUser && !isMultiSelectMode) setOnClickListener { confirmSuspension(item) }
                else setOnClickListener(null)
            }

            holder.btnRegisterInvoice.setOnClickListener {
                if (isMultiSelectMode) {
                    holder.cbSelectClass.isChecked = !holder.cbSelectClass.isChecked
                } else {
                    val context = holder.itemView.context
                    context.startActivity(InvoiceActivity.forClass(context, item.id, item.title, item.code))
                }
            }

            holder.itemView.setOnClickListener {
                if (isMultiSelectMode) {
                    holder.cbSelectClass.isChecked = !holder.cbSelectClass.isChecked
                } else {
                    val intent = Intent(holder.itemView.context, ClassDetailActivity::class.java)
                    intent.putExtra("CLASS_ID", item.id)
                    holder.itemView.context.startActivity(intent)
                }
            }

            // کلیک طولانی (Long Click) برای فعال‌سازی حالت انتخاب چندتایی (تعلیق گروهی کلاس‌ها)
            holder.itemView.setOnLongClickListener {
                if (isAdminUser && !isMultiSelectMode && pendingSuspensions.isEmpty()) {
                    isMultiSelectMode = true
                    selectedClassIds.add(item.id)
                    
                    renderAddClassButton()
                    llClassBulkContainer.visibility = View.VISIBLE
                    btnBulkSuspend.text = getString(R.string.cmgmt_bulk_btn_one)
                    
                    notifyDataSetChanged()
                    true
                } else {
                    false
                }
            }
        }

        override fun getItemCount() = classes.size
    }
}
