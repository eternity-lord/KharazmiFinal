package com.example.kharazmiadmin

import android.content.Context
import java.util.UUID

internal data class GuideAccount(val id: Int, val role: String, private val token: String) {
    override fun toString() = "GuideAccount(role=$role)"

    companion object {
        fun current(context: Context): GuideAccount? {
            val prefs = context.getSharedPreferences("UserCreds", Context.MODE_PRIVATE)
            val id = prefs.getInt("USER_ID", 0)
            val role = prefs.getString("USER_SUB_ROLE", null) ?: prefs.getString("USER_ROLE", null)
            val token = SecureLoginStore.getToken(context)
            return if (id > 0 && (role == "admin" || role == "teacher") && token.isNotBlank())
                GuideAccount(id, role, token) else null
        }
    }
}

internal object GuideSupport {
    const val MAX_DRAFT = 1000

    fun recipients(account: GuideAccount, contacts: List<GapContact>): List<GapContact> = contacts
        .filter { it.role == "admin" && it.id > 0 && (account.role != "admin" || it.id != account.id) }
        .distinctBy(GapContact::id)
        .sortedWith(compareBy(GapContact::name, GapContact::id))

    fun draft(transfer: Boolean, text: String): String? =
        text.takeIf { transfer }?.trim()?.take(MAX_DRAFT)?.takeIf(String::isNotEmpty)

    fun privateConversation(contact: GapContact) = ConversationCreateRequest(
        null, "private", listOf(contact.id), listOf("admin")
    )
}

/** One-shot, process-local transfer. Intent/instance-state never carry free text. */
internal class GuideDraftTransfer {
    private data class Draft(val key: String, val account: GuideAccount, val chat: Int, val text: String)
    private var pending: Draft? = null

    fun prepare(account: GuideAccount, chat: Int, text: String): String = UUID.randomUUID().toString().also {
        pending = Draft(it, account, chat, text)
    }

    fun consume(key: String, account: GuideAccount, chat: Int): String? {
        val entry = pending?.takeIf { it.key == key } ?: return null
        pending = null
        return entry.text.takeIf { entry.account == account && entry.chat == chat }
    }

    fun discard(key: String) {
        if (pending?.key == key) pending = null
    }

    companion object {
        const val EXTRA_KEY = "guide_draft_key"
        val process = GuideDraftTransfer()
    }
}
