package com.example.kharazmiadmin

import android.view.View
import android.widget.TextView

/**
 * یادداشت زیر اعداد مالی بنر کلاس (مدیریت کلاس‌ها و پنل معلم).
 *
 * هدف شفافیت است: بدهی نمایش‌داده‌شده فقط مال «همین کلاس» است و بابت چند جلسهٔ ثبت‌شدهٔ همین کلاس.
 * فقط نمایش است و هیچ عدد مالی را تغییر نمی‌دهد. سرور قدیمی فیلد را نمی‌فرستد ⇒ یادداشت پنهان.
 */
object ClassBannerNotes {
    fun debtNoteRes(unpaidClassSessions: Int?, sessionsBilled: Int?, debtTeacher: Long, debtInstitute: Long): Int? {
        // A legacy per-student sum cannot tell us how many class meetings are unpaid.
        if (unpaidClassSessions == null || (debtTeacher <= 0 && debtInstitute <= 0)) return null
        if (unpaidClassSessions > 0) return R.string.banner_debt_sessions
        if (sessionsBilled == 0) return R.string.banner_debt_contract
        return null
    }

    fun bindDebtNote(view: TextView, unpaidClassSessions: Int?, sessionsBilled: Int?, debtTeacher: Long, debtInstitute: Long) {
        val res = debtNoteRes(unpaidClassSessions, sessionsBilled, debtTeacher, debtInstitute)
        if (res == null) {
            view.visibility = View.GONE
            view.text = ""
        } else {
            view.text = if (res == R.string.banner_debt_sessions)
                view.context.getString(res, unpaidClassSessions ?: 0)
            else view.context.getString(res)
            view.visibility = View.VISIBLE
        }
    }
}
