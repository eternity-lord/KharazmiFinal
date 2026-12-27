package com.example.kharazmiadmin

import android.content.Context
import android.os.Bundle
import android.view.View
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.OnBackPressedCallback
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.isVisible
import androidx.core.widget.NestedScrollView
import androidx.core.widget.doAfterTextChanged
import androidx.lifecycle.lifecycleScope
import com.google.android.material.card.MaterialCardView
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.google.android.material.textfield.TextInputEditText
import java.text.NumberFormat
import java.util.Locale
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import retrofit2.HttpException

class SessionCountsActivity : BaseActivity() {
    private val api by lazy { RetrofitClient.getInstance(this).create(SessionCountsApi::class.java) }
    private val persianNumber = NumberFormat.getIntegerInstance(Locale.forLanguageTag("fa-IR"))
    private val periodIds = listOf(R.string.session_counts_today, R.string.session_counts_month, R.string.session_counts_year)
    private val periodKeys = listOf("today", "month", "year")
    private val groupIds = listOf(R.string.session_counts_students, R.string.session_counts_teachers, R.string.session_counts_classes)
    private val groupKeys = listOf("student", "teacher", "class")
    private val sortIds = listOf(R.string.session_counts_sort_count, R.string.session_counts_sort_name)
    private val sortKeys = listOf("count", "name")
    private lateinit var periodCards: List<MaterialCardView>
    private lateinit var search: TextInputEditText
    private lateinit var scroll: NestedScrollView
    private lateinit var list: LinearLayout
    private var period = 0
    private var group = groupKeys.indexOf("teacher")
    private var sort = 0
    private var branchId: Int? = null
    private var overviewOffset = 0
    private var detailOffset = 0
    private var overviewY = 0
    private var entityId: Int? = null
    private var entityName: String? = null
    private var summary: SessionCountsOverview? = null
    private var request: Job? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_session_counts)
        scroll = findViewById(R.id.sessionCountsScroll)
        list = findViewById(R.id.sessionCountsList)
        search = findViewById(R.id.sessionCountsSearch)
        period = savedInstanceState?.getInt("period") ?: 0
        group = savedInstanceState?.getInt("group", group) ?: group
        sort = savedInstanceState?.getInt("sort") ?: 0
        branchId = savedInstanceState?.getInt("branch")?.takeIf { it > 0 }
        overviewOffset = savedInstanceState?.getInt("overviewOffset") ?: 0
        detailOffset = savedInstanceState?.getInt("detailOffset") ?: 0
        overviewY = savedInstanceState?.getInt("overviewY") ?: 0
        entityId = savedInstanceState?.getInt("entity")?.takeIf { it > 0 }
        entityName = savedInstanceState?.getString("entityName")
        search.isSaveEnabled = false
        search.setText(savedInstanceState?.getString("query").orEmpty())
        val container = findViewById<LinearLayout>(R.id.sessionCountsPeriods)
        periodCards = periodIds.mapIndexed { index, _ ->
            (layoutInflater.inflate(R.layout.item_session_count_period, container, false) as MaterialCardView).also { card ->
                card.setOnClickListener {
                    hideKeyboard()
                    period = index
                    resetOverview()
                }
                container.addView(card)
            }
        }
        search.doAfterTextChanged { overviewOffset = 0; load(debounce = true) }
        search.setOnEditorActionListener { _, action, _ ->
            if (action == EditorInfo.IME_ACTION_SEARCH) {
                hideKeyboard()
                resetOverview()
                true
            } else false
        }
        view(R.id.sessionCountsGroup).setOnClickListener {
            choose(R.string.session_counts_choose_group, groupIds, group) { group = it; resetOverview() }
        }
        view(R.id.sessionCountsSort).setOnClickListener {
            choose(R.string.session_counts_choose_sort, sortIds, sort) { sort = it; resetOverview() }
        }
        view(R.id.sessionCountsBranch).setOnClickListener { chooseBranch() }
        view(R.id.sessionCountsRefresh).setOnClickListener { hideKeyboard(); load() }
        view(R.id.sessionCountsRetry).setOnClickListener { load() }
        view(R.id.sessionCountsPrev).setOnClickListener { page(-1) }
        view(R.id.sessionCountsNext).setOnClickListener { page(1) }
        view(R.id.btnSessionCountsBack).setOnClickListener { leaveDetailOrFinish() }
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() = leaveDetailOrFinish()
        })
        load()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putInt("period", period)
        outState.putInt("group", group)
        outState.putInt("sort", sort)
        outState.putInt("branch", branchId ?: 0)
        outState.putInt("overviewOffset", overviewOffset)
        outState.putInt("detailOffset", detailOffset)
        outState.putInt("overviewY", if (entityId == null) scroll.scrollY else overviewY)
        outState.putInt("entity", entityId ?: 0)
        outState.putString("entityName", entityName)
        outState.putString("query", search.text?.toString())
    }

    private fun view(id: Int): View = findViewById(id)
    private fun text(id: Int): TextView = findViewById(id)
    private fun number(value: Number): String = persianNumber.format(value)
    private fun digits(value: String): String = value.map { c -> if (c in '0'..'9') '۰' + (c - '0') else c }.joinToString("")
    private fun count(value: Long): String = getString(R.string.session_counts_kpi_value, number(value))
    private fun statuses(present: Long, absent: Long, excused: Long): String =
        getString(R.string.session_counts_status_totals, number(present), number(absent), number(excused))
    private fun hideKeyboard() {
        (getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager).hideSoftInputFromWindow(search.windowToken, 0)
        search.clearFocus()
    }

    private fun leaveDetailOrFinish() {
        if (entityId == null) { finish(); return }
        entityId = null
        entityName = null
        load(restoreScroll = true)
    }

    private fun resetOverview() {
        overviewOffset = 0
        hideKeyboard()
        load()
    }

    private fun choose(title: Int, entries: List<Int>, selected: Int, onChoice: (Int) -> Unit) {
        hideKeyboard()
        MaterialAlertDialogBuilder(this).setTitle(title)
            .setSingleChoiceItems(entries.map { getString(it) }.toTypedArray(), selected) { dialog, index ->
                dialog.dismiss(); onChoice(index)
            }.setNegativeButton(R.string.common_cancel, null).show()
    }

    private fun chooseBranch() {
        val options = summary?.branches.orEmpty()
        if (options.isEmpty()) return
        hideKeyboard()
        val labels = listOf(getString(R.string.session_counts_all)) + options.map { it.name }
        val selected = options.indexOfFirst { it.id == branchId } + 1
        MaterialAlertDialogBuilder(this).setTitle(R.string.session_counts_choose_branch)
            .setSingleChoiceItems(labels.toTypedArray(), selected) { dialog, index ->
                dialog.dismiss()
                val next = options.getOrNull(index - 1)?.id
                if (next != branchId) {
                    branchId = next
                    // Invalidate the old counts, while keeping the branch picker usable during loading/retry.
                    summary = summary?.copy(periods = emptyMap(), items = emptyList(), total = 0)
                    resetOverview()
                }
            }.setNegativeButton(R.string.common_cancel, null).show()
    }

    private fun renderNavigation() {
        val detail = entityId != null
        view(R.id.sessionCountsOverview).isVisible = !detail
        view(R.id.sessionCountsDetailHeading).isVisible = detail
        val heading = if (detail) R.string.session_counts_detail_title else R.string.session_counts_title
        text(R.id.sessionCountsTitle).setText(heading)
        ViewCompat.setAccessibilityPaneTitle(scroll, getString(heading))
        val selectedPeriod = summary?.periods?.get(periodKeys[period])?.label ?: getString(periodIds[period])
        text(R.id.sessionCountsDetailHeading).text = getString(R.string.session_counts_detail_heading, entityName.orEmpty(), digits(selectedPeriod))
        text(R.id.sessionCountsSelected).text = getString(R.string.session_counts_selected, getString(periodIds[period]))
        text(R.id.sessionCountsGroup).text = getString(R.string.session_counts_group, getString(groupIds[group]))
        text(R.id.sessionCountsSort).text = getString(R.string.session_counts_sort, getString(sortIds[sort]))
        view(R.id.sessionCountsTeacherNote).isVisible = group == 1
        val choices = summary?.branches.orEmpty()
        view(R.id.sessionCountsBranch).isVisible = choices.isNotEmpty()
        text(R.id.sessionCountsBranch).text = getString(R.string.session_counts_branch,
            choices.firstOrNull { it.id == branchId }?.name ?: getString(R.string.session_counts_all))
        val fixed = summary?.branchName
        view(R.id.sessionCountsFixedBranch).isVisible = fixed != null
        text(R.id.sessionCountsFixedBranch).text = fixed?.let { getString(R.string.session_counts_branch, it) }.orEmpty()
        for ((index, card) in periodCards.withIndex()) {
            val item = summary?.periods?.get(periodKeys[index])
            val title = getString(periodIds[index])
            val date = item?.label?.let(::digits).orEmpty()
            val value = item?.let { count(it.count) } ?: getString(R.string.session_counts_unknown)
            card.findViewById<TextView>(R.id.sessionPeriodTitle).text = title
            card.findViewById<TextView>(R.id.sessionPeriodDate).apply { text = date; isVisible = date.isNotEmpty() }
            card.findViewById<TextView>(R.id.sessionPeriodCount).text = value
            card.contentDescription = if (date.isEmpty()) title else getString(R.string.session_counts_period_text, title, date, value)
            card.isSelected = index == period
            card.strokeWidth = (resources.displayMetrics.density * if (index == period) 2 else 1).toInt()
            card.strokeColor = ContextCompat.getColor(this, if (index == period) R.color.ds_accent else R.color.ds_border)
        }
    }

    private fun state(message: Int?, busy: Boolean = false, retry: Boolean = false) {
        val initialOverview = busy && entityId == null && summary == null && scroll.scrollY == 0
        view(R.id.sessionCountsInitialLoading).isVisible = initialOverview
        view(R.id.sessionCountsProgress).isVisible = busy && !initialOverview
        view(R.id.sessionCountsRetry).isVisible = retry
        text(R.id.sessionCountsMessage).apply {
            isVisible = message != null && !initialOverview
            if (message != null) setText(message) else text = null
        }
    }

    private fun load(debounce: Boolean = false, restoreScroll: Boolean = false) {
        request?.cancel()
        val selectedEntity = entityId
        val key = periodKeys[period]
        val category = groupKeys[group]
        val branch = branchId
        val ordering = sortKeys[sort]
        val query = search.text?.toString()?.trim().orEmpty()
        val offset = if (selectedEntity == null) overviewOffset else detailOffset
        renderNavigation()
        state(R.string.session_counts_loading, busy = true)
        list.removeAllViews()
        view(R.id.sessionCountsPager).isVisible = false
        request = lifecycleScope.launch {
            try {
                if (debounce) delay(300)
                if (selectedEntity == null) {
                    val value = api.overview(key, category, ordering, query, branch, offset)
                    summary = value
                    renderNavigation()
                    if (offset != 0 && value.items.isEmpty()) { overviewOffset = 0; load(); return@launch }
                    state(if (value.items.isEmpty()) if (query.isEmpty()) R.string.session_counts_empty else R.string.session_counts_no_match else null)
                    if (value.items.isNotEmpty()) {
                        text(R.id.sessionCountsMessage).apply {
                            text = getString(R.string.session_counts_results, number(value.total))
                            isVisible = true
                        }
                    }
                    value.items.forEach(::renderGroup)
                    renderPager(offset, value.total)
                    if (restoreScroll) scroll.post { scroll.scrollTo(0, overviewY) }
                } else {
                    val value = api.details(category, selectedEntity, key, branch, offset)
                    text(R.id.sessionCountsDetailHeading).text = getString(R.string.session_counts_detail_heading,
                        entityName.orEmpty(), digits(value.label))
                    if (offset != 0 && value.items.isEmpty()) { detailOffset = 0; load(); return@launch }
                    state(if (value.items.isEmpty()) R.string.session_counts_details_empty else null)
                    value.items.forEach(::renderMeeting)
                    renderPager(offset, value.total)
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (failure: Exception) {
                val denied = failure is HttpException && failure.code() in setOf(401, 403)
                if (denied) { summary = null; renderNavigation() }
                state(if (denied) R.string.session_counts_denied else R.string.session_counts_error, retry = !denied)
            }
        }
    }

    private fun renderGroup(entry: SessionCountsGroup) {
        val fields = when (group) {
            0 -> listOf(statuses(entry.present, entry.absent, entry.excused),
                if (entry.other > 0) getString(R.string.session_counts_other_status, number(entry.other)) else "")
            1 -> listOf(getString(R.string.session_counts_classes_count, number(entry.classCount)))
            else -> listOfNotNull(entry.lastDate?.let { getString(R.string.session_counts_last_date, digits(it)) },
                entry.code?.let { getString(R.string.session_counts_code, digits(it)) })
        }
        row(entry.name, count(entry.count), fields.filter { it.isNotBlank() }.joinToString("\n")) {
            hideKeyboard()
            overviewY = scroll.scrollY
            entityId = entry.id
            entityName = entry.name
            detailOffset = 0
            load()
            scroll.scrollTo(0, 0)
        }
    }

    private fun renderMeeting(entry: SessionCountsMeeting) {
        val status = if (group == 0) getString(when (entry.attendanceStatus) {
            "present" -> R.string.session_counts_present
            "late" -> R.string.session_counts_late
            "absent" -> R.string.session_counts_absent
            "excused" -> R.string.session_counts_excused
            else -> R.string.session_counts_other
        }) else statuses(entry.present, entry.absent, entry.excused)
        val info = listOfNotNull(getString(R.string.session_counts_teacher, entry.teacherName),
            entry.code?.let { getString(R.string.session_counts_session_code, number(it)) }, status)
        row(entry.className, digits(entry.date), info.joinToString("\n"))
    }

    private fun row(title: String, meta: String, sub: String, onClick: (() -> Unit)? = null) {
        val card = layoutInflater.inflate(R.layout.item_session_count_row, list, false) as MaterialCardView
        card.findViewById<TextView>(R.id.sessionRowTitle).text = title
        card.findViewById<TextView>(R.id.sessionRowMeta).text = meta
        card.findViewById<TextView>(R.id.sessionRowSub).apply { text = sub; isVisible = sub.isNotBlank() }
        if (onClick != null) {
            card.contentDescription = listOf(title, meta, sub).filter { it.isNotBlank() }.joinToString("، ")
            card.getChildAt(0).importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS
            card.setOnClickListener { onClick() }
        }
        card.isFocusable = onClick != null
        card.isClickable = onClick != null
        list.addView(card)
    }

    private fun page(direction: Int) {
        if (entityId == null) overviewOffset = (overviewOffset + direction * PAGE_SIZE).coerceAtLeast(0)
        else detailOffset = (detailOffset + direction * PAGE_SIZE).coerceAtLeast(0)
        load()
        scroll.post { scroll.scrollTo(0, if (entityId == null) view(R.id.sessionCountsSort).let { (it.parent as View).top + it.top } else 0) }
    }

    private fun renderPager(offset: Int, total: Int) {
        view(R.id.sessionCountsPager).isVisible = offset > 0 || total > PAGE_SIZE
        findViewById<Button>(R.id.sessionCountsPrev).isEnabled = offset > 0
        findViewById<Button>(R.id.sessionCountsNext).isEnabled = offset + PAGE_SIZE < total
        text(R.id.sessionCountsPage).text = getString(R.string.session_counts_page,
            number(offset / PAGE_SIZE + 1), number(((total.toLong() + PAGE_SIZE - 1) / PAGE_SIZE).coerceAtLeast(1)))
    }

    private companion object { const val PAGE_SIZE = 30 }
}
