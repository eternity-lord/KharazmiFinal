package com.example.kharazmiadmin

internal data class PhoneSmsDraft(
    val key: String, val name: String, val phone: String?, val text: String, val detail: String? = null
)

internal object PhoneSmsPlan {
    const val MAX_BATCH = 30

    fun normalize(phone: String?): String? {
        val raw = InputValidation.normalizeDigits(phone.orEmpty()).filterNot { it in " -()" }
        val local = when {
            raw.startsWith("+98") -> "0" + raw.drop(3)
            raw.startsWith("0098") -> "0" + raw.drop(4)
            raw.startsWith("98") && raw.length == 12 -> "0" + raw.drop(2)
            raw.length == 10 && raw.startsWith("9") -> "0$raw"
            else -> raw
        }
        return local.takeIf { it.matches(Regex("09[0-9]{9}")) }
    }

    fun valid(candidates: List<PhoneSmsDraft>): List<PhoneSmsDraft> = candidates.mapNotNull { draft ->
        normalize(draft.phone)?.let { draft.copy(phone = it) }
    }

    fun prepare(candidates: List<PhoneSmsDraft>): List<PhoneSmsDraft> =
        valid(candidates).distinctBy { it.phone to it.text }
}
