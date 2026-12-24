package com.example.kharazmiadmin

import retrofit2.http.*

// لایهٔ دادهٔ MessageApi: قراردادِ Retrofit این دامنه؛ از MessageActivity.kt بیرون کشیده شد (فاز P4d).
// هم‌بسته (same package) با بقیهٔ اپ تا هیچ call site ای به import نیاز پیدا نکند.

interface MessageApi {
    @GET("messages/conversations")
    suspend fun getConversations(@Query("gap") gap: Boolean = true): List<ConversationItem>

    @POST("messages/conversations/create")
    suspend fun createConversation(@Body req: ConversationCreateRequest): GapCreateResult

    @GET("messages/contacts")
    suspend fun getContacts(): List<GapContact>

    @POST("messages/conversations/{id}/state")
    suspend fun updateState(@Path("id") id: Int, @Body req: GapStateRequest): Unit

    @GET("messages/conversations/{id}/history")
    suspend fun getHistory(@Path("id") id: Int, @Query("gap") gap: Boolean = true): List<MessageHistoryItem>

    @POST("messages/conversations/{id}/send")
    suspend fun sendMessage(@Path("id") id: Int, @Body req: MessageSendRequest): SimpleResponse

    @Multipart
    @POST("messages/conversations/{id}/attachment")
    suspend fun sendAttachment(@Path("id") id: Int, @Part file: okhttp3.MultipartBody.Part,
                               @Part("client_id") key: okhttp3.RequestBody): SimpleResponse

    @Streaming
    @GET("messages/{id}/attachment")
    suspend fun getAttachment(@Path("id") id: Int): okhttp3.ResponseBody

    @POST("messages/broadcast")
    suspend fun sendBroadcast(@Body req: BroadcastMessageRequest): SimpleResponse

    @POST("messages/conversations/{id}/pin")
    suspend fun setPin(@Path("id") id: Int, @Body req: PinToggleRequest): PinToggleResponse
}
