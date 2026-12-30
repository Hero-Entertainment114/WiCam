package com.plamezz.wicam

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import android.widget.Toast
import androidx.core.content.FileProvider
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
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

    private fun install(apkUrl: String, sumsUrl: String) {
        if (!activity.packageManager.canRequestPackageInstalls()) {
            toast("Hãy cho phép WiCam cài ứng dụng, rồi kiểm tra cập nhật lại.")
            activity.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${activity.packageName}")))
            return
        }
        toast("Đang tải bản cập nhật...")
        busy = true
        thread {
            try {
                val expected = open(sumsUrl).inputStream.bufferedReader().use { it.readText() }
                    .lineSequence().first { it.trim().endsWith("WiCam.apk") }.trim().substringBefore(' ')
                val file = File(File(activity.cacheDir, "updates").apply { mkdirs() }, "WiCam.apk")
                val digest = MessageDigest.getInstance("SHA-256")
                open(apkUrl).inputStream.use { input ->
                    file.outputStream().use { output ->
                        val buffer = ByteArray(64 * 1024)
                        while (true) {
                            val count = input.read(buffer)
                            if (count < 0) break
                            output.write(buffer, 0, count)
                            digest.update(buffer, 0, count)
                        }
                    }
                }
                val actual = digest.digest().joinToString("") { "%02x".format(it) }
                require(actual.equals(expected, ignoreCase = true)) { "Sai mã SHA-256" }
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
            }
        }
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
