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
    private var busy = false

    fun check(manual: Boolean) {
        if (busy) return
        busy = true
        thread {
            try {
                val release = JSONObject(open("https://api.github.com/repos/${BuildConfig.UPDATE_REPO}/releases/latest")
                    .inputStream.bufferedReader().use { it.readText() })
                val tag = release.getString("tag_name")
                val assets = release.getJSONArray("assets")
                val urls = (0 until assets.length()).map { assets.getJSONObject(it) }
                    .associate { it.getString("name") to it.getString("browser_download_url") }
                val apk = urls["WiCam.apk"]
                val sums = urls["SHA256SUMS.txt"]
                if (apk != null && sums != null && isNewer(tag, BuildConfig.VERSION_NAME)) {
                    ui {
                        AlertDialog.Builder(activity)
                            .setTitle("Có bản mới $tag")
                            .setMessage(release.optString("body").take(600))
                            .setPositiveButton("Cập nhật") { _, _ -> install(apk, sums) }
                            .setNegativeButton("Để sau", null)
                            .show()
                    }
                } else if (manual) toast("Bạn đang dùng bản mới nhất.")
            } catch (error: Exception) {
                if (manual) toast("Không kiểm tra được cập nhật: ${error.localizedMessage}")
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
            toast("Hãy cho phép WiCam cài ứng dụng, rồi quay lại.")
            activity.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${activity.packageName}")))
            return
        }
        busy = true
        val bar = ProgressBar(activity, null, android.R.attr.progressBarStyleHorizontal).apply { max = 100 }
        val cancelled = AtomicBoolean(false)
        val dialog = AlertDialog.Builder(activity)
            .setTitle("Đang tải bản cập nhật")
            .setMessage("Đang kết nối...")
            .setView(bar)
            .setCancelable(false)
            .setNegativeButton("Hủy") { _, _ -> cancelled.set(true) }
            .show()
        thread {
            try {
                val expected = open(sumsUrl).inputStream.bufferedReader().use { it.readText() }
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
                toast("Cập nhật thất bại: ${error.localizedMessage}")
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
        }

    private fun isNewer(tag: String, current: String): Boolean {
        fun parse(value: String) = Regex("v?(\\d+)\\.(\\d+)\\.(\\d+)").matchEntire(value)
            ?.groupValues?.drop(1)?.map { it.toInt() }
        val a = parse(tag) ?: return false
        val b = parse(current) ?: return false
        for (i in 0..2) if (a[i] != b[i]) return a[i] > b[i]
        return false
    }

    private fun ui(block: () -> Unit) = activity.runOnUiThread {
        if (!activity.isFinishing && !activity.isDestroyed) block()
    }

    private fun toast(message: String) = ui { Toast.makeText(activity, message, Toast.LENGTH_LONG).show() }
}
