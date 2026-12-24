package com.example.kharazmiadmin

import okhttp3.MultipartBody
import retrofit2.http.GET
import retrofit2.http.Multipart
import retrofit2.http.POST
import retrofit2.http.Part

internal data class TeacherSelfProfile(
    val teacher_id: Int,
    val name: String,
    val mobile: String?,
    val national_code: String?,
    val birth_date: String?,
)

internal interface TeacherSelfProfileApi {
    @GET("teachers/me/profile")
    suspend fun getSelfProfile(): TeacherSelfProfile

    @Multipart
    @POST("teachers/me/photo")
    suspend fun updateSelfPhoto(@Part file: MultipartBody.Part): SimpleResponse
}
