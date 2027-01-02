package com.example.kharazmiadmin

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.View
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.activity.OnBackPressedCallback
import androidx.core.text.BidiFormatter
import androidx.core.text.TextDirectionHeuristicsCompat
import androidx.core.view.ViewCompat
import androidx.core.view.isVisible
import androidx.core.widget.doAfterTextChanged
import androidx.lifecycle.lifecycleScope
import com.google.android.material.appbar.MaterialToolbar
import com.google.android.material.button.MaterialButton
import com.google.android.material.chip.Chip
import com.google.android.material.textfield.TextInputEditText
import java.text.NumberFormat
import java.util.Locale
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import retrofit2.HttpException

class TeacherWeeklyPickerActivity : BaseActivity() {
    private val api by lazy { RetrofitClient.getInstance(this).create(TeacherWeeklyScheduleApi::class.java) }
    private val digits = NumberFormat.getIntegerInstance(Locale.forLanguageTag("fa-IR"))
    private lateinit var search: TextInputEditText
    private lateinit var results: LinearLayout
    private lateinit var status: TextView
    private lateinit var retry: View
    private lateinit var availableOnly: Chip
    private lateinit var unscheduled: Chip
    private lateinit var female: Chip
    private lateinit var male: Chip
    private var searchJob: Job? = null
    private var choices: List<WeeklySlotChoice>? = null
    private val previews = mutableMapOf<Int, List<String>>()
    private val expanded = mutableSetOf<Int>()
    private var day = 0
    private var start = 0
    private var previousId: Int? = null
    private var current = ""
    private var saving = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        day = intent.getIntExtra(DAY, -1)
        start = intent.getIntExtra(START, -1)
        if (day !in 0..6 || !WeeklySlots.isAssignable(start, start + WeeklySlots.LENGTH)) { finish(); return }
        previousId = intent.getIntExtra(PREVIOUS, 0).takeIf { it > 0 }
        setContentView(R.layout.activity_teacher_weekly_picker)
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() { if (!saving) finish() }
        })
        findViewById<MaterialToolbar>(R.id.weeklyPickerToolbar).setNavigationOnClickListener { if (!saving) finish() }
        val days = resources.getStringArray(R.array.weekly_days)
        findViewById<TextView>(R.id.weeklyPickerSlot).text = getString(R.string.weekly_picker_slot,
            days[day], TeacherWeeklyGrid(this).interval(start, start + WeeklySlots.LENGTH))
        if (previousId != null) {
            current = classLabel(intent.getStringExtra(PREVIOUS_NAME).orEmpty(), intent.getStringExtra(PREVIOUS_CODE).orEmpty())
            findViewById<TextView>(R.id.weeklyPickerCurrent).apply {
                text = getString(R.string.weekly_picker_current, current)
                isVisible = true
            }
        }
        search = findViewById(R.id.weeklyPickerQuery)
        results = findViewById(R.id.weeklyPickerResults)
        status = findViewById(R.id.weeklyPickerStatus)
        retry = findViewById(R.id.weeklyPickerRetry)
        availableOnly = findViewById(R.id.weeklyPickerOnlyAvailable)
        unscheduled = findViewById(R.id.weeklyPickerUnscheduled)
        female = findViewById(R.id.weeklyPickerFemale)
        male = findViewById(R.id.weeklyPickerMale)
        availableOnly.setOnCheckedChangeListener { _, _ -> render() }
        unscheduled.setOnCheckedChangeListener { _, _ -> render() }
        female.setOnCheckedChangeListener { _, checked -> if (checked) male.isChecked = false; render() }
        male.setOnCheckedChangeListener { _, checked -> if (checked) female.isChecked = false; render() }
        search.doAfterTextChanged { load(debounce = true) }
        retry.setOnClickListener { load() }
        load()
    }

    private fun load(debounce: Boolean = false) {
        if (saving) return
        val query = search.text?.toString()?.trim().orEmpty()
        searchJob?.cancel()
        choices = null
        results.removeAllViews()
        message(R.string.weekly_loading)
        retry.isVisible = false
        searchJob = lifecycleScope.launch {
            try {
                if (debounce) delay(300)
                val loaded = api.slotChoices(day, start, previousId, query)
                ensureActive()
                choices = loaded.classes
                render()
                findViewById<ScrollView>(R.id.weeklyPickerScroll).scrollTo(0, 0)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (failure: Exception) {
                when ((failure as? HttpException)?.code()) {
                    409 -> {
                        status.isVisible = true
                        status.text = weeklySlotError(this@TeacherWeeklyPickerActivity, failure)
                    }
                    404 -> message(if (previousId == null) R.string.weekly_picker_old_server else R.string.weekly_load_failed)
                    else -> message(R.string.weekly_load_failed)
                }
                retry.isVisible = true
            }
        }
    }

    private fun render() {
        val rows = choices ?: return
        if (saving) return
        val gender = when {
            female.isChecked -> R.string.teacher_classes_gender_female
            male.isChecked -> R.string.teacher_classes_gender_male
            else -> null
        }
        val matching = rows.filter {
            (!unscheduled.isChecked || !it.scheduled) && (gender == null || teacherClassGenderLabel(it.gender_type) == gender)
        }
        val (available, unavailable) = matching.partition { it.unavailable_reason == null }
        message(when {
            rows.isEmpty() && !search.text.isNullOrBlank() -> R.string.weekly_picker_no_matches
            rows.isEmpty() -> R.string.weekly_no_courses
            matching.isEmpty() -> R.string.weekly_picker_no_filter
            available.isEmpty() -> R.string.weekly_picker_no_available
            else -> null
        })
        results.removeAllViews()
        addSection(R.string.weekly_picker_available, available)
        if (!availableOnly.isChecked) addSection(R.string.weekly_picker_other, unavailable)
    }

    private fun addSection(title: Int, rows: List<WeeklySlotChoice>) {
        if (rows.isEmpty()) return
        results.addView(label(getString(title), R.style.TextAppearance_Kharazmi_DS_SectionTitle).apply {
            ViewCompat.setAccessibilityHeading(this, true)
        })
        rows.forEach(::addCard)
    }

    private fun addCard(row: WeeklySlotChoice) {
        val card = layoutInflater.inflate(R.layout.item_teacher_weekly_choice, results, false)
        val content = card.findViewById<LinearLayout>(R.id.weeklyChoiceContent)
        val reason = row.unavailable_reason
        content.addView(label(row.name, R.style.TextAppearance_Kharazmi_DS_SectionTitle).apply {
            setTypeface(typeface, android.graphics.Typeface.BOLD)
        })
        val code = row.code.takeIf { it.isNotBlank() }?.let { getString(R.string.tdash_code_row, displayCode(it)) }
            ?: getString(R.string.weekly_no_code)
        val count = getString(R.string.teacher_classes_count, digits.format(row.student_count))
        content.addView(label(listOf(code, getString(teacherClassGenderLabel(row.gender_type)), count).joinToString(" · ")))
        if (row.matched_students.isNotEmpty()) {
            val names = row.matched_students.joinToString("، ")
            val more = (row.match_count - row.matched_students.size).takeIf { it > 0 }
                ?.let { " ${getString(R.string.weekly_picker_more, digits.format(it))}" }.orEmpty()
            content.addView(label(getString(R.string.weekly_picker_matches, "$names$more")))
        }
        content.addView(label(getString(when (reason) {
            null -> R.string.weekly_picker_available
            "current" -> R.string.weekly_picker_current_label
            "another_time" -> R.string.weekly_picker_another_time
            else -> R.string.weekly_picker_overlap
        })).apply { if (reason == null) setTextColor(UiColors.resolve(this@TeacherWeeklyPickerActivity, R.color.ds_accent)) })
        if (reason == null) {
            card.isFocusable = true
            card.setOnClickListener { select(row) }
        }
        val previewButton = card.findViewById<MaterialButton>(R.id.weeklyChoicePreview)
        previewButton.setText(if (row.id in expanded) R.string.weekly_picker_hide_preview else R.string.weekly_picker_preview)
        val names = card.findViewById<TextView>(R.id.weeklyChoiceNames)
        fun showPreview() {
            names.isVisible = true
            val cached = previews[row.id]
            if (cached != null) {
                names.text = if (cached.isEmpty()) getString(R.string.weekly_students_empty) else cached.joinToString("\n")
                return
            }
            names.setText(R.string.weekly_loading)
            lifecycleScope.launch {
                try {
                    val list = api.roster(row.id).students.map { it.name }
                    previews[row.id] = list
                    names.text = if (list.isEmpty()) getString(R.string.weekly_students_empty) else list.joinToString("\n")
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (_: Exception) {
                    names.setText(R.string.weekly_roster_error)
                }
            }
        }
        previewButton.setOnClickListener {
            if (row.id in expanded) {
                expanded.remove(row.id)
                names.isVisible = false
                previewButton.setText(R.string.weekly_picker_preview)
            } else {
                expanded.add(row.id)
                previewButton.setText(R.string.weekly_picker_hide_preview)
                showPreview()
            }
        }
        if (row.id in expanded) showPreview()
        results.addView(card)
    }

    private fun select(row: WeeklySlotChoice) {
        if (saving) return
        if (previousId == null) { save(row); return }
        redesignAlertDialog(this).setTitle(R.string.weekly_slot_change)
            .setMessage(getString(R.string.weekly_picker_replace_message, classLabel(row.name, row.code), current))
            .setNegativeButton(R.string.weekly_cancel, null)
            .setPositiveButton(R.string.weekly_slot_change) { _, _ -> save(row) }.show()
    }

    private fun save(row: WeeklySlotChoice) {
        if (saving) return
        saving = true
        searchJob?.cancel()
        search.isEnabled = false
        message(R.string.weekly_saving)
        lifecycleScope.launch {
            try {
                api.saveSlot(day, WeeklySlotSelection(row.id, start, previousId))
                setResult(Activity.RESULT_OK, Intent().putExtra(DAY, day).putExtra(COURSE, row.id).putExtra(START, start))
                finish()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (failure: Exception) {
                status.text = weeklySlotError(this@TeacherWeeklyPickerActivity, failure)
                retry.isVisible = true
            } finally {
                saving = false
                search.isEnabled = true
            }
        }
    }

    private fun message(resource: Int?) {
        status.isVisible = resource != null
        if (resource != null) status.setText(resource)
    }

    private fun displayCode(code: String) = BidiFormatter.getInstance(true).unicodeWrap(code, TextDirectionHeuristicsCompat.LTR)

    private fun classLabel(name: String, code: String) =
        if (code.isBlank()) name else getString(R.string.weekly_with_code, name, displayCode(code))

    private fun label(value: String, appearance: Int = R.style.TextAppearance_Kharazmi_DS_Body) = TextView(this).apply {
        text = value
        setTextAppearance(appearance)
        val inset = resources.getDimensionPixelSize(R.dimen.spacing_xs)
        setPadding(0, inset, 0, inset)
    }

    companion object {
        internal const val DAY = "day"
        internal const val COURSE = "course"
        internal const val START = "start"
        private const val PREVIOUS = "previous"
        private const val PREVIOUS_NAME = "previous_name"
        private const val PREVIOUS_CODE = "previous_code"

        internal fun open(context: Context, day: Int, start: Int, previousId: Int? = null,
                          name: String? = null, code: String? = null) = Intent(context, TeacherWeeklyPickerActivity::class.java).apply {
            putExtra(DAY, day)
            putExtra(START, start)
            putExtra(PREVIOUS, previousId ?: 0)
            putExtra(PREVIOUS_NAME, name)
            putExtra(PREVIOUS_CODE, code)
        }
    }
}
