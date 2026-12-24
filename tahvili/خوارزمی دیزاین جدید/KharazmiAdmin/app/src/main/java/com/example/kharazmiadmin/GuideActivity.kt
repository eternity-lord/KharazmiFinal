package com.example.kharazmiadmin

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.text.InputFilter
import android.view.Gravity
import android.view.View
import android.view.inputmethod.InputMethodManager
import android.widget.CheckBox
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.core.view.isVisible
import androidx.core.widget.doAfterTextChanged
import androidx.lifecycle.lifecycleScope
import com.google.android.material.button.MaterialButton
import com.google.android.material.textfield.TextInputEditText
import com.google.android.material.textfield.TextInputLayout
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch

class GuideActivity : BaseActivity() {
    private lateinit var account: GuideAccount
    private lateinit var api: MessageApi
    private lateinit var feedback: PeopleLoadState
    private lateinit var scroll: ScrollView
    private lateinit var search: TextInputEditText
    private lateinit var categoryButton: MaterialButton
    private lateinit var questions: LinearLayout
    private lateinit var conversation: LinearLayout
    private val transcript = mutableListOf<GuideTopic>()
    private val supportButtons = mutableListOf<MaterialButton>()
    private var category: GuideCategory? = null
    private var busy = false
    private var retry: (() -> Unit)? = null

    private fun currentAccount(): GuideAccount? {
        val prefs = getSharedPreferences("UserCreds", Context.MODE_PRIVATE)
        val id = prefs.getInt("USER_ID", 0)
        val role = prefs.getString("USER_SUB_ROLE", null) ?: prefs.getString("USER_ROLE", null)
        val token = SecureLoginStore.getToken(this)
        return if (id > 0 && (role == "admin" || role == "teacher") && token.isNotBlank()) GuideAccount(id, role, token) else null
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        account = currentAccount() ?: run { finish(); return }
        setContentView(R.layout.activity_guide)
        api = RetrofitClient.getInstance(this).create(MessageApi::class.java)
        scroll = findViewById(R.id.guideScroll)
        search = findViewById(R.id.guideSearch)
        categoryButton = findViewById(R.id.guideCategory)
        questions = findViewById(R.id.guideQuestions)
        conversation = findViewById(R.id.guideConversation)
        feedback = PeopleLoadState(this) { retry?.invoke() }
        findViewById<View>(R.id.guideBack).setOnClickListener { finish() }
        findViewById<MaterialButton>(R.id.guideSupport).also {
            supportButtons.add(it)
            it.setOnClickListener { loadRecipients(null) }
        }
        val available = GuideCatalog.forRole(account.role)
        val categories = listOf(null) + available.map(GuideTopic::category).distinct()
        category = categories.firstOrNull { it?.name == savedInstanceState?.getString("category") }
        categoryButton.setOnClickListener {
            val labels = categories.map { getString(it?.label ?: R.string.guide_all_categories) }.toTypedArray()
            val dialog = redesignAlertDialog(this).setTitle(R.string.guide_questions)
                .setSingleChoiceItems(labels, categories.indexOf(category)) { dialog, index ->
                    category = categories[index]
                    renderQuestions()
                    dialog.dismiss()
                }.setNegativeButton(R.string.common_cancel, null).show()
            dialog.window?.decorView?.layoutDirection = View.LAYOUT_DIRECTION_RTL
        }
        search.doAfterTextChanged { renderQuestions() }
        savedInstanceState?.getStringArrayList("transcript").orEmpty().forEach { id ->
            available.firstOrNull { it.id == id }?.let(transcript::add)
        }
        renderQuestions()
        renderConversation()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putString("category", category?.name)
        outState.putStringArrayList("transcript", ArrayList(transcript.map(GuideTopic::id)))
        super.onSaveInstanceState(outState)
    }

    private fun renderQuestions() {
        categoryButton.text = getString(R.string.guide_category_label, getString(category?.label ?: R.string.guide_all_categories))
        questions.removeAllViews()
        val topics = GuideCatalog.filter(account.role, category, search.text.toString(), ::getString)
        findViewById<View>(R.id.guideNoResults).isVisible = topics.isEmpty()
        topics.forEach { topic ->
            questions.addView(layoutInflater.inflate(R.layout.item_guide_action, questions, false).apply {
                (this as MaterialButton).setText(topic.question)
                setOnClickListener {
                    getSystemService(InputMethodManager::class.java)?.hideSoftInputFromWindow(search.windowToken, 0)
                    search.clearFocus()
                    transcript.remove(topic)
                    transcript.add(topic)
                    renderConversation()?.let { answer ->
                        answer.post {
                            answer.requestFocus()
                            answer.sendAccessibilityEvent(android.view.accessibility.AccessibilityEvent.TYPE_VIEW_FOCUSED)
                        }
                    }
                }
            })
        }
    }

    private fun renderConversation(): View? {
        supportButtons.removeAll { it.id != R.id.guideSupport }
        conversation.removeAllViews()
        findViewById<View>(R.id.guideConversationHeading).isVisible = transcript.isNotEmpty()
        var newest: View? = null
        transcript.forEach { topic ->
            bubble(getString(R.string.guide_question_speaker), topic.question, true)
            newest = bubble(getString(R.string.guide_answer_speaker), topic.answer, false)
        }
        transcript.lastOrNull()?.let { topic ->
            val button = layoutInflater.inflate(R.layout.item_guide_action, conversation, false) as MaterialButton
            button.setText(R.string.guide_need_more)
            button.isEnabled = !busy
            button.setOnClickListener { loadRecipients(getString(topic.question)) }
            supportButtons.add(button)
            conversation.addView(button)
            val backToQuestions = layoutInflater.inflate(R.layout.item_guide_action, conversation, false) as MaterialButton
            backToQuestions.setText(R.string.guide_other_question)
            backToQuestions.setOnClickListener { categoryButton.requestFocus(); scroll.smoothScrollTo(0, 0) }
            conversation.addView(backToQuestions)
        }
        return newest
    }

    private fun bubble(author: String, body: Int, question: Boolean): View {
        val bubble = layoutInflater.inflate(R.layout.item_guide_bubble, conversation, false) as TextView
        bubble.text = "$author\n${getString(body)}"
        bubble.setBackgroundResource(if (question) R.drawable.bg_guide_question else R.drawable.bg_guide_answer)
        bubble.layoutParams = (bubble.layoutParams as LinearLayout.LayoutParams).apply {
            gravity = if (question) Gravity.START else Gravity.END
            val inset = resources.getDimensionPixelSize(R.dimen.spacing_normal)
            if (question) marginEnd = inset else marginStart = inset
        }
        conversation.addView(bubble)
        return bubble
    }

    private fun loadRecipients(question: String?): Unit = perform(R.string.guide_support_directory_error, { loadRecipients(question) }) {
        val contacts = GuideSupport.recipients(account, api.getContacts())
        ensureCurrent()
        if (contacts.isEmpty()) {
            feedback.show(R.string.guide_support_no_recipient, canRetry = false)
        } else {
            feedback.ready()
            val dialog = redesignAlertDialog(this).setTitle(R.string.guide_support_recipient)
                .setItems(contacts.map(::contactLabel).toTypedArray()) { _, index -> review(contacts[index], question) }
                .setNegativeButton(R.string.common_cancel, null).show()
            dialog.window?.decorView?.layoutDirection = View.LAYOUT_DIRECTION_RTL
        }
    }

    private fun contactLabel(contact: GapContact) = getString(R.string.guide_support_contact, contact.name, contact.id)

    private fun review(contact: GapContact, question: String?, previous: String? = null) {
        if (currentAccount() != account) { finish(); return }
        val content = layoutInflater.inflate(R.layout.dialog_guide_support, null)
        content.findViewById<TextView>(R.id.guideSupportTarget).text = getString(R.string.guide_support_target, contactLabel(contact))
        val transfer = content.findViewById<CheckBox>(R.id.guideTransfer)
        val preview = content.findViewById<TextView>(R.id.guideDraftPreview)
        val inputLayout = content.findViewById<TextInputLayout>(R.id.guideDraftInputLayout)
        val input = content.findViewById<TextInputEditText>(R.id.guideDraftInput)
        transfer.isVisible = question != null
        inputLayout.isVisible = question == null
        input.filters = arrayOf(InputFilter.LengthFilter(GuideSupport.MAX_DRAFT))
        if (question == null) input.setText(previous.orEmpty())
        preview.text = question.orEmpty()
        transfer.isChecked = question != null && previous != null
        preview.isVisible = transfer.isChecked
        transfer.setOnCheckedChangeListener { _, checked -> preview.isVisible = checked }
        val dialog = redesignAlertDialog(this).setTitle(R.string.guide_support_review).setView(content)
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(R.string.guide_support_confirm) { _, _ ->
                val draft = if (question == null) GuideSupport.draft(true, input.text.toString())
                    else GuideSupport.draft(transfer.isChecked, question)
                openSupport(contact, question, draft)
            }.show()
        dialog.window?.decorView?.layoutDirection = View.LAYOUT_DIRECTION_RTL
    }

    private fun openSupport(contact: GapContact, question: String?, draft: String?) =
        perform(R.string.guide_support_open_error, { review(contact, question, draft) }) {
            val chat = api.createConversation(GuideSupport.privateConversation(contact)).conversation_id
            require(chat > 0)
            ensureCurrent()
            feedback.ready()
            val target = Intent(this, MessageActivity::class.java).putExtra(MessageActivity.EXTRA_CHAT_ID, chat)
            if (draft != null) target.putExtra(GuideDraftTransfer.EXTRA_KEY, GuideDraftTransfer.process.prepare(account, chat, draft))
            try {
                startActivity(target)
            } catch (failure: RuntimeException) {
                target.getStringExtra(GuideDraftTransfer.EXTRA_KEY)?.let(GuideDraftTransfer.process::discard)
                throw failure
            }
        }

    private fun ensureCurrent() {
        if (isFinishing || currentAccount() != account) {
            finish()
            throw CancellationException()
        }
    }

    private fun perform(error: Int, onRetry: () -> Unit, action: suspend kotlinx.coroutines.CoroutineScope.() -> Unit) {
        if (busy) return
        if (currentAccount() != account) { finish(); return }
        retry = null
        busy = true
        supportButtons.forEach { it.isEnabled = false }
        feedback.loading()
        findViewById<View>(R.id.peopleLoadPanel).post {
            val panel = findViewById<View>(R.id.peopleLoadPanel)
            panel.requestRectangleOnScreen(android.graphics.Rect(0, 0, panel.width, panel.height), true)
        }
        lifecycleScope.launch {
            try {
                ensureCurrent()
                action()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                ensureActive()
                ensureCurrent()
                retry = onRetry
                feedback.failed(error)
            } finally {
                busy = false
                supportButtons.forEach { it.isEnabled = true }
            }
        }
    }
}
