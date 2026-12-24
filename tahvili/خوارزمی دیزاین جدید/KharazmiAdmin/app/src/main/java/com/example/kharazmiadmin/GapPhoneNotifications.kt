package com.example.kharazmiadmin

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat

internal object GapPhoneNotifications {
    const val EXTRA_NOTIFICATION_ID = "gap_notification_id"
    const val EXTRA_OWNER_ID = "gap_push_owner"
    const val EXTRA_OWNER_ROLE = "gap_push_role"
    private const val CHAT_CHANNEL = "kh_gap_chat"
    private const val SCHOOL_CHANNEL = "kh_gap_school"

    fun ownerMatches(context: Context, user: Int, role: String?): Boolean {
        val prefs = context.getSharedPreferences("UserCreds", Context.MODE_PRIVATE)
        return user > 0 && role in listOf("admin", "teacher") && !SecureLoginStore.getToken(context).isBlank() &&
            prefs.getInt("PUSH_ACCOUNT_USER_ID", if (role == "admin") prefs.getInt("USER_ID", 0) else 0) == user &&
            prefs.getString("USER_SUB_ROLE", null) == role
    }

    fun ensureChannels(context: Context) {
        if (Build.VERSION.SDK_INT < 26) return
        val manager = context.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannels(listOf(
            NotificationChannel(CHAT_CHANNEL, context.getString(R.string.gap_title), NotificationManager.IMPORTANCE_HIGH),
            NotificationChannel(SCHOOL_CHANNEL, context.getString(R.string.gap_school_channel), NotificationManager.IMPORTANCE_DEFAULT)
        ))
    }

    fun show(context: Context, data: Map<String, String>) {
        val realm = BuildConfig.FCM_REALM.trim()
        if (realm.isEmpty() || data["realm"] != realm) return
        val owner = data["uid"]?.toIntOrNull() ?: return
        val role = data["role"] ?: return
        if (!ownerMatches(context, owner, role)) return
        val notificationId = data["notification_id"]?.toIntOrNull()?.takeIf { it > 0 } ?: return
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return
        val manager = NotificationManagerCompat.from(context)
        if (!manager.areNotificationsEnabled()) return
        ensureChannels(context)
        val chatId = data["conversation_id"]?.toIntOrNull()?.takeIf { it > 0 && data["type"] == "message" }
        val channel = if (chatId != null) CHAT_CHANNEL else SCHOOL_CHANNEL
        val intent = if (chatId != null) Intent(context, MessageActivity::class.java).putExtra(MessageActivity.EXTRA_CHAT_ID, chatId)
            else Intent(context, NotificationCenterActivity::class.java).putExtra(EXTRA_NOTIFICATION_ID, notificationId)
        intent.putExtra(EXTRA_OWNER_ID, owner).putExtra(EXTRA_OWNER_ROLE, role)
        val pending = PendingIntent.getActivity(context, notificationId, intent,
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val notice = NotificationCompat.Builder(context, channel)
            .setSmallIcon(android.R.drawable.ic_dialog_email)
            .setContentTitle(context.getString(if (chatId != null) R.string.gap_title else R.string.app_name))
            .setContentText(context.getString(if (chatId != null) R.string.gap_push_generic_chat else R.string.gap_push_generic_school))
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setPriority(if (chatId != null) NotificationCompat.PRIORITY_HIGH else NotificationCompat.PRIORITY_DEFAULT)
            .setDefaults(NotificationCompat.DEFAULT_SOUND)
            .setContentIntent(pending).setAutoCancel(true).build()
        try { manager.notify("kh-gap", notificationId, notice) }
        catch (_: SecurityException) { /* Permission may be changed while the app is backgrounded. */ }
    }
}
