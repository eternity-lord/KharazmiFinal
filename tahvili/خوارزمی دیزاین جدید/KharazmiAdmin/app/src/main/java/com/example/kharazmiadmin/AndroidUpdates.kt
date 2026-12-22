package com.example.kharazmiadmin

import android.content.Context
import android.content.Intent
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.appcompat.app.AlertDialog
import androidx.core.content.FileProvider
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import com.google.gson.Gson
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

internal data class AndroidUpdate(val version: String, val versionCode: Int, val url: String, val sha256: String, val size: Long)

internal object AndroidUpdates {
    const val CHECK_INTERVAL_MS = 15 * 60_000L
    private data class Status(val android: AndroidUpdate? = null)
    private data class Published(val draft: Boolean?, val prerelease: Boolean?, val assets: List<ReleaseAsset>?)
    private data class ReleaseAsset(val name: String?, val digest: String?, val size: Long?, val state: String?)
    private const val SOURCE = "https://github.com/eternity-lord/KharazmiFinal/releases/download/"
    private const val MAX_BYTES = 180L * 1024 * 1024
    private val hosts = setOf("github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com")
    private val gson = Gson()
    private val lock = Mutex()
    private val check = OkHttpClient.Builder().followRedirects(false).followSslRedirects(false)
        .callTimeout(3, TimeUnit.SECONDS).build()
    private val publicCheck = check.newBuilder().callTimeout(5, TimeUnit.SECONDS).build()
    private val download = check.newBuilder().callTimeout(3, TimeUnit.MINUTES)
        .connectTimeout(10, TimeUnit.SECONDS).readTimeout(20, TimeUnit.SECONDS).build()
    @Volatile private var lastBase = ""
    @Volatile private var nextCheck = 0L

    private fun AndroidUpdate.valid(): Boolean {
        val prefix = if (BuildConfig.UPDATE_CHANNEL == "original") "Kharazmi" else "Kharazmi-Redesign"
        return Regex("(?:0|[1-9][0-9]{0,5})(?:\\.(?:0|[1-9][0-9]{0,5})){2}").matches(version) &&
            versionCode > BuildConfig.VERSION_CODE && size in 1..MAX_BYTES &&
            Regex("[0-9a-f]{64}").matches(sha256) && url == "${SOURCE}v$version/$prefix-$version.apk"
    }

    private fun prefs(context: Context) = context.getSharedPreferences("RequiredAppUpdate", Context.MODE_PRIVATE)

    fun pending(context: Context): AndroidUpdate? = runCatching {
        prefs(context).getString(BuildConfig.UPDATE_CHANNEL, null)?.let { gson.fromJson(it, AndroidUpdate::class.java) }
            ?.takeIf { it.valid() }
    }.getOrNull()

    fun needsCheck(context: Context): Boolean = lastBase != RetrofitClient.getBaseUrl(context) ||
        android.os.SystemClock.elapsedRealtime() >= nextCheck

    suspend fun refresh(context: Context): AndroidUpdate? = withContext(Dispatchers.IO) {
        lock.withLock {
            val base = RetrofitClient.getBaseUrl(context)
            val cached = pending(context)
            if (!needsCheck(context)) return@withLock cached
            val target = HttpUrl.parse(base)?.resolve("updates/status")?.newBuilder()
                ?.addQueryParameter("channel", BuildConfig.UPDATE_CHANNEL)?.build()
            val latest = runCatching {
                if (target == null) return@runCatching null
                check.newCall(Request.Builder().url(target).build()).execute().use { response ->
                    if (!response.isSuccessful) return@use null
                    val source = response.body()?.source() ?: return@use null
                    if (source.request(8193L)) throw IOException("Invalid update metadata")
                    gson.fromJson(source.readUtf8(), Status::class.java).android?.takeIf { it.valid() }
                }
            }.getOrNull()
            lastBase = base
            nextCheck = android.os.SystemClock.elapsedRealtime() + CHECK_INTERVAL_MS
            if (latest != null && (cached == null || latest.versionCode > cached.versionCode) &&
                runCatching { corroborate(latest) }.getOrDefault(false)) {
                prefs(context).edit().putString(BuildConfig.UPDATE_CHANNEL, gson.toJson(latest)).apply()
                latest
            } else cached
        }
    }

    // Local servers can still use HTTP. Do not persist a mandatory lock on LAN-provided metadata alone.
    private fun corroborate(entry: AndroidUpdate): Boolean {
        val releaseUrl = "https://api.github.com/repos/eternity-lord/KharazmiFinal/releases/tags/v${entry.version}"
        val published = publicCheck.newCall(Request.Builder().url(releaseUrl).build()).execute().use { response ->
            if (!response.isSuccessful) return false
            val source = response.body()?.source() ?: return false
            if (source.request(131073L)) return false
            gson.fromJson(source.readUtf8(), Published::class.java)
        }
        if (published.draft != false || published.prerelease != false) return false
        val assets = published.assets.orEmpty()
        if (assets.none { it.state == "uploaded" && it.name == entry.url.substringAfterLast('/') &&
                it.digest == "sha256:${entry.sha256}" && it.size == entry.size }) return false
        val metadata = assets.firstOrNull { it.name == "kharazmi-update.json" && it.state == "uploaded" } ?: return false
        val metadataSize = metadata.size?.takeIf { it in 1L..4096L } ?: return false
        val metadataUrl = "${SOURCE}v${entry.version}/kharazmi-update.json"
        val bytes = fromGithub(publicCheck, metadataUrl) { response ->
            val source = response.body()?.source() ?: throw IOException("Empty manifest")
            if (source.request(metadataSize + 1)) throw IOException("Invalid manifest size")
            source.readByteArray()
        }
        if (bytes.size.toLong() != metadataSize || metadata.digest != "sha256:${hexSha256(bytes)}") return false
        val manifest = gson.fromJson(bytes.decodeToString(), com.google.gson.JsonObject::class.java)
        return manifest.get("schema")?.asInt == 1 && manifest.get("version")?.asString == entry.version &&
            manifest.getAsJsonObject("android")?.get(BuildConfig.UPDATE_CHANNEL)?.asInt == entry.versionCode
    }

    private fun hexSha256(bytes: ByteArray) = MessageDigest.getInstance("SHA-256").digest(bytes)
        .joinToString("") { "%02x".format(it) }

    private fun <T> fromGithub(client: OkHttpClient, rawUrl: String, consume: (okhttp3.Response) -> T): T {
        var url = HttpUrl.parse(rawUrl) ?: throw IOException("Invalid URL")
        repeat(4) {
            if (!url.isHttps || url.host() !in hosts || url.port() != 443 || url.username().isNotEmpty() || url.password().isNotEmpty()) {
                throw IOException("Untrusted download redirect")
            }
            client.newCall(Request.Builder().url(url).build()).execute().use { response ->
                if (response.isRedirect) {
                    url = response.header("Location")?.let { url.resolve(it) } ?: throw IOException("Missing redirect")
                } else {
                    if (!response.isSuccessful) throw IOException("Download unavailable")
                    return consume(response)
                }
            }
        }
        throw IOException("Too many redirects")
    }

    suspend fun apk(context: Context, entry: AndroidUpdate): File = withContext(Dispatchers.IO) {
        require(entry.valid())
        val dir = File(context.cacheDir, "app-updates").apply { mkdirs() }
        val ready = File(dir, "update-${entry.versionCode}.apk")
        if (ready.isFile && verifyFile(context, ready, entry)) return@withContext ready
        ready.delete()
        val temp = File.createTempFile("download-", ".apk", dir)
        try {
            fromGithub(download, entry.url) { response ->
                val stream = response.body()?.byteStream() ?: throw IOException("Empty download")
                temp.outputStream().use { output ->
                    val buffer = ByteArray(64 * 1024)
                    var size = 0L
                    while (true) {
                        val count = stream.read(buffer)
                        if (count < 0) break
                        size += count
                        if (size > entry.size) throw IOException("Invalid download size")
                        output.write(buffer, 0, count)
                    }
                }
            }
            if (!verifyFile(context, temp, entry) || !temp.renameTo(ready)) {
                throw IOException("APK verification failed")
            }
            dir.listFiles()?.filter { it != ready && it.name.startsWith("update-") }?.forEach { it.delete() }
            ready
        } finally {
            temp.delete()
        }
    }

    @Suppress("DEPRECATION")
    private fun verifyFile(context: Context, file: File, entry: AndroidUpdate): Boolean = runCatching {
        if (file.length() != entry.size) return false
        val digest = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { stream ->
            val buffer = ByteArray(64 * 1024)
            while (true) {
                val count = stream.read(buffer)
                if (count < 0) break
                digest.update(buffer, 0, count)
            }
        }
        if (digest.digest().joinToString("") { "%02x".format(it) } != entry.sha256) return false
        val pm = context.packageManager
        val flag = if (Build.VERSION.SDK_INT >= 28) PackageManager.GET_SIGNING_CERTIFICATES else PackageManager.GET_SIGNATURES
        val installed = pm.getPackageInfo(context.packageName, flag)
        val incoming = pm.getPackageArchiveInfo(file.absolutePath, flag) ?: return false
        fun signers(info: PackageInfo): Set<String> = (if (Build.VERSION.SDK_INT >= 28) info.signingInfo?.apkContentsSigners else info.signatures)
            .orEmpty().map { it.toCharsString() }.toSet()
        val version = if (Build.VERSION.SDK_INT >= 28) incoming.longVersionCode else incoming.versionCode.toLong()
        val signer = signers(installed)
        incoming.packageName == installed.packageName && version == entry.versionCode.toLong() &&
            signer.isNotEmpty() && signer == signers(incoming)
    }.getOrDefault(false)
}

internal class AppUpdateGate(private val activity: BaseActivity, private val onClear: () -> Unit) {
    private var dialog: AlertDialog? = null
    private var active = false
    private var checking = false
    private var awaitingPermission: File? = null

    fun run(quiet: Boolean = false): Boolean {
        if (activity.isFinishing || activity.isDestroyed) return true
        val readyAfterPermission = awaitingPermission
        if (readyAfterPermission != null) {
            awaitingPermission = null
            if (Build.VERSION.SDK_INT >= 26 && activity.packageManager.canRequestPackageInstalls()) {
                runCatching { openInstaller(readyAfterPermission) }.onFailure {
                    dialog?.setMessage(activity.getString(R.string.update_failed))
                }
            }
        }
        if (active || checking) return true
        val cached = AndroidUpdates.pending(activity)
        if (cached != null) showRequired(cached)
        if (!AndroidUpdates.needsCheck(activity)) return cached != null
        checking = true
        if (cached == null && !quiet) {
            dialog = redesignAlertDialog(activity).setMessage(R.string.update_checking)
                .setCancelable(false).show()
        }
        activity.lifecycleScope.launch {
            try {
                val result = AndroidUpdates.refresh(activity.applicationContext)
                if (activity.isFinishing || activity.isDestroyed) return@launch
                if (cached == null) {
                    dialog?.dismiss()
                    dialog = null
                    if (activity.lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) {
                        if (result != null) showRequired(result)
                        else if (!quiet) onClear()
                    }
                }
            } finally {
                checking = false
            }
        }
        return true
    }

    private fun showRequired(entry: AndroidUpdate) {
        active = true
        val prompt = redesignAlertDialog(activity).setTitle(R.string.update_required_title)
            .setMessage(activity.getString(R.string.update_required_body, entry.version))
            .setPositiveButton(R.string.update_download, null).setCancelable(false).create()
        dialog = prompt
        prompt.setCanceledOnTouchOutside(false)
        prompt.show()
        val button = prompt.getButton(AlertDialog.BUTTON_POSITIVE)
        button.setOnClickListener {
            button.isEnabled = false
            prompt.setMessage(activity.getString(R.string.update_downloading))
            activity.lifecycleScope.launch {
                try {
                    val apk = AndroidUpdates.apk(activity.applicationContext, AndroidUpdates.pending(activity) ?: entry)
                    if (!activity.lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) {
                        prompt.setMessage(activity.getString(R.string.update_ready))
                        return@launch
                    }
                    if (Build.VERSION.SDK_INT >= 26 && !activity.packageManager.canRequestPackageInstalls()) {
                        prompt.setMessage(activity.getString(R.string.update_install_permission))
                        awaitingPermission = apk
                        activity.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${activity.packageName}")))
                    } else {
                        openInstaller(apk)
                    }
                } catch (cancel: CancellationException) {
                    throw cancel
                } catch (_: Exception) {
                    prompt.setMessage(activity.getString(R.string.update_failed))
                } finally {
                    button.isEnabled = true
                }
            }
        }
    }

    private fun openInstaller(apk: File) {
        val uri = FileProvider.getUriForFile(activity, "${activity.packageName}.provider", apk)
        activity.startActivity(Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        })
        dialog?.setMessage(activity.getString(R.string.update_ready))
    }

    fun destroy() { dialog?.dismiss(); dialog = null }
}
