package com.example.kharazmiadmin

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.core.view.isVisible
import androidx.core.widget.doAfterTextChanged
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.ListAdapter
import androidx.recyclerview.widget.DiffUtil
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import com.google.android.material.textfield.TextInputEditText
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import org.json.JSONObject
import retrofit2.HttpException

class PeopleArchiveActivity : BaseActivity() {
    private lateinit var api: PeopleArchiveApi
    private lateinit var search: TextInputEditText
    private lateinit var status: TextView
    private lateinit var more: MaterialButton
    private lateinit var retry: MaterialButton
    private lateinit var adapter: PeopleAdapter
    private var kind = "students"
    private var cursor: Int? = null
    private var rows = emptyList<ArchivedPerson>()
    private var loadJob: Job? = null
    private var changing = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_people_archive)
        api = RetrofitClient.getInstance(this).create(PeopleArchiveApi::class.java)
        search = findViewById(R.id.etPeopleArchiveSearch)
        status = findViewById(R.id.tvPeopleArchiveStatus)
        more = findViewById(R.id.btnPeopleArchiveMore)
        retry = findViewById(R.id.btnPeopleArchiveRetry)
        adapter = PeopleAdapter(::showActions)
        findViewById<RecyclerView>(R.id.rvPeopleArchive).apply {
            layoutManager = LinearLayoutManager(this@PeopleArchiveActivity)
            adapter = this@PeopleArchiveActivity.adapter
        }
        findViewById<View>(R.id.btnPeopleArchiveBack).setOnClickListener { finish() }
        findViewById<View>(R.id.btnLegacyFinance).setOnClickListener {
            if (!changing) showLegacyFinance(api, ::errorText)
        }
        findViewById<android.widget.RadioGroup>(R.id.rgPeopleArchiveKind).setOnCheckedChangeListener { _, checked ->
            kind = if (checked == R.id.rbPeopleArchiveTeachers) "teachers" else "students"
            load()
        }
        search.doAfterTextChanged { load(debounce = true) }
        more.setOnClickListener { load(append = true) }
        retry.setOnClickListener { load(append = rows.isNotEmpty() && cursor != null) }
        load()
    }

    private fun load(append: Boolean = false, debounce: Boolean = false) {
        if (changing) return
        loadJob?.cancel()
        val requestedKind = kind
        val query = search.text?.toString()?.trim().orEmpty()
        val before = if (append) cursor ?: return else null
        if (!append) {
            cursor = null
            rows = emptyList()
            adapter.submitList(rows)
        }
        retry.isVisible = false
        more.isVisible = false
        status.isVisible = true
        status.setText(if (append) R.string.redesign_people_archive_loading_more else R.string.people_archive_loading)
        loadJob = lifecycleScope.launch {
            try {
                if (debounce) delay(300)
                val page = api.list(requestedKind, query, before)
                ensureActive()
                rows = rows + page.items
                adapter.submitList(rows)
                cursor = page.next_cursor
                more.isVisible = cursor != null
                renderCount()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                status.text = if (append) getString(R.string.redesign_people_archive_more_error, rows.size) else errorText(error)
                retry.isVisible = true
            }
        }
    }

    private fun renderCount() {
        status.isVisible = true
        status.text = if (rows.isEmpty()) getString(R.string.people_archive_empty)
                      else getString(R.string.redesign_people_archive_count, rows.size)
    }

    private fun showActions(person: ArchivedPerson) {
        if (changing || loadJob?.isActive == true || person !in rows) return
        val selectedKind = kind
        val options = if (person.can_purge || selectedKind == "students") arrayOf(getString(R.string.people_archive_restore), getString(R.string.people_archive_purge))
                      else arrayOf(getString(R.string.people_archive_restore))
        redesignAlertDialog(this).setTitle(personLabel(person))
            .setItems(options) { _, which -> showConfirmation(selectedKind, person, purge = which == 1) }
            .setNegativeButton(R.string.common_cancel, null).show()
    }

    private fun showConfirmation(selectedKind: String, person: ArchivedPerson, purge: Boolean) {
        val title = if (purge) R.string.people_archive_purge else R.string.people_archive_restore
        val message = when {
            !purge -> R.string.people_archive_confirm_restore
            selectedKind == "students" && !person.can_purge -> R.string.people_archive_confirm_student_history
            else -> R.string.people_archive_confirm_purge
        }
        val dialog = redesignAlertDialog(this).setTitle(title).setMessage(getString(message, personLabel(person)))
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(title) { _, _ -> change(selectedKind, person, purge) }.show()
        if (purge) dialog.getButton(AlertDialog.BUTTON_POSITIVE).setTextColor(UiColors.resolve(this, R.color.status_danger))
    }

    private fun change(selectedKind: String, person: ArchivedPerson, purge: Boolean) {
        if (changing || selectedKind != kind || person !in rows || (purge && !person.can_purge && selectedKind != "students")) return
        changing = true
        loadJob?.cancel()
        val inputs = listOf(search, more, retry, findViewById<View>(R.id.rbPeopleArchiveStudents), findViewById<View>(R.id.rbPeopleArchiveTeachers))
        inputs.forEach { it.isEnabled = false }
        status.isVisible = true
        status.setText(if (purge) R.string.redesign_people_archive_purging else R.string.redesign_people_archive_restoring)
        lifecycleScope.launch {
            val success = try {
                val code = person.code ?: 0
                val confirmation = if (selectedKind == "students" && !person.can_purge)
                    "remove_student_identity_keep_history" else "permanent_delete"
                val result = if (purge) api.purge(selectedKind, person.id, ArchivePurgeConfirmation(code, confirmation))
                             else api.restore(selectedKind, person.id, ArchiveTarget(code))
                val teacher = selectedKind == "teachers"
                CacheManager.clearByPrefix(this@PeopleArchiveActivity, if (teacher) "person_list_TEACHER" else "person_list_STUDENT")
                CacheManager.clear(this@PeopleArchiveActivity, if (teacher) "teacher_full_profile_${person.id}" else "student_full_profile_${person.id}")
                CacheManager.clearByPrefix(this@PeopleArchiveActivity, "today_summary_admin_")
                Toast.makeText(this@PeopleArchiveActivity, result.message, Toast.LENGTH_LONG).show()
                true
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                status.text = errorText(error)
                false
            } finally {
                changing = false
                inputs.forEach { it.isEnabled = true }
            }
            if (success) load()
        }
    }

    private fun errorText(error: Exception): String {
        if (error is HttpException && error.code() in 400..499) {
            val detail = runCatching { JSONObject(error.response()?.errorBody()?.string().orEmpty()).optString("detail") }.getOrNull()
            if (!detail.isNullOrBlank() && !detail.startsWith("[")) return detail
        }
        return getString(R.string.people_archive_error)
    }

    private fun personLabel(person: ArchivedPerson): String = getString(R.string.people_archive_person_label,
        person.name, person.code?.toString() ?: getString(R.string.people_archive_unknown),
        person.branch_name ?: getString(R.string.people_archive_unknown))

    private inner class PeopleAdapter(private val onSelected: (ArchivedPerson) -> Unit) :
        ListAdapter<ArchivedPerson, PersonHolder>(object : DiffUtil.ItemCallback<ArchivedPerson>() {
            override fun areItemsTheSame(old: ArchivedPerson, new: ArchivedPerson) = old.id == new.id
            override fun areContentsTheSame(old: ArchivedPerson, new: ArchivedPerson) = old == new
        }) {
        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): PersonHolder = PersonHolder(
            LayoutInflater.from(parent.context).inflate(R.layout.row_people_archive, parent, false))

        override fun onBindViewHolder(holder: PersonHolder, position: Int) {
            val person = getItem(position)
            holder.name.text = person.name
            holder.identity.text = getString(R.string.redesign_people_archive_identity,
                person.code?.toString() ?: getString(R.string.people_archive_unknown),
                person.branch_name ?: getString(R.string.people_archive_unknown))
            holder.state.setText(if (person.can_purge || kind == "students") R.string.redesign_people_archive_archived else R.string.redesign_people_archive_protected)
            holder.actions.contentDescription = getString(R.string.redesign_people_archive_actions_named, person.name)
            holder.actions.setOnClickListener { onSelected(person) }
        }
    }

    private class PersonHolder(view: View) : RecyclerView.ViewHolder(view) {
        val name: TextView = view.findViewById(R.id.tvArchivedPersonName)
        val identity: TextView = view.findViewById(R.id.tvArchivedPersonIdentity)
        val state: TextView = view.findViewById(R.id.tvArchivedPersonState)
        val actions: MaterialButton = view.findViewById(R.id.btnArchivedPersonActions)
    }
}
