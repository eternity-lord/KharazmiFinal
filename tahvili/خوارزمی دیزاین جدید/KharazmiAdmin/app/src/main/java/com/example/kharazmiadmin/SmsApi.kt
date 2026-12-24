package com.example.kharazmiadmin

import retrofit2.http.GET
import retrofit2.http.Query

// لایهٔ دادهٔ SmsApi: قراردادِ Retrofit این دامنه؛ از SmsActivity.kt بیرون کشیده شد (فاز P4d).
// هم‌بسته (same package) با بقیهٔ اپ تا هیچ call site ای به import نیاز پیدا نکند.

internal interface SmsApi {
    @GET("sms/phone_recipients")
    suspend fun phoneRecipients(@Query("group") group: String, @Query("search") search: String?,
                                @Query("date") date: String?): List<PhoneSmsRecipient>

    @GET("sms/history")
    suspend fun getHistory(): List<SmsLogItem>
}

internal data class PhoneSmsRecipient(val key: String, val name: String, val phone: String, val detail: String? = null)
