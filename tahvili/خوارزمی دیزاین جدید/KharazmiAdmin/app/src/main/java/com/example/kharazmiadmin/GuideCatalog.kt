package com.example.kharazmiadmin

import androidx.annotation.StringRes

internal enum class GuideCategory(@StringRes val label: Int) {
    CLASS(R.string.guide_category_classes),
    FINANCE(R.string.guide_category_finance),
    ACCOUNT(R.string.guide_category_account),
    REPORTS(R.string.guide_category_reports),
    COMMUNICATION(R.string.guide_category_communication),
}

/** Curated navigation answers, not generated advice. IDs are stable across app versions. */
internal data class GuideTopic(
    val id: String, val category: GuideCategory, @StringRes val question: Int,
    @StringRes val answer: Int, val keywords: String, val roles: Set<String>,
)

internal object GuideCatalog {
    private val both = setOf("admin", "teacher")
    private val admin = setOf("admin")
    private val teacher = setOf("teacher")
    private val entries = listOf(
        GuideTopic("teacher_live", GuideCategory.CLASS, R.string.guide_q_live, R.string.guide_a_live,
            "حضور غیاب حاضر غایب جلسه لایو", teacher),
        GuideTopic("teacher_past", GuideCategory.CLASS, R.string.guide_q_past, R.string.guide_a_past,
            "جلسه گذشته حضور غیاب ویرایش", teacher),
        GuideTopic("admin_approval", GuideCategory.CLASS, R.string.guide_q_approval, R.string.guide_a_approval,
            "کلاس معلق منتظر تایید تأیید درخواست", admin),
        GuideTopic("admin_installment", GuideCategory.FINANCE, R.string.guide_q_installment, R.string.guide_a_installment,
            "دانش آموز اقساط پرداخت قسط تاریخ مبلغ سررسید", admin),
        GuideTopic("admin_sms", GuideCategory.COMMUNICATION, R.string.guide_q_sms, R.string.guide_a_sms,
            "بدهکار بدهی پیامک سیم کارت یادآوری SMS", admin),
        GuideTopic("admin_automation", GuideCategory.COMMUNICATION, R.string.guide_q_automation, R.string.guide_a_automation,
            "پیش نمایش قانون اتوماسیون پیامک تقویم", admin),
        GuideTopic("teacher_rate", GuideCategory.FINANCE, R.string.guide_q_rate, R.string.guide_a_rate,
            "نرخ پیشنهادی مدیر تعرفه شمار حاضرین", teacher),
        GuideTopic("teacher_photo", GuideCategory.ACCOUNT, R.string.guide_q_photo, R.string.guide_a_photo,
            "معلم پروفایل من گالری آواتار تولد عکس", teacher),
        GuideTopic("admin_settings", GuideCategory.ACCOUNT, R.string.guide_q_settings, R.string.guide_a_settings,
            "آموزشگاه چاپ کارت تنظیمات لوگو ارتباط", admin),
        GuideTopic("admin_analytics", GuideCategory.REPORTS, R.string.guide_q_analytics, R.string.guide_a_analytics,
            "خروجی مانده تاریخی بدهی دریافت تعهد گزارش شعبه excel pdf", admin),
        GuideTopic("teacher_report", GuideCategory.REPORTS, R.string.guide_q_teacher_report, R.string.guide_a_teacher_report,
            "طلب معلم گزارش مالی تسویه ماهانه", teacher),
        GuideTopic("gap_private", GuideCategory.COMMUNICATION, R.string.guide_q_gap, R.string.guide_a_gap,
            "پیام گفتگو چت پشتیبانی خصوصی مدیریت مدرسه", both),
    )

    fun forRole(role: String) = entries.filter { role in it.roles }

    fun filter(role: String, category: GuideCategory?, phrase: String, text: (Int) -> String): List<GuideTopic> {
        val words = normalize(phrase).split(' ').filter(String::isNotEmpty)
        return forRole(role).filter { topic ->
            (category == null || topic.category == category) && (words.isEmpty() ||
                normalize("${text(topic.question)} ${topic.keywords} ${text(topic.answer)}").let { haystack ->
                    // Word-level checking works with both separated and half-spaced Persian phrases.
                    words.all { it in haystack }
                })
        }
    }

    internal fun normalize(value: String): String = buildString {
        for (character in InputValidation.normalizeDigits(value).lowercase()) {
            when (character) {
                'ي', 'ى' -> append('ی')
                'ك' -> append('ک')
                'أ', 'إ', 'آ', 'ٱ' -> append('ا')
                '\u200c', '\u200d' -> append(' ')
                '\u0640', in '\u064b'..'\u065f', '\u0670' -> Unit
                else -> append(if (character.isLetterOrDigit()) character else ' ')
            }
        }
    }.trim().replace(Regex(" +"), " ")
}
