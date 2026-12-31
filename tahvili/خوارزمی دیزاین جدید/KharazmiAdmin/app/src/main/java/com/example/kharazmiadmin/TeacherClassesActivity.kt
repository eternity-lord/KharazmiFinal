package com.example.kharazmiadmin

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import android.widget.Toast
import androidx.core.text.BidiFormatter
import androidx.core.text.TextDirectionHeuristicsCompat
import androidx.core.view.isVisible
import androidx.core.widget.doAfterTextChanged
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.DiffUtil
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.ListAdapter
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.appbar.MaterialToolbar
import com.google.android.material.textfield.TextInputEditText
import java.text.NumberFormat
import java.util.Locale
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch

class TeacherClassesActivity : BaseActivity() {
    companion object {
        private const val EXTRA_TEACHER = "TEACHER_ID"
        fun open(context: Context, teacherId: Int) = Intent(context, TeacherClassesActivity::class.java)
            .putExtra(EXTRA_TEACHER, teacherId)
    }

    private val api by lazy { RetrofitClient.getInstance(this).create(TeacherPanelApi::class.java) }
    private val rows = TeacherClassSummaryAdapter(::openClass)
    private lateinit var search: TextInputEditText
    private lateinit var status: TextView
    private lateinit var retry: View
    private var teacherId = -1
    private var request: Job? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_teacher_classes)
        teacherId = intent.getIntExtra(EXTRA_TEACHER, -1)
        findViewById<MaterialToolbar>(R.id.teacherClassesToolbar).setNavigationOnClickListener { finish() }
        search = findViewById(R.id.teacherClassesSearch)
        status = findViewById(R.id.teacherClassesStatus)
        retry = findViewById(R.id.teacherClassesRetry)
        findViewById<RecyclerView>(R.id.teacherClassesList).apply {
            layoutManager = LinearLayoutManager(this@TeacherClassesActivity)
            adapter = rows
        }
        search.doAfterTextChanged { load(debounce = true) }
        retry.setOnClickListener { load() }
    }

    override fun onResume() {
        super.onResume()
        load()
    }

    private fun load(debounce: Boolean = false) {
        request?.cancel()
        val query = search.text?.toString()?.trim()?.takeIf { it.isNotEmpty() }
        if (debounce) rows.submitList(emptyList())
        status.isVisible = true
        retry.isVisible = false
        status.setText(R.string.message_loading)
        if (teacherId <= 0) {
            status.setText(R.string.teacher_classes_load_error)
            return
        }
        request = lifecycleScope.launch {
            try {
                if (debounce) delay(300)
                val items = api.getMyClasses(teacherId, query, cardSummary = true)
                ensureActive()
                rows.submitList(items)
                status.isVisible = items.isEmpty()
                if (items.isEmpty()) status.setText(
                    if (query == null) R.string.tdash_class_list_empty else R.string.tdash_class_search_empty
                )
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                ensureActive()
                status.setText(R.string.teacher_classes_load_error)
                retry.isVisible = true
            }
        }
    }

    private fun openClass(item: TeacherClassItem) {
        if (item.is_suspended) {
            Toast.makeText(this, R.string.common_class_activate, Toast.LENGTH_LONG).show()
            return
        }
        val destination = if (item.is_admin_approved) ClassDetailActivity::class.java else ClassSetupActivity::class.java
        startActivity(Intent(this, destination).apply {
            putExtra("CLASS_ID", item.id)
            putExtra("CLASS_NAME", item.title)
            putExtra("IS_SUSPENDED", item.is_suspended)
        })
    }
}

internal fun teacherClassGenderLabel(raw: String?): Int = when (raw?.trim()?.lowercase(Locale.ROOT)
    ?.replace('ي', 'ی')?.replace('ك', 'ک')?.filterNot { it.isWhitespace() || it == '\u200c' }) {
    "female", "دختر", "دخترانه", "خانم", "خانمها", "زن", "بانوان" -> R.string.teacher_classes_gender_female
    "male", "پسر", "پسرانه", "آقا", "آقایان", "مرد" -> R.string.teacher_classes_gender_male
    "mixed", "مختلط" -> R.string.teacher_classes_gender_mixed
    else -> R.string.teacher_classes_gender_unknown
}

internal fun teacherClassRosterLabel(context: Context, item: TeacherClassItem, digits: NumberFormat): String {
    val count = item.student_count?.let { context.getString(R.string.teacher_classes_count, digits.format(it)) }
        ?: context.getString(R.string.teacher_classes_count_unknown)
    return context.getString(R.string.teacher_classes_roster, count,
        context.getString(teacherClassGenderLabel(item.gender_type)))
}

internal class TeacherClassSummaryAdapter(private val open: (TeacherClassItem) -> Unit) :
    ListAdapter<TeacherClassItem, TeacherClassSummaryAdapter.Row>(object : DiffUtil.ItemCallback<TeacherClassItem>() {
        override fun areItemsTheSame(oldItem: TeacherClassItem, newItem: TeacherClassItem) = oldItem.id == newItem.id
        override fun areContentsTheSame(oldItem: TeacherClassItem, newItem: TeacherClassItem) = oldItem == newItem
    }) {
    private val digits = NumberFormat.getIntegerInstance(Locale.forLanguageTag("fa-IR"))

    class Row(view: View) : RecyclerView.ViewHolder(view) {
        val title: TextView = view.findViewById(R.id.teacherClassSummaryTitle)
        val code: TextView = view.findViewById(R.id.teacherClassSummaryCode)
        val roster: TextView = view.findViewById(R.id.teacherClassSummaryRoster)
        val state: TextView = view.findViewById(R.id.teacherClassSummaryState)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int) = Row(LayoutInflater.from(parent.context)
        .inflate(R.layout.item_teacher_class_summary, parent, false))

    override fun onBindViewHolder(holder: Row, position: Int) {
        val item = getItem(position)
        val context = holder.itemView.context
        holder.title.text = item.title?.trim()?.takeIf { it.isNotEmpty() } ?: context.getString(R.string.common_unknown_class)
        val code = item.code?.trim()?.takeIf { it.isNotEmpty() }
        holder.code.isVisible = code != null
        holder.code.text = code?.let { context.getString(R.string.tdash_code_row,
            BidiFormatter.getInstance(true).unicodeWrap(it, TextDirectionHeuristicsCompat.LTR)) }
        holder.roster.text = teacherClassRosterLabel(context, item, digits)
        val state = when {
            item.is_suspended -> R.string.cdetail_susp
            !item.is_admin_approved -> R.string.tdash_pending
            else -> null
        }
        holder.state.isVisible = state != null
        holder.state.text = state?.let { context.getString(it) }
        holder.itemView.contentDescription = listOfNotNull(holder.title.text, holder.code.text, holder.roster.text,
            holder.state.text).filter { it.isNotBlank() }.joinToString("، ")
        holder.itemView.setOnClickListener { open(item) }
    }
}
