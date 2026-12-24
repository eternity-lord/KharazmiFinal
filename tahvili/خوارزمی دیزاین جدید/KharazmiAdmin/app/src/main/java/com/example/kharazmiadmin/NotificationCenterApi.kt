package com.example.kharazmiadmin

import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path

// لایهٔ دادهٔ NotificationCenterApi: قراردادِ Retrofit این دامنه؛ از NotificationCenterActivity.kt بیرون کشیده شد (فاز P4d).
// هم‌بسته (same package) با بقیهٔ اپ تا هیچ call site ای به import نیاز پیدا نکند.

data class GapPushStatus(val provider: String = "disabled", val device_token_count: Int = 0)

interface NotificationCenterApi {
    @GET("dashboard/push_status")
    suspend fun getPushStatus(): GapPushStatus

    @GET("notifications")
    suspend fun getNotifications(@retrofit2.http.Query("gap") gap: Boolean = true): List<NotificationItem>

    // FIX(admin-notifications): endpoint شمارش خوانده‌نشده‌ها (قبلاً وجود نداشت)
    @GET("notifications/unread_count")
    suspend fun getUnreadCount(): UnreadCountResponse

    @POST("notifications/{id}/read")
    suspend fun markRead(@Path("id") id: Int): SimpleResponse

    @POST("notifications/read_all")
    suspend fun markAllRead(): SimpleResponse
}
