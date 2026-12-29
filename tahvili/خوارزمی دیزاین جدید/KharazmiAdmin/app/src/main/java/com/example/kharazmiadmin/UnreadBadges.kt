package com.example.kharazmiadmin

import android.view.View
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import retrofit2.Retrofit
import java.text.NumberFormat
import java.util.Locale

private const val BADGE_REFRESH_MS = 30_000L

internal fun unreadBadgeLabel(count: Long?): String? = count?.takeIf { it > 0 }?.let {
    NumberFormat.getIntegerInstance(Locale.forLanguageTag("fa-IR")).format(it)
}

internal fun TextView.showUnreadBadge(count: Long?, anchor: View? = null) =
    showCountBadge(count, anchor, R.string.unread_badge_description)

internal fun TextView.showCountBadge(count: Long?, anchor: View?, @androidx.annotation.StringRes description: Int) {
    val label = unreadBadgeLabel(count)
    text = label.orEmpty()
    visibility = if (label == null) View.GONE else View.VISIBLE
    ViewCompat.setStateDescription(anchor ?: this, label?.let { context.getString(description, it) })
}

// A missing count from an older server isn't a zero. Only sum a complete inbox response.
internal fun gapUnreadTotal(rows: List<ConversationItem>): Long? {
    var total = 0L
    for (row in rows) {
        val count = row.unread_count?.takeIf { it >= 0 } ?: return null
        total += count
    }
    return total
}

internal suspend fun loadNotificationUnread(retrofit: Retrofit): Long? =
    retrofit.create(NotificationCenterApi::class.java).getUnreadCount().unread?.toLong()

internal suspend fun loadGapUnread(retrofit: Retrofit): Long? =
    gapUnreadTotal(retrofit.create(MessageApi::class.java).getConversations())

/** Recheck immediately on return, and periodically only while the destination is visible. */
internal fun AppCompatActivity.observeUnreadCount(
    eligible: () -> Boolean = { true },
    load: suspend (Retrofit) -> Long?,
    render: (Long?) -> Unit,
) {
    lifecycleScope.launch {
        repeatOnLifecycle(Lifecycle.State.RESUMED) {
            try {
                while (isActive) {
                    val token = SecureLoginStore.getToken(this@observeUnreadCount)
                    val retrofit = if (token.isNotBlank() && eligible()) RetrofitClient.getInstance(this@observeUnreadCount) else null
                    val count = if (retrofit == null) null else try {
                        load(retrofit)
                    } catch (e: CancellationException) {
                        throw e
                    } catch (_: Exception) {
                        null // No badge rather than an invented or stale number on failure.
                    }
                    render(count.takeIf {
                        it != null && eligible() && token == SecureLoginStore.getToken(this@observeUnreadCount) &&
                            retrofit === RetrofitClient.getInstance(this@observeUnreadCount)
                    })
                    delay(if (retrofit == null) 1_000L else BADGE_REFRESH_MS)
                }
            } finally {
                render(null)
            }
        }
    }
}
