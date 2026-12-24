package com.example.kharazmiadmin

import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path

// لایهٔ دادهٔ InstituteSettingsApi: قراردادِ Retrofit این دامنه؛ از InstituteSettingsActivity.kt بیرون کشیده شد (فاز P4d).
// هم‌بسته (same package) با بقیهٔ اپ تا هیچ call site ای به import نیاز پیدا نکند.

// API Interface

interface InstituteSettingsApi {
    @GET("admin/institute_settings")
    suspend fun getSettings(): InstituteSettings

    @PUT("admin/institute_settings")
    suspend fun updateSettings(@Body data: okhttp3.RequestBody): SimpleResponse

    @PUT("admin/institute_settings/sections/{section}")
    suspend fun updateSection(@Path("section") section: String, @Body data: okhttp3.RequestBody): InstituteSectionResult

    @retrofit2.http.Multipart
    @POST("admin/institute_settings/upload_logo")
    suspend fun uploadLogo(
        @retrofit2.http.Part file: okhttp3.MultipartBody.Part
    ): SimpleResponse
}

data class InstituteSectionResult(val message: String, val values: com.google.gson.JsonObject)
