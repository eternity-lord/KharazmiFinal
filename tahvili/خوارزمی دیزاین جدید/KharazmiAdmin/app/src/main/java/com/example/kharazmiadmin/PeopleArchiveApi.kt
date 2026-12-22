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

internal data class LegacyFinancePlan(val student_id: Int, val enrollment_id: Int, val transaction_ids: List<Int>,
    val settlement_ids: List<Int>, val covered: List<Long>, val wallet_before: List<Long>, val wallet_after: List<Long>)
internal data class LegacyFinanceItem(val enrollment_id: Int, val student_name: String, val course_name: String,
    val course_code: String, val teacher_name: String, val plan: LegacyFinancePlan?)
internal data class LegacyFinancePage(val items: List<LegacyFinanceItem>, val next_cursor: Int?)
internal data class LegacyFinanceConfirmation(val plan: LegacyFinancePlan, val confirmation: String = "repair_one_legacy_case")

internal interface PeopleArchiveApi {
    @GET("admin/people_archive/legacy_finance/cases")
    suspend fun findLegacyCases(@Query("q") query: String, @Query("before_id") beforeId: Int?): LegacyFinancePage

    @POST("admin/people_archive/legacy_finance/{enrollment_id}/apply")
    suspend fun applyLegacyCase(@Path("enrollment_id") enrollmentId: Int, @Body confirmation: LegacyFinanceConfirmation): ArchiveActionResult

    @GET("admin/people_archive/{kind}")
    suspend fun list(@Path("kind") kind: String, @Query("q") query: String, @Query("before_id") beforeId: Int?): PeopleArchivePage

    @POST("admin/people_archive/{kind}/{person_id}/restore")
    suspend fun restore(@Path("kind") kind: String, @Path("person_id") id: Int, @Body target: ArchiveTarget): ArchiveActionResult

    @POST("admin/people_archive/{kind}/{person_id}/purge")
    suspend fun purge(@Path("kind") kind: String, @Path("person_id") id: Int, @Body confirmation: ArchivePurgeConfirmation): ArchiveActionResult
}
