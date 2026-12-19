package com.example.kharazmiadmin

import android.content.Context
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import android.widget.Toast
import androidx.core.widget.doAfterTextChanged
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import com.google.android.material.textfield.TextInputEditText
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path
import retrofit2.http.Query

// models
data class TeacherCredentialsResponse(
    val id: Int,
    // FIX(null-data): سرور برای رکورد legacy بدون موبایل/کد ملی/نام (قبل از فیکس) null می‌داد —
    // null‌پذیر تا صفحه‌ی پروفایل/مشخصات مربی با یک رکورد ناقص نشکند (fallback در نمایش).
    val name: String? = null,
    val national_code: String? = null,
    val mobile: String? = null,
    val teacher_code: Int?,
    val password: String,
    val card_number: String?
)

data class TeacherCredentialsUpdateRequest(
    val mobile: String,
    val card_number: String?
)

data class ResetPasswordResponse(
    val message: String,
    val new_password: String
)


class TeacherCredentialsActivity : BaseActivity() {

    private lateinit var etSearch: TextInputEditText
    private lateinit var rvResults: RecyclerView
    private lateinit var llContainer: View
    private lateinit var tvName: TextView
    private lateinit var tvCode: TextView
    private lateinit var etMobile: TextInputEditText
    private lateinit var etCardNumber: TextInputEditText
    private lateinit var tvCurrentPassword: TextView
    private lateinit var btnSave: MaterialButton
    private lateinit var btnReset: MaterialButton

    private lateinit var api: TeacherCredentialsApi
    private lateinit var state: PeopleLoadState
    private lateinit var btnReveal: MaterialButton
    private val searchRequests by lazy { DebouncedRequest(lifecycleScope) }
    private var credentialsJob: Job? = null
    private var selectedTeacherId: Int = -1
    private var renderedTeacherId: Int = -1
    private var working = false
    private var password: String? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_teacher_credentials)

        // Verify only admin can access this page
        val credsPrefs = getSharedPreferences("UserCreds", Context.MODE_PRIVATE)
        val subRole = credsPrefs.getString("USER_SUB_ROLE", "admin") ?: "admin"
        if (subRole != "admin") {
            Toast.makeText(this, getString(R.string.tcred_no_access), Toast.LENGTH_SHORT).show()
            finish()
            return
        }

        initViews()
        setupApi()
        state = PeopleLoadState(this) {
            val query = etSearch.text?.toString().orEmpty().trim()
            if (query.isNotEmpty()) searchTeachers(query, debounce = false)
            else if (selectedTeacherId > 0) loadTeacherCredentials(selectedTeacherId)
        }
        setupSearch()
        setupButtons()
    }

    private fun initViews() {
        etSearch = findViewById(R.id.etSearchTeacher)
        rvResults = findViewById(R.id.rvTeacherResults)
        llContainer = findViewById(R.id.llCredentialsContainer)
        tvName = findViewById(R.id.tvTeacherName)
        tvCode = findViewById(R.id.tvTeacherCode)
        etMobile = findViewById(R.id.etTeacherMobile)
        etCardNumber = findViewById(R.id.etTeacherCardNumber)
        tvCurrentPassword = findViewById(R.id.tvCurrentPassword)
        btnSave = findViewById(R.id.btnSaveCredentials)
        btnReset = findViewById(R.id.btnResetPassword)
        btnReveal = findViewById(R.id.btnRevealTeacherPassword)

        rvResults.layoutManager = LinearLayoutManager(this)
    }

    private fun setupApi() {
        val retrofit = RetrofitClient.getInstance(this)
        api = retrofit.create(TeacherCredentialsApi::class.java)
    }

    private fun setupSearch() {
        etSearch.doAfterTextChanged { text ->
            val query = text?.toString().orEmpty().trim()
            if (query.isNotEmpty()) {
                selectedTeacherId = -1
                credentialsJob?.cancel()
                hideCredentials()
            }
            searchTeachers(query, debounce = true)
        }
    }

    private fun searchTeachers(query: String, debounce: Boolean) {
        rvResults.visibility = View.GONE
        rvResults.adapter = null
        if (query.isEmpty()) state.ready() else state.loading()
        searchRequests.submit(debounce && query.isNotEmpty()) {
            if (query.isEmpty()) return@submit
            try {
                val results = api.searchTeachers(query)
                if (results.isEmpty()) {
                    state.show(R.string.redesign_credentials_no_results, canRetry = false)
                } else {
                    state.ready()
                    rvResults.adapter = CredentialsSearchAdapter(results) { item -> onTeacherSelected(item.id) }
                    rvResults.visibility = View.VISIBLE
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                state.failed(R.string.redesign_credentials_search_error)
            }
        }
    }

    private fun onTeacherSelected(teacherId: Int) {
        if (working) return
        selectedTeacherId = teacherId
        etSearch.setText("")
        etSearch.clearFocus()
        loadTeacherCredentials(teacherId)
    }

    private fun hideCredentials() {
        renderedTeacherId = -1
        password = null
        setPasswordVisible(false)
        llContainer.visibility = View.GONE
    }

    private fun setPasswordVisible(visible: Boolean) {
        tvCurrentPassword.visibility = if (visible) View.VISIBLE else View.GONE
        tvCurrentPassword.text = if (visible) password else null
        btnReveal.setText(if (visible) R.string.redesign_credentials_hide_password else R.string.redesign_credentials_show_password)
    }

    private fun loadTeacherCredentials(teacherId: Int) {
        credentialsJob?.cancel()
        hideCredentials()
        state.loading()
        credentialsJob = lifecycleScope.launch {
            try {
                val creds = api.getCredentials(teacherId)
                if (selectedTeacherId != teacherId) return@launch
                tvName.text = creds.name ?: getString(R.string.common_person_unknown)
                tvCode.text = getString(R.string.tcred_code_row, creds.teacher_code ?: getString(R.string.tcred_unset))
                etMobile.setText(creds.mobile.orEmpty())
                etCardNumber.setText(creds.card_number.orEmpty())
                password = creds.password
                btnReveal.isEnabled = !password.isNullOrBlank()
                renderedTeacherId = teacherId
                llContainer.visibility = View.VISIBLE
                state.ready()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                state.failed(R.string.tcred_load_error)
            }
        }
    }

    private fun setupButtons() {
        btnReveal.setOnClickListener { setPasswordVisible(tvCurrentPassword.visibility != View.VISIBLE) }
        btnSave.setOnClickListener {
            val teacherId = renderedTeacherId
            if (teacherId <= 0 || working) return@setOnClickListener
            val mobile = etMobile.text?.toString().orEmpty().trim()
            val card = etCardNumber.text?.toString().orEmpty().trim()
            if (mobile.isEmpty()) {
                etMobile.error = getString(R.string.tcred_mobile_empty)
                etMobile.requestFocus()
                return@setOnClickListener
            }
            etMobile.error = null
            redesignAlertDialog(this)
                .setTitle(R.string.tcred_confirm_title)
                .setMessage(getString(R.string.redesign_credentials_save_named, tvName.text, tvCode.text, mobile))
                .setPositiveButton(R.string.action_save) { _, _ ->
                    saveCredentials(teacherId, mobile, card)
                }
                .setNegativeButton(R.string.common_cancel, null)
                .show()
        }

        btnReset.setOnClickListener {
            val teacherId = renderedTeacherId
            if (teacherId <= 0 || working) return@setOnClickListener
            redesignAlertDialog(this)
                .setTitle(R.string.redesign_credentials_reset_title)
                .setMessage(getString(R.string.redesign_credentials_reset_named, tvName.text, tvCode.text))
                .setPositiveButton(R.string.tcred_pwd_yes) { _, _ -> resetPassword(teacherId) }
                .setNegativeButton(R.string.common_cancel, null)
                .show()
        }
    }

    private fun changeCredentials(teacherId: Int, errorMessage: Int, change: suspend () -> Unit) {
        if (working || teacherId != selectedTeacherId || teacherId != renderedTeacherId) return
        working = true
        val inputs = listOf(etSearch, etMobile, etCardNumber, btnSave, btnReset, btnReveal)
        inputs.forEach { it.isEnabled = false }
        setPasswordVisible(false)
        state.show(R.string.redesign_credentials_saving, canRetry = false)
        lifecycleScope.launch {
            val changed = try {
                change()
                true
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                state.show(errorMessage, canRetry = false)
                false
            } finally {
                working = false
                inputs.forEach { it.isEnabled = true }
                btnReveal.isEnabled = !password.isNullOrBlank()
            }
            if (changed) loadTeacherCredentials(teacherId)
        }
    }

    private fun saveCredentials(teacherId: Int, mobile: String, card: String) =
        changeCredentials(teacherId, R.string.tcred_save_error) {
            val result = api.updateCredentials(teacherId, TeacherCredentialsUpdateRequest(mobile, card.ifEmpty { null }))
            Toast.makeText(this, getString(R.string.common_ok_msg, result.message), Toast.LENGTH_LONG).show()
        }

    private fun resetPassword(teacherId: Int) = changeCredentials(teacherId, R.string.tcred_pwd_error) {
        val result = api.resetPassword(teacherId)
        redesignAlertDialog(this)
            .setTitle(R.string.tcred_pwd_ok_title)
            .setMessage(getString(R.string.redesign_credentials_reset_done, tvName.text, result.new_password))
            .setPositiveButton(R.string.common_understood, null)
            .setCancelable(false)
            .show()
    }

}

class CredentialsSearchAdapter(
    private val list: List<PersonListItem>,
    private val onClick: (PersonListItem) -> Unit
) : RecyclerView.Adapter<CredentialsSearchAdapter.VH>() {

    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val title: TextView = v.findViewById(android.R.id.text1)
        val subtitle: TextView = v.findViewById(android.R.id.text2)
        init {
            subtitle.textSize = 12f
            subtitle.setTextColor(UiColors.resolve(v.context, R.color.text_secondary))
        }
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
        val v = LayoutInflater.from(parent.context).inflate(android.R.layout.simple_list_item_2, parent, false)
        return VH(v)
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = list[position]
        // FIX(null-data): رکورد ناقص (نام/کد ملی/موبایل null) نباید «null» در ردیف جستجو نشان دهد.
        val ctx = holder.itemView.context
        holder.title.text = ctx.getString(
            R.string.common_person_row,
            item.name ?: ctx.getString(R.string.common_person_unknown)
        )
        holder.subtitle.text = ctx.getString(R.string.tcred_sub_row, item.national_code ?: "", item.mobile ?: "")
        holder.itemView.setOnClickListener { onClick(item) }
    }

    override fun getItemCount() = list.size
}
