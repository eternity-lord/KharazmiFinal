package com.example.kharazmiadmin

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.View
import android.widget.Button
import android.widget.TextView
import androidx.lifecycle.lifecycleScope
import com.google.android.material.textfield.TextInputEditText
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import retrofit2.HttpException

data class ChangeMobileRequest(val current_mobile: String, val password: String, val new_mobile: String)

class SettingsActivity : BaseActivity() {
    private lateinit var state: PeopleLoadState
    private var busy = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_settings)
        findViewById<View>(R.id.btnOpenAppearance).setOnClickListener {
            startActivity(Intent(this, AppearanceSettingsActivity::class.java))
        }
        state = PeopleLoadState(this) {}
        val prefs = getSharedPreferences("UserCreds", Context.MODE_PRIVATE)
        val admin = prefs.getString("USER_SUB_ROLE", null) == "admin"
        findViewById<View>(R.id.btnTeacherCredentials).apply {
            visibility = if (admin) View.VISIBLE else View.GONE
            setOnClickListener { if (!busy && admin) startActivity(Intent(this@SettingsActivity, TeacherCredentialsActivity::class.java)) }
        }
        findViewById<View>(R.id.btnSettingsInstitute).apply {
            visibility = if (admin) View.VISIBLE else View.GONE
            setOnClickListener { if (!busy && admin) startActivity(Intent(this@SettingsActivity, InstituteSettingsActivity::class.java)) }
        }
        findViewById<View>(R.id.btnChangePass).setOnClickListener { showAccountForm(changeNumber = false) }
        findViewById<View>(R.id.btnChangeMobile).setOnClickListener { showAccountForm(changeNumber = true) }
        findViewById<View>(R.id.btnAbout).setOnClickListener {
            redesignAlertDialog(this).setTitle(R.string.set_about_title).setMessage(R.string.set_about_msg)
                .setPositiveButton(R.string.btn_dismiss, null).show()
        }
        findViewById<View>(R.id.btnSettingsCatalog).setOnClickListener {
            if (!busy) startActivity(Intent(this, DesignSystemActivity::class.java))
        }
        val version = packageManager.getPackageInfo(packageName, 0).versionName.orEmpty()
        findViewById<TextView>(R.id.tvAppVersion).text = getString(R.string.redesign_settings_version, version)
        findViewById<View>(R.id.btnLogout).setOnClickListener { confirmLogout() }
    }

    private fun confirmLogout() {
        if (busy) return
        redesignAlertDialog(this).setTitle(R.string.set_logout_title)
            .setMessage(R.string.redesign_settings_logout_scope)
            .setPositiveButton(R.string.redesign_settings_logout) { _, _ -> logout() }
            .setNegativeButton(R.string.common_cancel, null).show()
    }

    private fun logout() {
        if (busy) return
        busy = true
        state.show(R.string.redesign_settings_leaving, canRetry = false)
        lifecycleScope.launch {
            try {
                withTimeoutOrNull(3000) {
                    RetrofitClient.getInstance(this@SettingsActivity).create(AuthApi::class.java)
                        .logout(PushTokenRegistration.currentToken(this@SettingsActivity))
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                // The local session must end even if the server is unreachable.
            } finally {
                SecureLoginStore.clearToken(this@SettingsActivity)
                if (!isDestroyed) finishAffinity()
            }
        }
    }

    private fun showAccountForm(changeNumber: Boolean) {
        if (busy) return
        val view = layoutInflater.inflate(if (changeNumber) R.layout.dialog_change_mobile else R.layout.dialog_change_password, null)
        val mobile = view.findViewById<TextInputEditText>(R.id.etMobile)
        mobile.setText(getSharedPreferences("UserCreds", Context.MODE_PRIVATE).getString("SAVED_MOBILE", ""))
        val old = view.findViewById<TextInputEditText>(R.id.etOldPass)
        val next = view.findViewById<TextInputEditText>(if (changeNumber) R.id.etNewMobile else R.id.etNewPass)
        val dialog = redesignAlertDialog(this)
            .setTitle(if (changeNumber) R.string.set_mobile_title else R.string.set_pwd_title)
            .setView(view).setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(if (changeNumber) R.string.set_mobile_btn else R.string.set_pwd_btn, null).create()
        dialog.setOnShowListener {
            val submit = dialog.getButton(android.content.DialogInterface.BUTTON_POSITIVE)
            val cancel = dialog.getButton(android.content.DialogInterface.BUTTON_NEGATIVE)
            submit.setOnClickListener {
                if (busy) return@setOnClickListener
                val phone = InputValidation.normalizeDigits(mobile.text.toString())
                val current = old.text.toString()
                val replacement = if (changeNumber) InputValidation.normalizeDigits(next.text.toString()) else next.text.toString()
                when {
                    !validMobile(phone) -> { mobile.error = getString(R.string.portal_mobile_invalid); return@setOnClickListener }
                    current.isBlank() -> { old.error = getString(R.string.set_fill_all); return@setOnClickListener }
                    changeNumber && (!validMobile(replacement) || replacement.removePrefix("0") == phone.removePrefix("0")) -> {
                        next.error = getString(R.string.redesign_settings_new_number_error); return@setOnClickListener
                    }
                    replacement.isBlank() -> { next.error = getString(R.string.set_fill_all); return@setOnClickListener }
                }
                busy = true
                val controls = listOf(mobile, old, next, submit, cancel)
                controls.forEach { it.isEnabled = false }
                dialog.setCancelable(false)
                val originalLabel = submit.text
                submit.setText(R.string.redesign_settings_saving)
                lifecycleScope.launch {
                    try {
                        val api = RetrofitClient.getInstance(this@SettingsActivity).create(SettingsApi::class.java)
                        if (changeNumber) api.changeMobile(ChangeMobileRequest(phone, current, replacement))
                            else api.changePassword(ChangePasswordRequest(phone, current, replacement))
                        old.text?.clear()
                        next.text?.clear()
                        dialog.dismiss()
                        if (changeNumber) {
                            getSharedPreferences("UserCreds", Context.MODE_PRIVATE).edit().clear().apply()
                            SecureLoginStore.clear(this@SettingsActivity)
                            startActivity(Intent(this@SettingsActivity, LoginActivity::class.java)
                                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK))
                            finish()
                        } else {
                            state.show(R.string.redesign_settings_password_saved, canRetry = false)
                        }
                    } catch (cancelled: CancellationException) {
                        throw cancelled
                    } catch (error: Exception) {
                        val code = (error as? HttpException)?.code()
                        old.error = getString(when (code) {
                            400, 422 -> if (changeNumber) R.string.set_mobile_dup else R.string.set_pwd_wrong
                            401, 403 -> R.string.redesign_settings_access_error
                            else -> R.string.redesign_settings_unknown
                        })
                    } finally {
                        busy = false
                        controls.forEach { it.isEnabled = true }
                        submit.text = originalLabel
                        dialog.setCancelable(true)
                    }
                }
            }
        }
        dialog.show()
    }

    private fun validMobile(value: String): Boolean = value.matches(Regex("0?9[0-9]{9}"))
}
