package com.example.kharazmiadmin

import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path

internal data class SessionDeletionOptions(val can_delete_directly: Boolean, val sessions: List<SessionDeletionOption>)
internal data class SessionDeletionOption(
    val session_id: Int,
    val session_code: Int?,
    val date: String?,
    val settled: Boolean,
    val pending: Boolean
)
internal data class SessionDeletionResult(val status: String, val message: String)
internal data class PendingSessionDeletion(
    val request_id: Int,
    val session_id: Int,
    val session_code: Int?,
    val date: String?,
    val course_title: String,
    val requester_name: String
)
internal data class SessionDeletionDecision(val approve: Boolean)

internal interface SessionDeletionApi {
    @GET("attendance/classes/{course_id}/deletable_sessions")
    suspend fun options(@Path("course_id") courseId: Int): SessionDeletionOptions

    @POST("attendance/classes/{course_id}/sessions/{session_id}/delete")
    suspend fun removeOrRequest(@Path("course_id") courseId: Int, @Path("session_id") sessionId: Int): SessionDeletionResult

    @GET("admin/session_deletion_requests")
    suspend fun pending(): List<PendingSessionDeletion>

    @POST("admin/session_deletion_requests/{request_id}/decision")
    suspend fun decide(@Path("request_id") requestId: Int, @Body decision: SessionDeletionDecision): SimpleResponse
}
