package com.example.kharazmiadmin

import android.content.Context
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.*
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.textfield.TextInputEditText
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import ir.hamsaa.persiandatepicker.Listener
import ir.hamsaa.persiandatepicker.PersianDatePickerDialog
import ir.hamsaa.persiandatepicker.util.PersianCalendar
import java.util.Calendar

// API Models for Calendar
data class RoomCreateRequest(
    val name: String,
    val capacity: Int,
    val location: String,
    val equipment: String? = null
)

data class RoomItem(
    val id: Int,
    val name: String,
    val capacity: Int,
    val location: String,
    val equipment: String?,
    val active: Boolean
)

data class CalendarEventItem(
    val type: String,
    val title: String,
    val detail: String,
    val schedule: String
)

data class ConflictCheckRequest(
    val teacher_id: Int,
    val room_id: Int?,
    val days_of_week: String,
    val class_time: String,
    val student_ids: List<Int> = emptyList()
)

data class ConflictCheckResponse(
    val has_conflict: Boolean,
    val message: String,
    val details: List<String>
)


class CalendarActivity : BaseActivity() {
    private lateinit var flipper: ViewFlipper
    private lateinit var rvEvents: RecyclerView
    private lateinit var rvRooms: RecyclerView
    private lateinit var btnConflicts: Button
    private lateinit var btnRooms: Button
    private lateinit var btnBack: Button
    private lateinit var btnDate: Button
    private lateinit var btnAll: Button
    private lateinit var btnRoomSubmit: Button
    private lateinit var api: CalendarApi
    private lateinit var state: PeopleLoadState
    private var staff = false
    private var busy = false
    private var entries: List<CalendarEventItem> = emptyList()
    private var eventsLoaded = false
    private var selectedDate: String? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_calendar)
        val role = getSharedPreferences("UserCreds", Context.MODE_PRIVATE).getString("USER_SUB_ROLE", null)
        staff = role in listOf("admin", "secretary")
        flipper = findViewById(R.id.calendarFlipper)
        rvEvents = findViewById(R.id.rvEvents)
        rvRooms = findViewById(R.id.rvRooms)
        btnConflicts = findViewById(R.id.btnCheckConflicts)
        btnRooms = findViewById(R.id.btnManageRooms)
        btnBack = findViewById(R.id.btnBackToCalendar)
        btnDate = findViewById(R.id.btnCalendarDate)
        btnAll = findViewById(R.id.btnCalendarAll)
        btnRoomSubmit = findViewById(R.id.btnSubmitRoom)
        rvEvents.layoutManager = LinearLayoutManager(this)
        rvRooms.layoutManager = LinearLayoutManager(this)
        val staffActions = findViewById<View>(R.id.calendarStaffActions)
        staffActions.visibility = if (staff) View.VISIBLE else View.GONE
        findViewById<View>(R.id.calendarRoomForm).visibility = staffActions.visibility
        api = RetrofitClient.getInstance(this).create(CalendarApi::class.java)
        state = PeopleLoadState(this) { if (flipper.displayedChild == 0) loadEvents() else loadRooms() }
        selectedDate = savedInstanceState?.getString("calendar_selected_date")
        btnDate.setOnClickListener { pickDate() }
        btnAll.setOnClickListener { selectedDate = null; renderEvents() }
        btnConflicts.setOnClickListener { loadConflictOptions() }
        btnRooms.setOnClickListener { if (!busy && staff) { flipper.displayedChild = 1; loadRooms() } }
        btnBack.setOnClickListener { if (!busy) { flipper.displayedChild = 0; renderEvents() } }
        btnRoomSubmit.setOnClickListener { createRoom() }
        loadEvents()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putString("calendar_selected_date", selectedDate)
        super.onSaveInstanceState(outState)
    }

    private fun pickDate() {
        if (busy) return
        val today = PersianCalendar()
        val parts = selectedDate?.split('/')?.mapNotNull { it.toIntOrNull() }
        val (year, month, day) = if (parts != null && parts.size == 3) Triple(parts[0], parts[1], parts[2])
            else Triple(today.persianYear, today.persianMonth, today.persianDay)
        redesignPersianDatePicker(this)
            .setPositiveButtonString(getString(R.string.audit_trail_pick_ok))
            .setNegativeButton(getString(R.string.audit_trail_pick_cancel))
            .setTodayButton(getString(R.string.audit_trail_pick_today))
            .setTodayButtonVisible(true)
            .setMinYear(1395).setMaxYear(today.persianYear + 1)
            .setInitDate(year, month, day)
            .setTitleType(PersianDatePickerDialog.WEEKDAY_DAY_MONTH_YEAR)
            .setShowInBottomSheet(true)
            .setListener(object : Listener {
                override fun onDateSelected(persianCalendar: PersianCalendar?) {
                    val date = persianCalendar ?: return
                    selectedDate = JalaliUtils.formatJalali(date.persianYear, date.persianMonth, date.persianDay)
                    renderEvents()
                }
                override fun onDismissed() = Unit
            }).show()
    }

    private fun loadEvents() = runWork(R.string.cal_error, canRetry = true) {
        entries = api.getCalendarEvents()
        eventsLoaded = true
        renderEvents()
    }

    private fun renderEvents() {
        val date = selectedDate
        val visible = if (date == null) entries.map { it to dateFor(it) }
            .sortedWith(compareBy<Pair<CalendarEventItem, String?>> { it.second != null }.thenBy { it.second })
            .map { it.first }
        else entries.filter { dateFor(it) == date }
        btnDate.text = date?.let { getString(R.string.redesign_calendar_day, it) } ?: getString(R.string.redesign_calendar_pick_day)
        btnAll.visibility = if (date == null) View.GONE else View.VISIBLE
        findViewById<TextView>(R.id.tvCalendarScope).setText(
            if (date == null) R.string.redesign_calendar_all_scope else R.string.redesign_calendar_day_scope)
        rvEvents.adapter = CalendarAdapter(visible, { scheduleFor(it) }) { item -> showEvent(item) }
        when {
            !eventsLoaded -> state.failed(R.string.cal_error)
            visible.isEmpty() -> state.show(if (date == null) R.string.cal_not_found else R.string.redesign_calendar_day_empty, canRetry = false)
            else -> state.ready()
        }
    }

    private fun dateFor(item: CalendarEventItem): String? {
        if (item.type.equals("class", ignoreCase = true)) return null
        val parsed = JalaliUtils.parseProjectDate(item.schedule) ?: return null
        val (jy, jm, jd) = JalaliUtils.gregorianToJalali(parsed.get(Calendar.YEAR), parsed.get(Calendar.MONTH) + 1, parsed.get(Calendar.DAY_OF_MONTH))
        return JalaliUtils.formatJalali(jy, jm, jd)
    }

    private fun scheduleFor(item: CalendarEventItem): String = dateFor(item)
        ?: item.schedule.ifBlank { getString(R.string.ds_value_placeholder) }

    private fun showEvent(item: CalendarEventItem) {
        val scope = if (item.type.equals("class", ignoreCase = true)) R.string.redesign_calendar_weekly else R.string.redesign_calendar_event_date
        redesignAlertDialog(this)
            .setTitle(item.title)
            .setMessage(listOf(getString(scope, scheduleFor(item)), item.detail).filter { it.isNotBlank() }.joinToString("\n\n"))
            .setPositiveButton(R.string.btn_dismiss, null)
            .show()
    }

    private fun loadRooms() = runWork(R.string.cal_room_error, canRetry = true) { renderRooms() }

    private suspend fun renderRooms() {
        val rooms = api.getRoomsList()
        rvRooms.adapter = RoomsAdapter(rooms)
        if (rooms.isEmpty()) state.show(R.string.redesign_calendar_rooms_empty, canRetry = false) else state.ready()
    }

    private fun createRoom() {
        if (!staff || busy || flipper.displayedChild != 1) return
        val etName = findViewById<TextInputEditText>(R.id.etRoomName)
        val etCapacity = findViewById<TextInputEditText>(R.id.etRoomCapacity)
        val etLocation = findViewById<TextInputEditText>(R.id.etRoomLocation)
        val name = etName.text.toString().trim()
        val capacity = InputValidation.normalizeDigits(etCapacity.text.toString()).toIntOrNull()
        val location = etLocation.text.toString().trim()
        if (name.isBlank()) { etName.error = getString(R.string.cal_fill); return }
        if (capacity == null || capacity <= 0) { etCapacity.error = getString(R.string.redesign_calendar_capacity_invalid); return }
        if (location.isBlank()) { etLocation.error = getString(R.string.cal_fill); return }
        runWork(R.string.cal_room_fail, canRetry = false) {
            api.createRoom(RoomCreateRequest(name, capacity, location))
            listOf(etName, etCapacity, etLocation).forEach { it.text?.clear() }
            try {
                renderRooms()
                state.show(R.string.cal_room_done, canRetry = false)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                state.failed(R.string.cal_room_error)
            }
        }
    }

    private fun loadConflictOptions() {
        if (!staff) return
        runWork(R.string.redesign_calendar_choices_error, canRetry = false) {
            val teacherApi = RetrofitClient.getInstance(this).create(AddClassApi::class.java)
            val teachers = teacherApi.getTeachers().filter { it.id > 0 }
            val rooms = api.getRoomsList().filter { it.active && it.id > 0 }
            state.ready()
            if (teachers.isEmpty()) {
                state.show(R.string.redesign_calendar_teachers_empty, canRetry = false)
            } else showConflictCheckDialog(teachers, rooms)
        }
    }

    private fun showConflictCheckDialog(teachers: List<TeacherSimple>, rooms: List<RoomItem>) {
        val view = layoutInflater.inflate(R.layout.dialog_calendar_conflict, null)
        val teacherInput = view.findViewById<Spinner>(R.id.spCalendarTeacher)
        val roomInput = view.findViewById<Spinner>(R.id.spCalendarRoom)
        val dayInput = view.findViewById<TextInputEditText>(R.id.etCalendarPattern)
        val timeInput = view.findViewById<TextInputEditText>(R.id.etCalendarHour)
        val selectionError = view.findViewById<TextView>(R.id.tvCalendarSelectionError)
        val names = teachers.map { teacher ->
            val name = listOfNotNull(teacher.first_name, teacher.last_name).joinToString(" ").trim()
            getString(R.string.redesign_calendar_choice, name, teacher.id)
        }
        val roomLabels = rooms.map { getString(R.string.redesign_calendar_choice, it.name, it.id) }
        fun spinner(input: Spinner, items: List<String>) {
            input.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_item, items).apply {
                setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item)
            }
        }
        spinner(teacherInput, listOf(getString(R.string.redesign_calendar_choose_teacher)) + names)
        spinner(roomInput, listOf(getString(R.string.redesign_calendar_no_room)) + roomLabels)
        val dialog = redesignAlertDialog(this)
            .setTitle(R.string.cal_conflict_title)
            .setView(view)
            .setPositiveButton(R.string.cal_conflict_check, null)
            .setNegativeButton(R.string.common_cancel, null)
            .create()
        dialog.setOnShowListener {
            dialog.getButton(android.content.DialogInterface.BUTTON_POSITIVE).setOnClickListener {
                val teacher = teachers.getOrNull(teacherInput.selectedItemPosition - 1)
                if (teacher == null) { selectionError.visibility = View.VISIBLE; return@setOnClickListener }
                selectionError.visibility = View.GONE
                val room = rooms.getOrNull(roomInput.selectedItemPosition - 1)
                val day = dayInput.text.toString().trim()
                val time = timeInput.text.toString().trim()
                if (day.isBlank()) { dayInput.error = getString(R.string.redesign_calendar_pattern_required); return@setOnClickListener }
                if (time.isBlank()) { timeInput.error = getString(R.string.redesign_calendar_hour_required); return@setOnClickListener }
                val review = getString(R.string.redesign_calendar_conflict_scope, names[teacherInput.selectedItemPosition - 1],
                    room?.name ?: getString(R.string.redesign_calendar_no_room), day, time)
                dialog.dismiss()
                checkConflictsOnServer(ConflictCheckRequest(teacher.id, room?.id, day, time), review)
            }
        }
        dialog.show()
    }

    private fun checkConflictsOnServer(request: ConflictCheckRequest, summary: String) {
        if (!staff) return
        runWork(R.string.cal_conflict_error, canRetry = false) {
            val result = api.checkConflicts(request)
            state.ready()
            val findings = if (result.has_conflict) result.details.joinToString("\n\n").ifBlank { result.message }
                else getString(R.string.redesign_calendar_no_exact_clash)
            redesignAlertDialog(this)
                .setTitle(if (result.has_conflict) R.string.cal_conflict_found else R.string.redesign_calendar_no_match_title)
                .setMessage(summary + "\n\n" + findings + "\n\n" + getString(R.string.redesign_calendar_exact_note))
                .setPositiveButton(R.string.common_ok, null).show()
        }
    }

    private fun runWork(error: Int, canRetry: Boolean, block: suspend () -> Unit) {
        if (busy) return
        busy = true
        val buttons = listOf(btnDate, btnAll, btnConflicts, btnRooms, btnBack, btnRoomSubmit)
        buttons.forEach { it.isEnabled = false }
        state.loading()
        lifecycleScope.launch {
            try {
                block()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                state.show(error, canRetry)
            } finally {
                busy = false
                buttons.forEach { it.isEnabled = true }
            }
        }
    }
}

class CalendarAdapter(
    private val list: List<CalendarEventItem>,
    private val schedule: (CalendarEventItem) -> String,
    private val onClick: (CalendarEventItem) -> Unit
) : RecyclerView.Adapter<CalendarAdapter.VH>() {

    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val title: TextView = v.findViewById(R.id.tvEventTitle)
        val type: TextView = v.findViewById(R.id.tvEventType)
        val detail: TextView = v.findViewById(R.id.tvEventDetail)
        val schedule: TextView = v.findViewById(R.id.tvEventSchedule)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
        val v = LayoutInflater.from(parent.context).inflate(R.layout.item_calendar_event, parent, false)
        return VH(v)
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = list[position]
        holder.title.text = item.title
        holder.detail.text = item.detail
        holder.detail.visibility = if (item.detail.isBlank()) View.GONE else View.VISIBLE
        val scheduleLabel = if (item.type.equals("class", ignoreCase = true)) R.string.redesign_calendar_weekly
            else R.string.redesign_calendar_event_date
        holder.schedule.text = holder.itemView.context.getString(scheduleLabel, schedule(item))
        holder.itemView.setOnClickListener { onClick(item) }

        val typeVal = item.type.lowercase()
        holder.type.text = when (typeVal) {
            "class" -> holder.itemView.context.getString(R.string.cal_type_class)
            "exam" -> holder.itemView.context.getString(R.string.cal_type_exam)
            "homework deadline" -> holder.itemView.context.getString(R.string.cal_type_hw)
            "payment due" -> holder.itemView.context.getString(R.string.cal_type_pay)
            else -> item.type
        }
    }

    override fun getItemCount() = list.size
}

class RoomsAdapter(
    private val list: List<RoomItem>
) : RecyclerView.Adapter<RoomsAdapter.VH>() {

    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val name: TextView = v.findViewById(R.id.tvRoomName)
        val capacity: TextView = v.findViewById(R.id.tvRoomCapacity)
        val location: TextView = v.findViewById(R.id.tvRoomLocation)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
        val v = LayoutInflater.from(parent.context).inflate(R.layout.item_room, parent, false)
        return VH(v)
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = list[position]
        holder.name.text = holder.itemView.context.getString(R.string.cal_room_row, item.name)
        holder.capacity.text = holder.itemView.context.getString(R.string.cal_cap_row, item.capacity)
        holder.location.text = holder.itemView.context.getString(R.string.cal_loc_row, item.location)
    }

    override fun getItemCount() = list.size
}
