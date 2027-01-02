package com.example.kharazmiadmin

import android.app.Activity
import android.os.Bundle
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.ArrayAdapter
import android.widget.HorizontalScrollView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Spinner
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.core.view.doOnNextLayout
import androidx.core.view.isVisible
import androidx.lifecycle.lifecycleScope
import com.google.android.material.checkbox.MaterialCheckBox
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONObject
import retrofit2.HttpException

private const val SCROLL_X = "weekly_scroll_x"
private const val SCROLL_Y = "weekly_scroll_y"

class TeacherWeeklyScheduleActivity : BaseActivity() {
    private val api by lazy { RetrofitClient.getInstance(this).create(TeacherWeeklyScheduleApi::class.java) }
    private val table by lazy { TeacherWeeklyGrid(this) }
    private val days by lazy { resources.getStringArray(R.array.weekly_days) }
    private lateinit var status: TextView
    private lateinit var add: View
    private lateinit var retry: View
    private lateinit var grid: LinearLayout
    private var courses = emptyList<WeeklyCourse>()
    private var firstRender = true
    private var refreshing = false
    private var returnScroll: Pair<Int, Int>? = null
    private var highlighted: Triple<Int, Int, Int>? = null
    private val slotResult = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        if (result.resultCode == Activity.RESULT_OK) {
            val day = result.data?.getIntExtra(TeacherWeeklyPickerActivity.DAY, -1) ?: -1
            val course = result.data?.getIntExtra(TeacherWeeklyPickerActivity.COURSE, -1) ?: -1
            val start = result.data?.getIntExtra(TeacherWeeklyPickerActivity.START, -1) ?: -1
            if (day in 0..6 && course > 0 && start >= 0) highlighted = Triple(day, course, start)
            returnScroll = returnScroll ?: currentScroll()
            refresh()
        }
    }
    private var dialog: AlertDialog? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_teacher_weekly_schedule)
        if (savedInstanceState?.containsKey(SCROLL_X) == true) {
            returnScroll = savedInstanceState.getInt(SCROLL_X) to savedInstanceState.getInt(SCROLL_Y)
        }
        status = findViewById(R.id.weeklyStatus)
        add = findViewById(R.id.weeklyAdd)
        retry = findViewById(R.id.weeklyRetry)
        grid = findViewById(R.id.weeklyGrid)
        findViewById<View>(R.id.weeklyBack).setOnClickListener { finish() }
        add.setOnClickListener { if (courses.isNotEmpty()) edit() }
        retry.setOnClickListener { refresh() }
        refresh()
    }

    private fun refresh() {
        if (refreshing) return
        refreshing = true
        add.isEnabled = false
        retry.isVisible = false
        status.isVisible = true
        status.setText(R.string.weekly_loading)
        lifecycleScope.launch {
            try {
                courses = api.classes().classes
                render()
                when {
                    courses.isEmpty() -> status.setText(R.string.weekly_no_courses)
                    courses.none { it.occurrences().any { slot -> slot.days.isNotEmpty() && slot.start_minute != null && slot.end_minute != null } } ->
                        status.setText(R.string.weekly_empty)
                    else -> status.isVisible = false
                }
                add.isEnabled = courses.isNotEmpty()
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                status.setText(R.string.weekly_load_failed)
                retry.isVisible = true
            } finally {
                refreshing = false
            }
        }
    }

    private fun render() {
        val outside = table.render(grid, findViewById(R.id.weeklyDayLabels), courses, ::showDetails, ::assignEmptySlot, highlighted)
        highlighted = null
        val other = findViewById<LinearLayout>(R.id.weeklyOutside)
        other.removeAllViews()
        other.isVisible = outside.isNotEmpty()
        if (outside.isNotEmpty()) other.addView(label(getString(R.string.weekly_outside)))
        outside.forEach { course ->
            other.addView(label("${courseLabel(course)}\n${course.days.mapNotNull { days.getOrNull(it) }.joinToString("، ")} • " +
                table.interval(course.start_minute!!, course.end_minute!!)).apply {
                minHeight = resources.getDimensionPixelSize(R.dimen.min_touch_target)
                isFocusable = true
                setOnClickListener { showDetails(course.days.first(), course) }
            })
        }
        val previousScroll = returnScroll
        if (firstRender || previousScroll != null) {
            firstRender = false
            returnScroll = null
            val horizontal = findViewById<HorizontalScrollView>(R.id.weeklyHorizontal)
            val vertical = findViewById<ScrollView>(R.id.weeklyVertical)
            grid.doOnNextLayout {
                horizontal.post {
                    horizontal.scrollTo(previousScroll?.first ?: (grid.width - horizontal.width).coerceAtLeast(0), 0)
                    if (previousScroll != null) vertical.scrollTo(0, previousScroll.second)
                }
            }
        }
    }

    private fun currentScroll() = findViewById<HorizontalScrollView>(R.id.weeklyHorizontal).scrollX to
        findViewById<ScrollView>(R.id.weeklyVertical).scrollY

    override fun onSaveInstanceState(outState: Bundle) {
        val (x, y) = returnScroll ?: currentScroll()
        outState.putInt(SCROLL_X, x)
        outState.putInt(SCROLL_Y, y)
        super.onSaveInstanceState(outState)
    }

    private fun showDetails(day: Int, course: WeeklyCourse) {
        if (!refreshing) slotResult.launch(TeacherWeeklySlotActivity.open(this, day, course))
    }

    private fun assignEmptySlot(day: Int, start: Int) {
        if (!refreshing) slotResult.launch(TeacherWeeklyPickerActivity.open(this, day, start))
    }

    private fun edit(selected: Int? = null) {
        if (courses.isEmpty()) return
        val ordered = courses.sortedBy { it.start_minute != null && it.days.isNotEmpty() }
        val form = panel()
        val classPicker = spinner(ordered.map(::courseLabel), R.string.weekly_choose_class)
        form.addView(label(getString(R.string.weekly_choose_class)))
        form.addView(classPicker)
        form.addView(label(getString(R.string.weekly_choose_days)))
        val boxes = days.map { day -> MaterialCheckBox(this).also { it.text = day; form.addView(it) } }
        form.addView(label(getString(R.string.weekly_choose_time)))
        val starts = WeeklySlots.starts
        val times = spinner(listOf(getString(R.string.weekly_select_slot)) + starts.map { table.interval(it, it + WeeklySlots.LENGTH) },
            R.string.weekly_choose_time)
        form.addView(times)
        val note = label("")
        form.addView(note)
        val message = label("").apply { accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE }
        form.addView(message)
        val initial = ordered.indexOfFirst { it.id == selected }.coerceAtLeast(0)
        classPicker.setSelection(initial)
        classPicker.onItemSelectedListener = object : android.widget.AdapterView.OnItemSelectedListener {
            override fun onNothingSelected(parent: android.widget.AdapterView<*>?) = Unit
            override fun onItemSelected(parent: android.widget.AdapterView<*>?, view: View?, position: Int, id: Long) {
                val course = ordered[position]
                boxes.forEachIndexed { i, box -> box.isChecked = i in course.days }
                times.setSelection((course.start_minute?.let { starts.indexOf(it) } ?: -1) + 1)
                note.isVisible = course.start_minute != null || course.days.isNotEmpty()
                note.setText(R.string.weekly_existing_note)
                message.text = ""
            }
        }
        val editor = launchDialog(redesignAlertDialog(this)
            .setTitle(if (selected == null) R.string.weekly_add else R.string.weekly_edit)
            .setView(scroll(form))
            .setNegativeButton(R.string.weekly_cancel, null)
            .setPositiveButton(R.string.weekly_save, null).create())
        val save = editor.getButton(AlertDialog.BUTTON_POSITIVE)
        val cancel = editor.getButton(AlertDialog.BUTTON_NEGATIVE)
        save.setOnClickListener {
            val pickedDays = boxes.indices.filter { boxes[it].isChecked }
            val start = starts.getOrNull(times.selectedItemPosition - 1)
            if (pickedDays.isEmpty() || start == null) {
                message.setText(R.string.weekly_invalid)
                return@setOnClickListener
            }
            val course = ordered[classPicker.selectedItemPosition]
            fun saving(active: Boolean) {
                listOf(save, cancel, classPicker, times).forEach { it.isEnabled = !active }
                boxes.forEach { it.isEnabled = !active }
                editor.setCancelable(!active)
                editor.setCanceledOnTouchOutside(!active)
            }
            saving(true)
            message.setText(R.string.weekly_saving)
            lifecycleScope.launch {
                try {
                    api.save(course.id, WeeklySelection(pickedDays, start))
                    editor.dismiss()
                    Toast.makeText(this@TeacherWeeklyScheduleActivity, R.string.weekly_saved, Toast.LENGTH_SHORT).show()
                    refresh()
                } catch (e: CancellationException) {
                    throw e
                } catch (error: Exception) {
                    val detail = (error as? HttpException)?.let { http ->
                        runCatching { JSONObject(http.response()?.errorBody()?.string().orEmpty()).opt("detail") as? String }.getOrNull()
                    }
                    message.text = detail ?: getString(R.string.weekly_save_error)
                    saving(false)
                }
            }
        }
    }

    private fun courseLabel(course: WeeklyCourse): String = getString(R.string.weekly_with_code, course.name,
        course.code.ifBlank { getString(R.string.weekly_no_code) })

    private fun spinner(labels: List<String>, description: Int) = Spinner(this).apply {
        contentDescription = getString(description)
        adapter = ArrayAdapter(this@TeacherWeeklyScheduleActivity, android.R.layout.simple_spinner_item, labels).apply {
            setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item)
        }
        minimumHeight = resources.getDimensionPixelSize(R.dimen.min_touch_target)
    }

    private fun label(value: String) = TextView(this).apply {
        text = value
        textSize = 15f
        setTextColor(UiColors.resolve(this@TeacherWeeklyScheduleActivity, R.color.ds_text_primary))
        val inset = resources.getDimensionPixelSize(R.dimen.spacing_xs)
        setPadding(0, inset, 0, inset)
    }

    private fun panel() = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        layoutDirection = View.LAYOUT_DIRECTION_RTL
        val inset = resources.getDimensionPixelSize(R.dimen.spacing_normal)
        setPadding(inset, inset, inset, inset)
    }

    private fun scroll(panel: LinearLayout) = ScrollView(this).apply { addView(panel, MATCH_PARENT, WRAP_CONTENT) }

    private fun launchDialog(next: AlertDialog): AlertDialog {
        dialog?.dismiss()
        dialog = next
        next.show()
        next.window?.decorView?.layoutDirection = View.LAYOUT_DIRECTION_RTL
        return next
    }

    override fun onDestroy() {
        dialog?.dismiss()
        super.onDestroy()
    }
}
