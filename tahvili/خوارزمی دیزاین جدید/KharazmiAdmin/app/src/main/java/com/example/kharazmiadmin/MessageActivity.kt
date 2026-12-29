package com.example.kharazmiadmin

import android.content.Context
import android.os.Bundle
import androidx.activity.OnBackPressedCallback
import androidx.core.widget.doAfterTextChanged
import java.util.UUID
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.FileProvider
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody
import android.view.Gravity
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.*
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.Lifecycle
import kotlinx.coroutines.delay
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.card.MaterialCardView
import com.google.android.material.textfield.TextInputEditText
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Job
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

// API Models for Messenger
data class ConversationItem(
    val id: Int,
    val title: String,
    val type: String,
    val last_message: String,
    val last_time: String,
    val is_pinned: Boolean,
    val is_muted: Boolean? = null,
    val unread_count: Int? = null
)

data class MessageHistoryItem(
    val id: Int,
    val sender_id: Int,
    val sender_role: String,
    val body: String,
    val attachment: String?,
    val created_at: String,
    val is_self: Boolean? = null,
    val sender_name: String? = null,
    val reply_preview: String? = null
)

data class ConversationCreateRequest(
    val title: String?,
    val type: String,
    val participant_ids: List<Int>,
    val participant_roles: List<String>
)

data class MessageSendRequest(val body: String, val client_id: String? = null, val reply_to_id: Int? = null)
data class GapContact(val id: Int, val role: String, val name: String)
data class GapCreateResult(val message: String, val conversation_id: Int)
data class GapStateRequest(val read_through: Int? = null, val muted: Boolean? = null)

data class BroadcastMessageRequest(
    val target_type: String,
    val target_id: Int?,
    val body: String
)

data class PinToggleRequest(
    val pinned: Boolean
)

data class PinToggleResponse(
    val is_pinned: Boolean
)


class MessageActivity : BaseActivity() {
    private lateinit var flipper: ViewFlipper
    private lateinit var inbox: RecyclerView
    private lateinit var history: RecyclerView
    private lateinit var compose: TextInputEditText
    private lateinit var announcement: TextInputEditText
    private lateinit var send: Button
    private lateinit var broadcast: Button
    private lateinit var broadcastToggle: Button
    private lateinit var create: Button
    private lateinit var state: PeopleLoadState
    private lateinit var api: MessageApi
    private var role = "student"
    private var currentUserId = -1
    private var active: ConversationItem? = null
    private var readJob: Job? = null
    private var readReceipt: Job? = null
    private var writing = false
    private var broadcastEditorOpen = false
    private var syncEpoch = 0
    private var displayedMessages = emptyList<MessageHistoryItem>()
    private var loadedChat: Int? = null
    private val drafts = mutableMapOf<Int, String>()
    private val replyDrafts = mutableMapOf<Int, MessageHistoryItem>()
    private val attempted = mutableMapOf<Int, MessageSendRequest>()
    private var conversations = emptyList<ConversationItem>()
    private var requestedChat: Int? = null
    // It survives a configuration change but is never written to instance state or storage.
    class GuideComposerState : ViewModel() {
        internal var draft: GuideComposerDraft? = null
    }
    internal data class GuideComposerDraft(val account: GuideAccount, val chat: Int, var text: String)
    private var guideComposer: GuideComposerState? = null
    private var guideDraftAdded = false
    private lateinit var query: TextInputEditText
    private var selectingFileFor: Int? = null
    private val filePicker = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        val id = selectingFileFor
        selectingFileFor = null
        if (uri != null && id != null && active?.id == id && loadedChat == id) reviewFile(id, uri)
    }

    companion object { const val EXTRA_CHAT_ID = "gap_conversation_id" }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_message_list)
        val prefs = getSharedPreferences("UserCreds", Context.MODE_PRIVATE)
        role = prefs.getString("USER_SUB_ROLE", null) ?: prefs.getString("USER_ROLE", null) ?: "student"
        currentUserId = prefs.getInt("USER_ID", -1)
        if (role !in listOf("admin", "teacher") || SecureLoginStore.getToken(this).isBlank()) { finish(); return }
        if (intent.hasExtra(GapPhoneNotifications.EXTRA_OWNER_ID) && !GapPhoneNotifications.ownerMatches(this,
                intent.getIntExtra(GapPhoneNotifications.EXTRA_OWNER_ID, 0), intent.getStringExtra(GapPhoneNotifications.EXTRA_OWNER_ROLE))) {
            finish(); return
        }
        requestedChat = intent.getIntExtra(EXTRA_CHAT_ID, 0).takeIf { it > 0 }
        query = findViewById(R.id.etGapSearch)
        query.doAfterTextChanged { if (active == null) renderInbox() }
        findViewById<View>(R.id.btnGapRefresh).setOnClickListener { reload() }
        findViewById<View>(R.id.btnGapClearReply).setOnClickListener {
            active?.let { replyDrafts.remove(it.id); renderReply() }
        }
        val notifications = findViewById<View>(R.id.btnGapNotifications)
        val noticeBadge = findViewById<TextView>(R.id.unreadEntryBadge)
        observeUnreadCount(load = ::loadNotificationUnread) { noticeBadge.showUnreadBadge(it, notifications) }
        notifications.setOnClickListener {
            startActivity(android.content.Intent(this, NotificationCenterActivity::class.java))
        }
        flipper = findViewById(R.id.messageFlipper)
        inbox = findViewById(R.id.rvConversations)
        history = findViewById(R.id.rvChatHistory)
        inbox.layoutManager = LinearLayoutManager(this)
        history.layoutManager = LinearLayoutManager(this).apply { stackFromEnd = true }
        compose = findViewById(R.id.etComposeMessage)
        intent.getStringExtra(GuideDraftTransfer.EXTRA_KEY)?.let { key ->
            // Do not let view-state restoration replay a transferred draft in another chat.
            compose.isSaveEnabled = false
            val account = GuideAccount.current(this)
            val chat = requestedChat
            if (account != null && chat != null) {
                val state = ViewModelProvider(this)[GuideComposerState::class.java]
                guideComposer = state
                GuideDraftTransfer.process.consume(key, account, chat)?.let { text ->
                    state.draft = GuideComposerDraft(account, chat, text)
                    guideDraftAdded = true
                }
                compose.doAfterTextChanged { value ->
                    state.draft?.takeIf { it.chat == active?.id }?.text = value?.toString().orEmpty()
                }
            } else {
                GuideDraftTransfer.process.discard(key)
            }
        }
        announcement = findViewById(R.id.etBroadcastBody)
        send = findViewById(R.id.btnSendMessage)
        broadcast = findViewById(R.id.btnSubmitBroadcast)
        create = findViewById(R.id.btnConversationCreate)
        create.visibility = View.VISIBLE
        create.setText(if (role == "teacher") R.string.gap_contact_admin else R.string.redesign_msg_new)
        broadcastToggle = findViewById(R.id.btnBroadcastToggle)
        broadcastTarget()?.let { (_, scope) ->
            broadcastToggle.visibility = View.VISIBLE
            findViewById<TextView>(R.id.tvBroadcastAudience).text = getString(R.string.rebuild_msg_audience, getString(scope))
            broadcastToggle.setOnClickListener {
                if (!writing) setBroadcastEditorOpen(!broadcastEditorOpen)
            }
            if (savedInstanceState?.getBoolean("gapBroadcastEditor") == true) setBroadcastEditorOpen(true)
        }
        api = RetrofitClient.getInstance(this).create(MessageApi::class.java)
        state = PeopleLoadState(this) { reload() }
        findViewById<View>(R.id.btnBackToInbox).setOnClickListener { closeChat() }
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (writing) return
                if (broadcastEditorOpen) setBroadcastEditorOpen(false)
                else if (active == null) finish() else closeChat()
            }
        })
        findViewById<View>(R.id.btnGapAttach).setOnClickListener {
            val chat = active ?: return@setOnClickListener
            if (!writing && loadedChat == chat.id && chat.type != "broadcast") {
                selectingFileFor = chat.id
                filePicker.launch(arrayOf("application/pdf", "image/jpeg", "image/png"))
            }
        }
        send.setOnClickListener { submitChat() }
        broadcast.setOnClickListener { reviewBroadcast() }
        create.setOnClickListener { chooseChatType() }
        reload()
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.RESUMED) {
                while (isActive) {
                    delay(12_000L)
                    syncVisibleChat()
                }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        guideComposer?.draft?.let { draft ->
            if (draft.account != GuideAccount.current(this)) {
                guideComposer?.draft = null
                finish()
            }
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putBoolean("gapBroadcastEditor", broadcastEditorOpen)
    }

    private fun setBroadcastEditorOpen(open: Boolean) {
        broadcastEditorOpen = open
        val previous = if (open) query else announcement
        if (previous.hasFocus()) {
            getSystemService(android.view.inputmethod.InputMethodManager::class.java)
                ?.hideSoftInputFromWindow(previous.windowToken, 0)
            previous.clearFocus()
        }
        val inboxVisibility = if (open) View.GONE else View.VISIBLE
        listOf(R.id.gapInboxSearchBox, R.id.btnGapNotifications, R.id.btnConversationCreate,
            R.id.gapInboxHeading, R.id.gapInboxCard).forEach { findViewById<View>(it).visibility = inboxVisibility }
        findViewById<View>(R.id.broadcastScroll).visibility = if (open) View.VISIBLE else View.GONE
        broadcastToggle.setText(if (open) R.string.rebuild_msg_broadcast_close else R.string.rebuild_msg_broadcast_open)
    }

    private fun closeChat() {
        if (writing) return
        active?.let { drafts[it.id] = compose.text.toString() }
        active = null
        loadedChat = null
        history.adapter = null
        displayedMessages = emptyList()
        compose.text?.clear()
        flipper.displayedChild = 0
        findViewById<TextView>(R.id.tvMessageTitle).setText(R.string.gap_title)
        reload()
    }

    private fun openChat(item: ConversationItem) {
        if (writing) return
        active = item
        loadedChat = null
        history.adapter = null
        displayedMessages = emptyList()
        compose.setText(drafts[item.id].orEmpty())
        renderReply()
        findViewById<TextView>(R.id.tvMessageTitle).text = item.title.ifBlank { getString(R.string.redesign_msg_untitled) }
        flipper.displayedChild = 1
        reload()
    }

    private fun reload() {
        if (writing) return
        syncEpoch++
        readJob?.cancel()
        val id = active?.id
        state.loading()
        readJob = lifecycleScope.launch(start = CoroutineStart.LAZY) {
            try {
                if (id == null) {
                    // Returning from a chat must fetch counts after its last read receipt lands.
                    readReceipt?.join()
                    val rows = api.getConversations()
                    ensureActive()
                    conversations = rows
                    val target = requestedChat
                    requestedChat = null
                    val chosen = rows.firstOrNull { it.id == target }
                    val transfer = guideComposer?.draft
                    if (chosen != null) {
                        val useTransfer = transfer != null && chosen.type == "private" && transfer.chat == chosen.id &&
                            transfer.account == GuideAccount.current(this@MessageActivity) && drafts.putIfAbsent(chosen.id, transfer.text) == null
                        openChat(chosen)
                        if (useTransfer && guideDraftAdded) {
                            Toast.makeText(this@MessageActivity, R.string.guide_support_draft_ready, Toast.LENGTH_SHORT).show()
                        }
                        guideDraftAdded = false
                        return@launch
                    }
                    if (target != null) guideComposer?.draft = null
                    renderInbox()
                    if (target != null) state.show(R.string.gap_chat_unavailable, canRetry = false)
                } else {
                    val rows = api.getHistory(id)
                    ensureActive()
                    if (active?.id != id) return@launch
                    bindHistory(id, rows, true)
                    loadedChat = id
                    if (rows.isEmpty()) state.show(R.string.redesign_msg_empty_chat, canRetry = false) else state.ready()
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                ensureActive()
                state.failed(if (id == null) R.string.msg_inbox_error else R.string.msg_list_error)
            } finally {
                if (isActive) {
                    readJob = null
                    updateControls()
                }
            }
        }
        readJob?.start()
        updateControls()
    }

    private fun bindHistory(id: Int, rows: List<MessageHistoryItem>, followEnd: Boolean) {
        val manager = history.layoutManager as LinearLayoutManager
        val position = manager.findFirstVisibleItemPosition().coerceAtLeast(0)
        displayedMessages = rows
        history.adapter = ChatAdapter(rows, currentUserId, role, ::selectReply, ::openAttachment, active?.type != "broadcast")
        if (rows.isNotEmpty()) history.scrollToPosition(if (followEnd) rows.lastIndex else position.coerceIn(rows.indices))
        if (!followEnd || !lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) return
        val latest = rows.lastOrNull()?.id ?: return
        val previousReceipt = readReceipt
        readReceipt = lifecycleScope.launch {
            previousReceipt?.join()
            try { api.updateState(id, GapStateRequest(read_through = latest)) }
            catch (cancelled: CancellationException) { throw cancelled }
            catch (_: Exception) { /* The next visible refresh can try again. */ }
        }
    }

    private suspend fun syncVisibleChat() {
        if (writing || readJob?.isActive == true || selectingFileFor != null) return
        val id = active?.id
        val epoch = syncEpoch
        try {
            if (id == null) {
                val rows = api.getConversations()
                if (epoch == syncEpoch && active == null && rows != conversations) {
                    conversations = rows
                    renderInbox()
                }
            } else if (id == loadedChat) {
                val rows = api.getHistory(id)
                if (epoch == syncEpoch && active?.id == id && rows != displayedMessages) {
                    val manager = history.layoutManager as LinearLayoutManager
                    val following = manager.findLastVisibleItemPosition() >= displayedMessages.lastIndex - 1
                    bindHistory(id, rows, following)
                    if (rows.isNotEmpty()) state.ready()
                }
            }
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (_: Exception) {
            // Keep the last visible data. Explicit refresh exposes retry and error controls.
        }
    }

    private fun togglePin(item: ConversationItem) = write(R.string.msg_pin_error) {
        api.setPin(item.id, PinToggleRequest(!item.is_pinned))
    }

    private fun submitChat() {
        val chat = active ?: return
        if (guideComposer?.draft?.let { it.account != GuideAccount.current(this) } == true) {
            guideComposer?.draft = null
            finish()
            return
        }
        val id = chat.id
        if (id != loadedChat || chat.type == "broadcast") return
        val body = compose.text.toString().trim()
        if (body.isBlank()) { compose.error = getString(R.string.msg_empty); return }
        write(R.string.redesign_msg_unknown) {
            val replyId = replyDrafts[id]?.id
            val request = attempted[id]?.takeIf { it.body == body && it.reply_to_id == replyId }
                ?: MessageSendRequest(body, UUID.randomUUID().toString(), replyId)
            attempted[id] = request
            api.sendMessage(id, request)
            attempted.remove(id)
            replyDrafts.remove(id)
            if (active?.id == id) { compose.text?.clear(); renderReply() }
        }
    }

    private fun broadcastTarget(): Pair<String, Int>? = when (role) {
        "admin" -> "everyone" to R.string.redesign_msg_everyone
        "teacher" -> "class" to R.string.redesign_msg_my_classes
        else -> null
    }

    private fun reviewBroadcast() {
        val target = broadcastTarget() ?: return
        val body = announcement.text.toString().trim()
        if (body.isBlank()) { announcement.error = getString(R.string.msg_empty); return }
        val request = BroadcastMessageRequest(target.first, null, body)
        redesignAlertDialog(this)
            .setTitle(R.string.redesign_msg_broadcast_review)
            .setMessage(getString(R.string.redesign_msg_broadcast_scope, getString(target.second), request.body))
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(R.string.redesign_msg_confirm_send) { _, _ ->
                write(R.string.redesign_msg_unknown) {
                    api.sendBroadcast(request)
                    announcement.text?.clear()
                }
            }.show()
    }

    private fun reviewFile(id: Int, uri: android.net.Uri) {
        val key = UUID.randomUUID().toString()
        val mime = contentResolver.getType(uri)?.takeIf { it in listOf("application/pdf", "image/jpeg", "image/png") }
            ?: run { Toast.makeText(this, R.string.gap_file_error, Toast.LENGTH_SHORT).show(); return }
        val name = contentResolver.query(uri, arrayOf(android.provider.OpenableColumns.DISPLAY_NAME), null, null, null)
            ?.use { if (it.moveToFirst()) it.getString(0)?.take(120) else null } ?: getString(R.string.gap_attach)
        redesignAlertDialog(this).setTitle(R.string.gap_attach)
            .setMessage(getString(R.string.gap_file_review, name))
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(R.string.rebuild_msg_send) { _, _ ->
                if (active?.id != id || loadedChat != id) return@setPositiveButton
                write(R.string.gap_file_error) {
                    val bytes = withContext(Dispatchers.IO) {
                        contentResolver.openInputStream(uri)?.use { stream ->
                            val out = java.io.ByteArrayOutputStream()
                            val buffer = ByteArray(16 * 1024)
                            var size = 0
                            while (true) {
                                val read = stream.read(buffer)
                                if (read < 0) break
                                size += read
                                if (size > 5 * 1024 * 1024) throw java.io.IOException()
                                out.write(buffer, 0, read)
                            }
                            out.toByteArray()
                        } ?: throw java.io.IOException()
                    }
                    api.sendAttachment(id, MultipartBody.Part.createFormData("file", name, RequestBody.create(MediaType.parse(mime), bytes)),
                        RequestBody.create(MediaType.parse("text/plain"), key))
                }
            }.show()
    }

    private fun openAttachment(item: MessageHistoryItem) = write(R.string.gap_file_error, reloadAfter = false) {
        val response = api.getAttachment(item.id)
        val (file, mime) = withContext(Dispatchers.IO) {
            response.use { body ->
                val type = body.contentType()?.let { "${it.type()}/${it.subtype()}" }
                val extension = when (type) { "application/pdf" -> "pdf"; "image/jpeg" -> "jpg"; "image/png" -> "png"; else -> throw java.io.IOException() }
                val directory = java.io.File(cacheDir, "gap-files").apply { mkdirs() }
                directory.listFiles()?.filter { System.currentTimeMillis() - it.lastModified() > 86_400_000L }?.forEach { it.delete() }
                val target = java.io.File(directory, "${UUID.randomUUID()}.$extension")
                try {
                    body.byteStream().use { input ->
                        target.outputStream().use { out ->
                            val buffer = ByteArray(16 * 1024)
                            var bytes = 0
                            while (true) {
                                val n = input.read(buffer)
                                if (n < 0) break
                                bytes += n
                                if (bytes > 5 * 1024 * 1024) throw java.io.IOException()
                                out.write(buffer, 0, n)
                            }
                        }
                    }
                } catch (e: Exception) { target.delete(); throw e }
                target to type
            }
        }
        val uri = FileProvider.getUriForFile(this, "$packageName.provider", file)
        startActivity(android.content.Intent.createChooser(android.content.Intent(android.content.Intent.ACTION_VIEW)
            .setDataAndType(uri, mime).addFlags(android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION), getString(R.string.gap_open_file)))
        state.ready()
    }

    private fun renderInbox() {
        val term = query.text.toString().trim()
        val shown = conversations.filter { it.title.contains(term, ignoreCase = true) || it.last_message.contains(term, ignoreCase = true) }
        inbox.adapter = ConversationAdapter(shown, ::openChat, ::togglePin, ::toggleMute)
        if (shown.isEmpty()) state.show(if (term.isBlank()) R.string.msg_no_conv else R.string.gap_no_results, canRetry = false)
        else state.ready()
    }

    private fun toggleMute(item: ConversationItem) = write(R.string.redesign_msg_unknown) {
        api.updateState(item.id, GapStateRequest(muted = item.is_muted != true))
    }

    private fun renderReply() {
        val draft = active?.id?.let { replyDrafts[it] }
        findViewById<TextView>(R.id.tvGapReplying).apply {
            visibility = if (draft == null) View.GONE else View.VISIBLE
            text = draft?.let { getString(R.string.gap_reply_preview, it.body.take(120)) }.orEmpty()
        }
        findViewById<View>(R.id.btnGapClearReply).visibility = if (draft == null) View.GONE else View.VISIBLE
    }

    private fun selectReply(message: MessageHistoryItem) {
        val id = active?.id ?: return
        if (writing || loadedChat != id) return
        replyDrafts[id] = message
        renderReply()
        compose.requestFocus()
    }

    private fun chooseChatType() {
        if (writing || active != null) return
        if (role == "teacher") { loadRecipients(false); return }
        val modes = arrayOf(getString(R.string.gap_private), getString(R.string.gap_group))
        redesignAlertDialog(this).setTitle(R.string.redesign_msg_new)
            .setItems(modes) { _, index -> loadRecipients(index == 1) }
            .setNegativeButton(R.string.common_cancel, null).show()
    }

    private fun loadRecipients(group: Boolean) = write(R.string.redesign_msg_directory_error, reloadAfter = false) {
        val rows = api.getContacts()
        if (rows.isEmpty()) { state.show(R.string.redesign_msg_no_recipients, canRetry = false); return@write }
        state.ready()
        val names = rows.map(::contactLabel).toTypedArray()
        if (!group) {
            redesignAlertDialog(this).setTitle(R.string.gap_private).setItems(names) { _, index ->
                reviewConversation(null, listOf(rows[index]))
            }.setNegativeButton(R.string.common_cancel, null).show()
        } else {
            val checked = BooleanArray(rows.size)
            val dialog = redesignAlertDialog(this).setTitle(R.string.gap_choose_members)
                .setMultiChoiceItems(names, checked) { _, index, value -> checked[index] = value }
                .setNegativeButton(R.string.common_cancel, null).setPositiveButton(R.string.common_next, null).create()
            dialog.setOnShowListener {
                dialog.getButton(android.content.DialogInterface.BUTTON_POSITIVE).setOnClickListener {
                    val members = rows.filterIndexed { index, _ -> checked[index] }
                    if (members.size !in 2..30) Toast.makeText(this, R.string.gap_member_count, Toast.LENGTH_SHORT).show()
                    else { dialog.dismiss(); nameGroup(members) }
                }
            }
            dialog.show()
        }
    }

    private fun contactLabel(contact: GapContact): String = getString(R.string.gap_contact_label, contact.name,
        getString(if (contact.role == "admin") R.string.gap_role_admin else R.string.gap_role_teacher), contact.id)

    private fun nameGroup(members: List<GapContact>) {
        val input = EditText(this).apply { hint = getString(R.string.gap_group_title); isSingleLine = true; filters = arrayOf(android.text.InputFilter.LengthFilter(100)) }
        val dialog = redesignAlertDialog(this).setTitle(R.string.gap_group_title).setView(input)
            .setNegativeButton(R.string.common_cancel, null).setPositiveButton(R.string.common_next, null).create()
        dialog.setOnShowListener {
            dialog.getButton(android.content.DialogInterface.BUTTON_POSITIVE).setOnClickListener {
                val title = input.text.toString().trim()
                if (title.isBlank()) input.error = getString(R.string.gap_group_title)
                else { dialog.dismiss(); reviewConversation(title, members) }
            }
        }
        dialog.show()
    }

    private fun reviewConversation(title: String?, members: List<GapContact>) {
        val kind = if (title == null) "private" else "group"
        val request = ConversationCreateRequest(title, kind, members.map { it.id }, members.map { it.role })
        val label = title ?: getString(R.string.gap_private)
        redesignAlertDialog(this).setTitle(label)
            .setMessage(members.joinToString("\n", transform = ::contactLabel)).setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(R.string.redesign_msg_create) { _, _ ->
                write(R.string.redesign_msg_unknown) { requestedChat = api.createConversation(request).conversation_id }
            }.show()
    }

    private fun write(failure: Int, reloadAfter: Boolean = true, action: suspend () -> Unit) {
        if (writing) return
        syncEpoch++
        readJob?.cancel()
        writing = true
        updateControls()
        state.loading()
        lifecycleScope.launch {
            var written = false
            try {
                action()
                written = true
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                state.show(failure, canRetry = true)
            } finally {
                writing = false
                updateControls()
            }
            if (written && reloadAfter) reload()
        }
    }

    private fun updateControls() {
        val readOnly = active?.type == "broadcast"
        val writeControls = if (readOnly) View.GONE else View.VISIBLE
        findViewById<View>(R.id.tilGapCompose).visibility = writeControls
        findViewById<View>(R.id.tvGapReadOnly).visibility = if (readOnly) View.VISIBLE else View.GONE
        send.visibility = writeControls
        send.isEnabled = !writing && active?.id != null && active?.id == loadedChat && readJob?.isActive != true && !readOnly
        findViewById<View>(R.id.btnGapAttach).apply {
            visibility = writeControls
            isEnabled = send.isEnabled
        }
        broadcast.isEnabled = !writing
        broadcastToggle.isEnabled = !writing
        create.isEnabled = !writing
        compose.isEnabled = !writing && !readOnly
        announcement.isEnabled = !writing
    }
}

class ConversationAdapter(
    list: List<ConversationItem>,
    private val onClick: (ConversationItem) -> Unit,
    private val onLongClick: (ConversationItem) -> Unit,
    private val onMuteClick: (ConversationItem) -> Unit
) : RecyclerView.Adapter<ConversationAdapter.VH>() {

    private val items = list

    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val title: TextView = v.findViewById(R.id.tvConvTitle)
        val msg: TextView = v.findViewById(R.id.tvConvLastMessage)
        val time: TextView = v.findViewById(R.id.tvConvTime)
        val pin: ImageView = v.findViewById(R.id.imgPinned)
        val pinAction: Button = v.findViewById(R.id.btnConversationPin)
        val mute: Button = v.findViewById(R.id.btnGapMute)
        val status: TextView = v.findViewById(R.id.tvGapUnread)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
        val v = LayoutInflater.from(parent.context).inflate(R.layout.item_conversation, parent, false)
        return VH(v)
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = items[position]
        val ctx = holder.itemView.context
        holder.title.text = item.title.ifBlank { ctx.getString(R.string.redesign_msg_untitled) }
        holder.msg.text = item.last_message
        holder.msg.visibility = if (item.last_message.isBlank()) View.GONE else View.VISIBLE
        holder.time.text = item.last_time
        holder.time.visibility = if (item.last_time.isBlank()) View.GONE else View.VISIBLE

        if (item.is_pinned) {
            holder.pin.visibility = View.VISIBLE
        } else {
            holder.pin.visibility = View.GONE
        }

        holder.itemView.setOnClickListener { onClick(item) }
        holder.pinAction.setText(if (item.is_pinned) R.string.redesign_msg_unpin else R.string.redesign_msg_pin)
        holder.pinAction.setOnClickListener { onLongClick(item) }
        holder.mute.setText(if (item.is_muted == true) R.string.gap_unmute else R.string.gap_mute)
        holder.mute.setOnClickListener { onMuteClick(item) }
        holder.status.showUnreadBadge(item.unread_count?.toLong(), holder.title)
    }

    override fun getItemCount() = items.size
}

class ChatAdapter(
    private val list: List<MessageHistoryItem>,
    private val currentUserId: Int,
    private val currentRole: String,
    private val onReply: (MessageHistoryItem) -> Unit,
    private val onFile: (MessageHistoryItem) -> Unit,
    private val allowReply: Boolean
) : RecyclerView.Adapter<ChatAdapter.VH>() {

    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val bubble: MaterialCardView = v.findViewById(R.id.cardMessageBubble)
        val text: TextView = v.findViewById(R.id.tvMessageText)
        val time: TextView = v.findViewById(R.id.tvMessageTime)
        val sender: TextView = v.findViewById(R.id.tvSenderName)
        val reply: TextView = v.findViewById(R.id.tvGapOriginal)
        val action: Button = v.findViewById(R.id.btnGapReply)
        val attachment: Button = v.findViewById(R.id.btnGapOpenFile)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
        val v = LayoutInflater.from(parent.context).inflate(R.layout.item_chat_message, parent, false)
        return VH(v)
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = list[position]
        holder.text.text = item.body
        holder.time.text = item.created_at
        holder.time.visibility = if (item.created_at.isBlank()) View.GONE else View.VISIBLE

        // Align bubble layout based on sender identity
        val ctx = holder.itemView.context
        val isSelf = item.is_self ?: (currentUserId > 0 && item.sender_id == currentUserId && item.sender_role.equals(currentRole, ignoreCase = true))
        holder.sender.text = if (isSelf) ctx.getString(R.string.rebuild_msg_from_you)
            else item.sender_name ?: ctx.getString(R.string.rebuild_msg_received)
        holder.reply.visibility = if (item.reply_preview.isNullOrBlank()) View.GONE else View.VISIBLE
        holder.reply.text = item.reply_preview?.let { ctx.getString(R.string.gap_reply_preview, it) }.orEmpty()
        holder.action.contentDescription = ctx.getString(R.string.gap_reply_to, holder.sender.text)
        holder.action.visibility = if (allowReply) View.VISIBLE else View.GONE
        holder.action.setOnClickListener { onReply(item) }
        holder.attachment.visibility = if (item.attachment?.matches(Regex("[a-f0-9]{32}\\.(pdf|jpg|png)")) == true) View.VISIBLE else View.GONE
        holder.attachment.setOnClickListener { onFile(item) }
        val params = holder.bubble.layoutParams as LinearLayout.LayoutParams
        
        if (isSelf) {
            params.gravity = Gravity.END
            // FIX: Opaque muted gold with readable light text, matching bg_chat_sent.
            holder.bubble.setCardBackgroundColor(androidx.core.content.ContextCompat.getColor(holder.bubble.context, R.color.gold_chat_sent_bg))
        } else {
            params.gravity = Gravity.START
            // FIX: Keep incoming bubbles on a dark Gold surface too; the existing text is light.
            holder.bubble.setCardBackgroundColor(androidx.core.content.ContextCompat.getColor(holder.bubble.context, R.color.gold_bg_elevated))
        }
        // FIX: A subtle border distinguishes opaque sent bubbles without lowering text/view opacity.
        holder.bubble.strokeWidth = holder.bubble.resources.displayMetrics.density.toInt().coerceAtLeast(1)
        holder.bubble.strokeColor = androidx.core.content.ContextCompat.getColor(holder.bubble.context, if (isSelf) R.color.gold_primary_dark else R.color.gold_border_subtle)
        holder.bubble.layoutParams = params
    }

    override fun getItemCount() = list.size
}
