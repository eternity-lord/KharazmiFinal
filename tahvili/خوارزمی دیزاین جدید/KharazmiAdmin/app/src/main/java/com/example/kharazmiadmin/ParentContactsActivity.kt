package com.example.kharazmiadmin

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import android.widget.Toast
import androidx.core.widget.doAfterTextChanged
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.textfield.TextInputEditText
import com.google.android.material.button.MaterialButton
import retrofit2.http.GET
import retrofit2.http.Query


class ParentContactsActivity : BaseActivity() {

    private lateinit var rv: RecyclerView
    private lateinit var etSearch: TextInputEditText
    private lateinit var api: ParentContactsApi
    private val searchRequests by lazy { DebouncedRequest(lifecycleScope) }
    private lateinit var state: PeopleLoadState
    private lateinit var swipe: androidx.swiperefreshlayout.widget.SwipeRefreshLayout
    private var renderedQuery: String? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_parent_contacts)
        rv = findViewById(R.id.rvContacts)
        etSearch = findViewById(R.id.etSearch)
        swipe = findViewById(R.id.swipeRefreshLayout)
        rv.layoutManager = LinearLayoutManager(this)
        api = RetrofitClient.getInstance(this).create(ParentContactsApi::class.java)
        state = PeopleLoadState(this) { fetchData(query()) }
        swipe.setOnRefreshListener {
            val query = query()
            CacheManager.clear(this, "parent_contacts_$query")
            fetchData(query, fromSwipe = true)
        }
        etSearch.doAfterTextChanged { fetchData(query(), debounce = true) }
        fetchData(query())
    }

    private fun query() = etSearch.text?.toString().orEmpty().trim()

    private fun fetchData(query: String, debounce: Boolean = false, fromSwipe: Boolean = false) {
        if (!fromSwipe) swipe.isRefreshing = false
        state.loading()
        if (renderedQuery != query) rv.adapter = null
        val type = object : com.google.gson.reflect.TypeToken<List<ParentContactItem>>() {}.type
        searchRequests.submit(debounce) {
            CachedApiCall.execute(
                context = this@ParentContactsActivity,
                cacheKey = "parent_contacts_$query",
                type = type,
                networkCall = { api.getParentContacts(null, query.ifEmpty { null }) },
                onSuccess = { list, isOffline, timestamp ->
                    swipe.isRefreshing = false
                    renderedQuery = query
                    rv.adapter = ParentContactsAdapter(list)
                    if (list.isEmpty()) state.show(R.string.pcon_empty, canRetry = false) else state.ready()
                    if (isOffline) CachedApiCall.showOfflineBanner(this@ParentContactsActivity, timestamp)
                    else CachedApiCall.hideOfflineBanner(this@ParentContactsActivity)
                },
                onFailure = {
                    swipe.isRefreshing = false
                    val hasSavedRows = renderedQuery == query && (rv.adapter?.itemCount ?: 0) > 0
                    state.failed(if (hasSavedRows) R.string.redesign_people_stale else R.string.common_offline_empty)
                }
            )
        }
    }

    private fun openContactAction(action: String, scheme: String, phone: String) {
        if (phone.isBlank()) return
        try {
            startActivity(Intent(action, Uri.fromParts(scheme, phone, null)))
        } catch (_: android.content.ActivityNotFoundException) {
            Toast.makeText(this, R.string.redesign_parent_no_handler, Toast.LENGTH_LONG).show()
        }
    }

    // آداپتور لیست شماره تماس‌ها
    inner class ParentContactsAdapter(private val list: List<ParentContactItem>) : RecyclerView.Adapter<ParentContactsAdapter.VH>() {

        inner class VH(v: View) : RecyclerView.ViewHolder(v) {
            val tvStudentName: TextView = v.findViewById(R.id.tvStudentName)
            val tvClasses: TextView = v.findViewById(R.id.tvClasses)
            val tvParentPhone: TextView = v.findViewById(R.id.tvParentPhone)
            val tvStudentPhone: TextView = v.findViewById(R.id.tvStudentPhone)
            val btnCallParent: MaterialButton = v.findViewById(R.id.btnCallParent)
            val btnSmsParent: MaterialButton = v.findViewById(R.id.btnSmsParent)
        }

        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
            val v = LayoutInflater.from(parent.context).inflate(R.layout.item_parent_contact, parent, false)
            return VH(v)
        }

        override fun onBindViewHolder(holder: VH, position: Int) {
            val item = list[position]
            holder.tvStudentName.text = item.student_name
            holder.tvParentPhone.text = getString(R.string.pcon_par_phone, item.parent_mobile.ifEmpty { getString(R.string.pcon_unset) })
            holder.tvStudentPhone.text = getString(R.string.pcon_st_phone, item.student_mobile.ifEmpty { getString(R.string.pcon_unset) })
            
            val classesText = item.classes.joinToString("، ")
            holder.tvClasses.text = getString(R.string.pcon_classes, classesText.ifEmpty { getString(R.string.pcon_unenrolled) })

            val phone = item.parent_mobile.trim()
            holder.btnCallParent.isEnabled = phone.isNotEmpty()
            holder.btnSmsParent.isEnabled = phone.isNotEmpty()
            holder.btnCallParent.contentDescription = getString(R.string.redesign_parent_call_named, item.student_name)
            holder.btnSmsParent.contentDescription = getString(R.string.redesign_parent_sms_named, item.student_name)
            holder.btnCallParent.setOnClickListener { openContactAction(Intent.ACTION_DIAL, "tel", phone) }
            holder.btnSmsParent.setOnClickListener { openContactAction(Intent.ACTION_SENDTO, "smsto", phone) }

            // کلیک روی ردیف برای باز کردن پروفایل دانش‌آموز
            holder.itemView.setOnClickListener {
                val intent = Intent(this@ParentContactsActivity, StudentProfileActivity::class.java)
                intent.putExtra("STUDENT_ID", item.student_id)
                startActivity(intent)
            }
        }

        override fun getItemCount() = list.size
    }
}
