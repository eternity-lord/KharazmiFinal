package com.example.kharazmiadmin

import android.widget.ImageView
import androidx.fragment.app.FragmentActivity
import com.bumptech.glide.Glide
import com.bumptech.glide.load.engine.DiskCacheStrategy
import com.bumptech.glide.load.model.GlideUrl
import com.bumptech.glide.load.model.LazyHeaders

internal object TeacherAvatar {
    fun bind(activity: FragmentActivity, image: ImageView, teacherId: Int, name: String) {
        val fallback = AvatarHelper.getAvatar(activity, name.trim(), teacherId)
        val token = SecureLoginStore.getToken(activity)
        val glide = Glide.with(activity)
        if (token.isBlank() || teacherId <= 0) {
            glide.clear(image)
            image.setImageDrawable(fallback)
            return
        }
        val url = RetrofitClient.getBaseUrl(activity) + "teachers/$teacherId/photo"
        val auth = LazyHeaders.Builder().addHeader("Authorization", "Bearer $token").build()
        glide.load(GlideUrl(url, auth))
            .diskCacheStrategy(DiskCacheStrategy.NONE)
            .skipMemoryCache(true)
            .placeholder(fallback).error(fallback)
            .circleCrop().into(image)
    }
}
