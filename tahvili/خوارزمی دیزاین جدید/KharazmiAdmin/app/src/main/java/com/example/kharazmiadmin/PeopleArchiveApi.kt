package com.example.kharazmiadmin

import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

internal data class ArchivedPerson(val id: Int, val name: String, val code: Int?, val branch_name: String?, val can_purge: Boolean)
internal data class PeopleArchivePage(val items: List<ArchivedPerson>, val next_cursor: Int?)
internal data class ArchiveActionResult(val message: String)
internal data class ArchiveTarget(val expected_code: Int)
internal data class ArchivePurgeConfirmation(val expected_code: Int, val confirmation: String = "permanent_delete")

internal interface PeopleArchiveApi {
    @GET("admin/people_archive/{kind}")
    suspend fun list(@Path("kind") kind: String, @Query("q") query: String, @Query("before_id") beforeId: Int?): PeopleArchivePage

    @POST("admin/people_archive/{kind}/{person_id}/restore")
    suspend fun restore(@Path("kind") kind: String, @Path("person_id") id: Int, @Body target: ArchiveTarget): ArchiveActionResult

    @POST("admin/people_archive/{kind}/{person_id}/purge")
    suspend fun purge(@Path("kind") kind: String, @Path("person_id") id: Int, @Body confirmation: ArchivePurgeConfirmation): ArchiveActionResult
}
