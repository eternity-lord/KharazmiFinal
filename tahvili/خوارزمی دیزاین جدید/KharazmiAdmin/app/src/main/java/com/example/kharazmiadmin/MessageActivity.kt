package com.example.kharazmiadmin

import android.content.Context
import android.os.Bundle
import androidx.activity.OnBackPressedCallback
import android.view.Gravity
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.*
import androidx.lifecycle.lifecycleScope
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
    val is_pinned: Boolean
)

data class MessageHistoryItem(
    val id: Int,
    val sender_id: Int,
    val sender_role: String,
    val body: String,
    val attachment: String?,
    val created_at: String
)

data class ConversationCreateRequest(
    val title: String?,
    val type: String,
    val participant_ids: List<Int>,
    val participant_roles: List<String>
)

data class MessageSendRequest(
    val body: String
)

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
    private var writing = false
    private var loadedChat: Int? = null
    private val drafts = mutableMapOf<Int, String>()
    private val staffDirectory get() = role in listOf("admin", "secretary")

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_message_list)
        val prefs = getSharedPreferences("UserCreds", Context.MODE_PRIVATE)
        role = prefs.getString("USER_SUB_ROLE", null) ?: prefs.getString("USER_ROLE", null) ?: "student"
        currentUserId = prefs.getInt("USER_ID", -1)
        flipper = findViewById(R.id.messageFlipper)
        inbox = findViewById(R.id.rvConversations)
        history = findViewById(R.id.rvChatHistory)
        inbox.layoutManager = LinearLayoutManager(this)
        history.layoutManager = LinearLayoutManager(this).apply { stackFromEnd = true }
        compose = findViewById(R.id.etComposeMessage)
        announcement = findViewById(R.id.etBroadcastBody)
        send = findViewById(R.id.btnSendMessage)
        broadcast = findViewById(R.id.btnSubmitBroadcast)
        create = findViewById(R.id.btnConversationCreate)
        create.visibility = if (staffDirectory) View.VISIBLE else View.GONE
        broadcastToggle = findViewById(R.id.btnBroadcastToggle)
        broadcastTarget()?.let { (_, scope) ->
            broadcastToggle.visibility = View.VISIBLE
            findViewById<TextView>(R.id.tvBroadcastAudience).text = getString(R.string.rebuild_msg_audience, getString(scope))
            val editor = findViewById<View>(R.id.broadcastScroll)
            broadcastToggle.setOnClickListener {
                if (!writing) {
                    val open = editor.visibility != View.VISIBLE
                    if (!open) announcement.clearFocus()
                    editor.visibility = if (open) View.VISIBLE else View.GONE
                    broadcastToggle.setText(if (open) R.string.rebuild_msg_broadcast_close else R.string.rebuild_msg_broadcast_open)
                }
            }
        }
        api = RetrofitClient.getInstance(this).create(MessageApi::class.java)
        state = PeopleLoadState(this) { reload() }
        findViewById<View>(R.id.btnBackToInbox).setOnClickListener { closeChat() }
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (writing) return
                if (active == null) finish() else closeChat()
            }
        })
        send.setOnClickListener { submitChat() }
        broadcast.setOnClickListener { reviewBroadcast() }
        create.setOnClickListener { chooseRecipientRole() }
        reload()
    }

    private fun closeChat() {
        if (writing) return
        active?.let { drafts[it.id] = compose.text.toString() }
        active = null
        loadedChat = null
        history.adapter = null
        compose.text?.clear()
        flipper.displayedChild = 0
        findViewById<TextView>(R.id.tvMessageTitle).setText(R.string.redesign_msg_inbox)
        reload()
    }

    private fun openChat(item: ConversationItem) {
        if (writing) return
        active = item
        loadedChat = null
        history.adapter = null
        compose.setText(drafts[item.id].orEmpty())
        findViewById<TextView>(R.id.tvMessageTitle).text = item.title.ifBlank { getString(R.string.redesign_msg_untitled) }
        flipper.displayedChild = 1
        reload()
    }

    private fun reload() {
        if (writing) return
        readJob?.cancel()
        val id = active?.id
        state.loading()
        readJob = lifecycleScope.launch(start = CoroutineStart.LAZY) {
            try {
                if (id == null) {
                    val rows = api.getConversations()
                    ensureActive()
                    inbox.adapter = ConversationAdapter(rows, ::openChat, ::togglePin)
                    if (rows.isEmpty()) state.show(R.string.msg_no_conv, canRetry = false) else state.ready()
                } else {
                    val rows = api.getHistory(id)
                    ensureActive()
                    if (active?.id != id) return@launch
                    history.adapter = ChatAdapter(rows, currentUserId, role)
                    if (rows.isNotEmpty()) history.scrollToPosition(rows.lastIndex)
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

    private fun togglePin(item: ConversationItem) = write(R.string.msg_pin_error) {
        api.setPin(item.id, PinToggleRequest(!item.is_pinned))
    }

    private fun submitChat() {
        val id = active?.id ?: return
        if (id != loadedChat) return
        val body = compose.text.toString().trim()
        if (body.isBlank()) { compose.error = getString(R.string.msg_empty); return }
        write(R.string.redesign_msg_unknown) {
            api.sendMessage(id, MessageSendRequest(body))
            if (active?.id == id) compose.text?.clear()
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

    private fun chooseRecipientRole() {
        if (writing || !staffDirectory || active != null) return
        val labels = listOf(R.string.redesign_msg_student, R.string.redesign_msg_teacher)
        redesignAlertDialog(this).setTitle(R.string.redesign_msg_recipient)
            .setItems(labels.map { getString(it) }.toTypedArray()) { _, index ->
                loadRecipients(if (index == 0) "student" else "teacher", labels[index])
            }.setNegativeButton(R.string.common_cancel, null).show()
    }

    private fun loadRecipients(recipientRole: String, roleLabel: Int) = write(R.string.redesign_msg_directory_error, reloadAfter = false) {
        val directory = RetrofitClient.getInstance(this).create(AdminListApi::class.java)
        val rows = (if (recipientRole == "student") directory.getStudents(null) else directory.getTeachers(null))
            .filter { it.id > 0 && !it.is_suspended }
        if (rows.isEmpty()) {
            state.show(R.string.redesign_msg_no_recipients, canRetry = false)
        } else {
            val labels = rows.map { getString(R.string.redesign_msg_person, it.name?.takeIf { it.isNotBlank() }
                ?: getString(R.string.redesign_msg_untitled), it.id) }
            state.ready()
            redesignAlertDialog(this)
                .setTitle(roleLabel)
                .setItems(labels.toTypedArray()) { _, index -> reviewConversation(rows[index], recipientRole, labels[index]) }
                .setNegativeButton(R.string.common_cancel, null).show()
        }
    }

    private fun reviewConversation(person: PersonListItem, recipientRole: String, label: String) {
        val plainName = person.name?.takeIf { it.isNotBlank() } ?: label
        val request = ConversationCreateRequest(plainName, "private", listOf(person.id), listOf(recipientRole))
        redesignAlertDialog(this).setTitle(R.string.redesign_msg_new)
            .setMessage(label).setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(R.string.redesign_msg_create) { _, _ ->
                if (staffDirectory) write(R.string.redesign_msg_unknown) { api.createConversation(request) }
            }.show()
    }

    private fun write(failure: Int, reloadAfter: Boolean = true, action: suspend () -> Unit) {
        if (writing) return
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
        send.isEnabled = !writing && active?.id != null && active?.id == loadedChat && readJob?.isActive != true
        broadcast.isEnabled = !writing
        broadcastToggle.isEnabled = !writing
        create.isEnabled = !writing
        compose.isEnabled = !writing
        announcement.isEnabled = !writing
    }
}

class ConversationAdapter(
    list: List<ConversationItem>,
    private val onClick: (ConversationItem) -> Unit,
    private val onLongClick: (ConversationItem) -> Unit
) : RecyclerView.Adapter<ConversationAdapter.VH>() {

    private val items = list

    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val title: TextView = v.findViewById(R.id.tvConvTitle)
        val msg: TextView = v.findViewById(R.id.tvConvLastMessage)
        val time: TextView = v.findViewById(R.id.tvConvTime)
        val pin: ImageView = v.findViewById(R.id.imgPinned)
        val pinAction: Button = v.findViewById(R.id.btnConversationPin)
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
    }

    override fun getItemCount() = items.size
}

class ChatAdapter(
    private val list: List<MessageHistoryItem>,
    private val currentUserId: Int,
    private val currentRole: String
) : RecyclerView.Adapter<ChatAdapter.VH>() {

    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val bubble: MaterialCardView = v.findViewById(R.id.cardMessageBubble)
        val text: TextView = v.findViewById(R.id.tvMessageText)
        val time: TextView = v.findViewById(R.id.tvMessageTime)
        val sender: TextView = v.findViewById(R.id.tvSenderName)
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
        val isSelf = currentUserId > 0 && item.sender_id == currentUserId && item.sender_role.equals(currentRole, ignoreCase = true)
        holder.sender.setText(if (isSelf) R.string.rebuild_msg_from_you else R.string.rebuild_msg_received)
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
