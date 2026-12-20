package com.example.kharazmiadmin

import android.content.Context
import android.util.AttributeSet
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import androidx.recyclerview.widget.DiffUtil
import androidx.recyclerview.widget.ListAdapter
import androidx.recyclerview.widget.RecyclerView

/** Keep long rosters scrollable without pushing the selected student's form off-screen. */
class InvoiceRosterList @JvmOverloads constructor(
    context: Context, attrs: AttributeSet? = null, defStyleAttr: Int = 0,
) : RecyclerView(context, attrs, defStyleAttr) {
    override fun onMeasure(widthSpec: Int, heightSpec: Int) {
        val maxHeight = resources.getDimensionPixelSize(R.dimen.invoice_roster_max_height)
        val cap = if (View.MeasureSpec.getMode(heightSpec) == View.MeasureSpec.UNSPECIFIED) maxHeight
            else minOf(maxHeight, View.MeasureSpec.getSize(heightSpec))
        super.onMeasure(widthSpec, View.MeasureSpec.makeMeasureSpec(cap, View.MeasureSpec.AT_MOST))
    }
}

internal class ClassInvoiceRosterAdapter(private val onStudent: (StudentFullItem) -> Unit) :
    ListAdapter<StudentFullItem, ClassInvoiceRosterAdapter.Row>(Diff) {
    private var selectedEnrollment: Int? = null
    private var interactive = false

    class Row(val button: Button) : RecyclerView.ViewHolder(button)

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): Row = Row(
        LayoutInflater.from(parent.context).inflate(R.layout.item_invoice_roster_student, parent, false) as Button,
    )

    override fun onBindViewHolder(holder: Row, position: Int) {
        val student = getItem(position)
        val context = holder.button.context
        val selected = student.enrollment_id == selectedEnrollment
        val name = student.student_code?.takeIf { it > 0 }?.let { code ->
            context.getString(R.string.invoice_roster_student_code, student.student_name, code.toString())
        } ?: student.student_name
        val label = if (selected) context.getString(R.string.invoice_roster_selected_name, name) else name
        val (teacher, institute) = ClassInvoiceSelection.shares(student)
        holder.button.text = context.getString(R.string.invoice_roster_row, label,
            StudentProfileFormat.formatCurrency(teacher), StudentProfileFormat.formatCurrency(institute))
        holder.button.isSelected = selected
        holder.button.isEnabled = interactive
        holder.button.setOnClickListener {
            if (interactive) {
                currentList.firstOrNull { it.enrollment_id == student.enrollment_id }?.let(onStudent)
            }
        }
    }

    fun select(enrollmentId: Int) {
        if (selectedEnrollment == enrollmentId) return
        val old = currentList.indexOfFirst { it.enrollment_id == selectedEnrollment }
        selectedEnrollment = enrollmentId
        val new = currentList.indexOfFirst { it.enrollment_id == enrollmentId }
        if (old >= 0) notifyItemChanged(old)
        if (new >= 0) notifyItemChanged(new)
    }

    fun setInteractive(enabled: Boolean) {
        if (interactive == enabled) return
        interactive = enabled
        notifyItemRangeChanged(0, itemCount)
    }

    private object Diff : DiffUtil.ItemCallback<StudentFullItem>() {
        override fun areItemsTheSame(oldItem: StudentFullItem, newItem: StudentFullItem): Boolean =
            oldItem.enrollment_id == newItem.enrollment_id

        override fun areContentsTheSame(oldItem: StudentFullItem, newItem: StudentFullItem): Boolean = oldItem == newItem
    }
}
