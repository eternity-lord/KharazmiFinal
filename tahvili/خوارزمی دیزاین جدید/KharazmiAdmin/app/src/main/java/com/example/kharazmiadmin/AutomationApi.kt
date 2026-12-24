package com.example.kharazmiadmin

import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path
import retrofit2.http.Query

internal data class AutomationRuleRow(val id: Int, val name: String?, val condition_type: String?,
    val threshold: Double?, val action_type: String?, val active: Boolean?)
internal data class AutomationRuleWrite(val name: String? = null, val condition_type: String? = null,
    val threshold: Double? = null, val action_type: String? = null, val active: Boolean? = null)
internal data class AutomationLogRow(val triggered_at: String?, val details: String?)
internal data class AutomationResult(val status: String, val triggered_actions_count: Int)

internal interface AutomationApi {
    @GET("automation/rules")
    suspend fun list(): List<AutomationRuleRow>
    @POST("automation/rules")
    suspend fun create(@Body body: AutomationRuleWrite): SimpleResponse
    @PUT("automation/rules/{rule_id}")
    suspend fun update(@Path("rule_id") id: Int, @Body body: AutomationRuleWrite): SimpleResponse
    @GET("automation/logs")
    suspend fun history(@Query("rule_id") id: Int, @Query("limit") limit: Int = 30): List<AutomationLogRow>
    @POST("automation/run_rules")
    suspend fun execute(@Query("rule_id") id: Int, @Query("dry_run") dryRun: Boolean): AutomationResult
}
