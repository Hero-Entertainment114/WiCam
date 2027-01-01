package com.plamezz.wicam

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import android.widget.ProgressBar
import android.widget.Toast
import androidx.core.content.FileProvider
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.concurrent.thread

/** Checks GitHub Releases, downloads the APK, verifies SHA-256, then opens Android's installer. */
class Updater(private val activity: Activity) {
    @Volatile private var busy = false

    fun check(manual: Boolean) {
        if (busy) return
        busy = true
        thread {
            try {
                val release = JSONObject(readText("https://api.github.com/repos/${BuildConfig.UPDATE_REPO}/releases/latest"))
                val tag = release.getString("tag_name")
                val assets = release.getJSONArray("assets")
                val urls = (0 until assets.length()).map { assets.getJSONObject(it) }
                    .associate { it.getString("name") to it.getString("browser_download_url") }
                val apk = urls["WiCam.apk"]
                val sums = urls["SHA256SUMS.txt"]
                val buildInfoUrl = urls["build-info.json"]
                val latestBuildCode = buildInfoUrl?.let { url ->
                    runCatching {
                        JSONObject(readText(url)).optInt("version_code", 0)
                    }.getOrDefault(0)
                } ?: 0
                val isUpdate = if (latestBuildCode > 0) {
                    latestBuildCode > BuildConfig.VERSION_CODE
                } else {
                    isNewer(tag, BuildConfig.VERSION_NAME)
                }
                if (apk != null && sums != null && isUpdate) {
                    ui {
                        AlertDialog.Builder(activity)
                            .setTitle(UiText.get(activity, "update_available_title").replace("{version}", tag))
                            .setMessage(release.optString("body").take(600).ifBlank { UiText.get(activity, "update_available_message") })
                            .setPositiveButton(UiText.get(activity, "update_install")) { _, _ -> install(apk, sums) }
                            .setNegativeButton(UiText.get(activity, "update_later"), null)
                            .show()
                    }
                } else if (manual) toast(UiText.get(activity, "update_latest"))
            } catch (error: Exception) {
                if (manual) toast(UiText.get(activity, "update_check_failed").replace("{reason}", error.localizedMessage ?: error.javaClass.simpleName))
            } finally {
                busy = false
            }
        }
    }

    /** Set while the person is away granting the install permission. */
    private var pending: Pair<String, String>? = null

    fun resumePending() {
        val (apk, sums) = pending ?: return
        if (!activity.packageManager.canRequestPackageInstalls()) return
        pending = null
        install(apk, sums)
    }

    private fun install(apkUrl: String, sumsUrl: String) {
        if (!activity.packageManager.canRequestPackageInstalls()) {
            pending = apkUrl to sumsUrl
            toast(UiText.get(activity, "update_install_permission"))
            activity.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${activity.packageName}")))
            return
        }
        busy = true
        val bar = ProgressBar(activity, null, android.R.attr.progressBarStyleHorizontal).apply { max = 100 }
        val cancelled = AtomicBoolean(false)
        val dialog = AlertDialog.Builder(activity)
            .setTitle(UiText.get(activity, "update_downloading"))
            .setMessage(UiText.get(activity, "update_connecting"))
            .setView(bar)
            .setCancelable(false)
            .setNegativeButton(UiText.get(activity, "update_cancel")) { _, _ -> cancelled.set(true) }
            .show()
        thread {
            try {
                val expected = readText(sumsUrl)
                    .lineSequence().first { it.trim().endsWith("WiCam.apk") }.trim().substringBefore(' ').lowercase()
                val folder = File(activity.cacheDir, "updates").apply { mkdirs() }
                val file = File(folder, "WiCam.apk")
                if (!file.exists() || sha256(file) != expected) {
                    // Named after the expected hash, so only the same release is ever resumed.
                    val part = File(folder, "${expected.take(16)}.part")
                    folder.listFiles()?.filter { it != part }?.forEach { it.delete() }
                    val have = part.length()
                    val connection = open(apkUrl)
                    if (have > 0) connection.setRequestProperty("Range", "bytes=$have-")
                    val resumed = connection.responseCode == 206
                    if (connection.responseCode == 416) part.delete() // next attempt starts over
                    var done = if (resumed) have else 0L
                    val total = done + connection.contentLengthLong
                    var shown = 0L
                    try {
                        connection.inputStream.use { input ->
                            FileOutputStream(part, resumed).use { output ->
                                val buffer = ByteArray(128 * 1024)
                                while (!cancelled.get()) {
                                    val count = input.read(buffer)
                                    if (count < 0) break
                                    output.write(buffer, 0, count)
                                    done += count
                                    val now = System.currentTimeMillis()
                                    if (now - shown > 300 && total > 0) {
                                        shown = now
                                        val percent = (done * 100 / total).toInt()
                                        val text = "%d%% · %.1f / %.1f MB".format(percent, done / 1e6, total / 1e6)
                                        ui { bar.progress = percent; dialog.setMessage(text) }
                                    }
                                }
                            }
                        }
                    } finally {
                        connection.disconnect()
                    }
                    if (cancelled.get()) return@thread
                    if (sha256(part) != expected) {
                        if (total > 0 && part.length() >= total) part.delete()
                        error("Tải chưa đủ hoặc sai mã SHA-256. Thử lại để tải tiếp.")
                    }
                    check(part.renameTo(file)) { "Không lưu được tệp" }
                }
                val uri = FileProvider.getUriForFile(activity, "${activity.packageName}.files", file)
                ui {
                    activity.startActivity(Intent(Intent.ACTION_VIEW)
                        .setDataAndType(uri, "application/vnd.android.package-archive")
                        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
                }
            } catch (error: Exception) {
                toast(UiText.get(activity, "update_failed").replace("{reason}", error.localizedMessage ?: error.javaClass.simpleName))
            } finally {
                busy = false
                ui { dialog.dismiss() }
            }
        }
    }

    private fun sha256(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buffer = ByteArray(128 * 1024)
            while (true) {
                val count = input.read(buffer)
                if (count < 0) break
                digest.update(buffer, 0, count)
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

    private fun open(url: String): HttpURLConnection =
        (URL(url).openConnection() as HttpURLConnection).apply {
            connectTimeout = 8000
            readTimeout = 20000
            setRequestProperty("User-Agent", "WiCam-Android")
            setRequestProperty("Cache-Control", "no-cache")
        }

    private fun readText(url: String): String {
        val connection = open(url)
        return try {
            connection.inputStream.bufferedReader().use { it.readText() }
        } finally {
            connection.disconnect()
        }
    }

    private fun isNewer(tag: String, current: String): Boolean {
        fun parse(value: String): List<Int>? = Regex("[vV]?(\\d+)\\.(\\d+)\\.(\\d+)")
            .matchEntire(value.trim())?.groupValues?.drop(1)?.map { it.toIntOrNull() ?: return null }
        val latest = parse(tag) ?: return false
        val installed = parse(current) ?: return false
        for (index in 0..2) {
            if (latest[index] != installed[index]) return latest[index] > installed[index]
        }
        return false
    }

    private fun ui(block: () -> Unit) = activity.runOnUiThread {
        if (!activity.isFinishing && !activity.isDestroyed) block()
    }

    private fun toast(message: String) = ui { Toast.makeText(activity, message, Toast.LENGTH_LONG).show() }
}
