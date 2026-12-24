package com.example.kharazmiadmin

import java.util.Calendar

internal object TimelineDates {
    private val dateText = Regex("(?<!\\d)[0-9۰-۹٠-٩]{4}[-/][0-9۰-۹٠-٩]{1,2}[-/][0-9۰-۹٠-٩]{1,2}(?!\\d)")
    private val clockText = Regex("[ T]([0-9]{2}:[0-9]{2}(?::[0-9]{2})?)$")

    fun jalaliDate(raw: String): String? {
        val calendar = JalaliUtils.parseProjectDate(raw) ?: return null
        val (year, month, day) = JalaliUtils.gregorianToJalali(calendar.get(Calendar.YEAR),
            calendar.get(Calendar.MONTH) + 1, calendar.get(Calendar.DAY_OF_MONTH))
        return JalaliUtils.formatJalali(year, month, day)
    }

    fun displayStamp(raw: String): String? = jalaliDate(raw)?.let { day ->
        val clock = clockText.find(raw)?.groupValues?.get(1)
        persianDigits(if (clock == null) day else "$day · $clock")
    }

    fun displayText(raw: String): String = persianDigits(dateText.replace(raw) { match -> jalaliDate(match.value) ?: match.value })

    private fun persianDigits(raw: String): String = raw.map { char ->
        when (char) {
            in '0'..'9' -> '۰' + (char - '0')
            in '٠'..'٩' -> '۰' + (char - '٠')
            else -> char
        }
    }.joinToString("")
}
