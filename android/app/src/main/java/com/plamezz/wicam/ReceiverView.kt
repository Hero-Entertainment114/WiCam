package com.plamezz.wicam

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.Bundle
import android.text.InputType
import android.view.Gravity
import android.view.WindowManager
import android.widget.Button
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import android.app.Activity
import android.app.AlertDialog
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket
import org.json.JSONObject
import java.io.BufferedInputStream
import java.io.ByteArrayOutputStream
import java.io.DataInputStream
import java.io.InputStream
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.NetworkInterface
import java.net.Proxy
import java.net.URL
import kotlin.concurrent.thread

/** Shows video sent by another WiCam device (phone or computer) on the same network. */
class ReceiverView(private val activity: Activity) : LinearLayout(activity) {
    private lateinit var address: EditText
    private lateinit var pin: EditText
    private lateinit var status: TextView
    private lateinit var image: ImageView
    @Volatile private var session = 0
    @Volatile private var connection: HttpURLConnection? = null
    @Volatile private var audioConnection: HttpURLConnection? = null
    @Volatile private var tls: SSLContext? = null

    init {
        val root = this
        orientation = VERTICAL
        setBackgroundColor(0xFF0B0F14.toInt())
        fun field(hintText: String, type: Int) = EditText(activity).apply {
            hint = hintText; inputType = type; setSingleLine()
            setTextColor(0xFFF2F5F8.toInt()); setHintTextColor(0xFF93A3B8.toInt())
            root.addView(this)
        }
        fun button(label: String, action: () -> Unit) = Button(activity).apply {
            text = label; isAllCaps = false
            setOnClickListener { action() }
            root.addView(this)
        }
        address = field("Địa chỉ máy phát, ví dụ 192.168.1.5", InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI)
        button("Tự tìm máy phát") { find() }
        pin = field("PIN 6 số", InputType.TYPE_CLASS_NUMBER)
        button("Kết nối / Ngắt") { if (connection == null) connect() else stop() }
        status = TextView(activity).apply {
            setTextColor(0xFF6EE7C0.toInt()); gravity = Gravity.CENTER
            root.addView(this)
        }
        image = ImageView(activity).apply { setBackgroundColor(0xFF000000.toInt()) }
        root.addView(image, LayoutParams(-1, 0, 1f))
    }

    private fun show(id: Int, message: String) = activity.runOnUiThread { if (id == session) status.text = message }

    private fun open(url: String) = (URL(url).openConnection(Proxy.NO_PROXY) as HttpsURLConnection).apply {
        sslSocketFactory = checkNotNull(tls).socketFactory
        // The exact certificate is pinned, so the host name carries no extra information.
        setHostnameVerifier { _, _ -> true }
        connectTimeout = 5000
        readTimeout = 8000
    }

    private fun find() {
        val id = session
        status.text = "Đang tìm..."
        thread {
            try {
                DatagramSocket().use { socket ->
                    socket.broadcast = true
                    socket.soTimeout = 2500
                    val request = "WICAM_DISCOVER_V1".toByteArray()
                    val targets = mutableListOf(InetAddress.getByName("255.255.255.255"))
                    NetworkInterface.getNetworkInterfaces().toList().filter { it.isUp && !it.isLoopback }
                        .forEach { nic -> nic.interfaceAddresses.mapNotNullTo(targets) { it.broadcast } }
                    targets.forEach {
                        try { socket.send(DatagramPacket(request, request.size, it, 8766)) } catch (_: Exception) {}
                    }
                    val own = NetworkInterface.getNetworkInterfaces().toList()
                        .flatMap { it.inetAddresses.toList() }.mapNotNull { it.hostAddress }.toSet()
                    while (true) {
                        val packet = DatagramPacket(ByteArray(1024), 1024)
                        socket.receive(packet)
                        val host = packet.address.hostAddress ?: continue
                        if (host in own) continue
                        val name = JSONObject(String(packet.data, 0, packet.length)).optString("name", host)
                        activity.runOnUiThread { address.setText(host); status.text = "Đã thấy $name. Nhập PIN." }
                        break
                    }
                }
            } catch (_: Exception) {
                show(id, "Không tìm thấy. Hãy nhập địa chỉ IP thủ công.")
            }
        }
    }

    private fun connect() {
        val host = address.text.toString().trim().removePrefix("https://").substringBefore('/').substringBefore(':')
        val code = pin.text.toString().trim()
        if (!host.matches(Regex("[A-Za-z0-9.-]+")) || code.length != 6) {
            status.text = "Nhập địa chỉ hợp lệ và PIN 6 số."
            return
        }
        val id = ++session
        status.text = "Đang xác minh máy phát..."
        thread {
            try {
                var der: ByteArray? = null
                java.net.Socket().use { raw ->
                    raw.connect(java.net.InetSocketAddress(host, 8765), 5000)
                    raw.soTimeout = 5000
                    (Tls.client(null) { der = it }.socketFactory.createSocket(raw, host, 8765, true) as SSLSocket)
                        .use { it.startHandshake() }
                }
                val certificate = checkNotNull(der)
                activity.runOnUiThread {
                    if (id != session) return@runOnUiThread
                    AlertDialog.Builder(activity)
                        .setTitle("Xác minh mã bảo mật")
                        .setMessage(Tls.codeFor(certificate) + "\n\nMã này có giống hệt mã trên máy đang gửi không?")
                        .setPositiveButton("Giống") { _, _ -> tls = Tls.client(certificate); pair(host, code, id) }
                        .setNegativeButton("Không") { _, _ -> status.text = "Đã hủy." }
                        .show()
                }
            } catch (_: Exception) {
                show(id, "Không kết nối được. Kiểm tra cùng Wi-Fi và địa chỉ.")
            }
        }
    }

    private fun pair(host: String, code: String, id: Int) {
        status.text = "Đang ghép đôi..."
        thread {
            try {
                val pair = open("https://$host:8765/pair?code=$code")
                if (pair.responseCode != 200) {
                    show(id, "PIN sai, hết hạn hoặc đang tạm khóa.")
                    return@thread
                }
                val video = JSONObject(pair.inputStream.bufferedReader().use { it.readText() }).getString("video_url")
                require(video.startsWith("https://$host:8765/"))
                thread { playAudio(video.replace("/video?", "/audio?"), id) }
                while (id == session) {
                    try {
                        val stream = open(video)
                        connection = stream
                        if (stream.responseCode == 401) {
                            show(id, "Phiên đã hết hạn. Ghép đôi lại.")
                            break
                        }
                        show(id, "Đang nhận từ $host")
                        DataInputStream(BufferedInputStream(stream.inputStream)).use { read(it, id) }
                    } catch (_: Exception) {
                        show(id, "Mất kết nối, đang thử lại...")
                    }
                    if (id == session) Thread.sleep(1500)
                }
            } catch (_: Exception) {
                show(id, "Không kết nối được. Kiểm tra cùng Wi-Fi và địa chỉ.")
            }
            if (id == session) connection = null
        }
    }

    private fun line(input: InputStream): String {
        val buffer = ByteArrayOutputStream()
        while (true) {
            val value = input.read()
            if (value < 0) throw java.io.EOFException()
            if (value == '\n'.code) return buffer.toString("US-ASCII").trim()
            if (buffer.size() > 4096) throw java.io.IOException("header too long")
            buffer.write(value)
        }
    }

    private fun read(input: DataInputStream, id: Int) {
        // Only one frame waits for the UI thread, so a slow phone drops frames instead of piling up.
        val pending = java.util.concurrent.atomic.AtomicBoolean(false)
        while (id == session) {
            var length = 0
            while (true) {
                val header = line(input)
                if (header.startsWith("Content-Length:", true)) length = header.substringAfter(':').trim().toInt()
                if (header.isEmpty() && length > 0) break
            }
            require(length <= 16 * 1024 * 1024)
            val jpeg = ByteArray(length)
            input.readFully(jpeg)
            if (!pending.compareAndSet(false, true)) continue
            val bitmap: Bitmap? = BitmapFactory.decodeByteArray(jpeg, 0, length)
            activity.runOnUiThread {
                if (id == session && bitmap != null) image.setImageBitmap(bitmap)
                pending.set(false)
            }
        }
    }

    /** PCM from the sender; retries while the sender's microphone is off. */
    private fun playAudio(url: String, id: Int) {
        while (id == session) {
            var track: AudioTrack? = null
            try {
                val stream = open(url)
                audioConnection = stream
                if (stream.responseCode == 200) {
                    val rate = stream.getHeaderField("X-WiCam-Audio-Format")
                        ?.substringAfter("rate=")?.substringBefore(';')?.toIntOrNull() ?: 48000
                    val minimum = AudioTrack.getMinBufferSize(rate, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT)
                    track = AudioTrack.Builder()
                        .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).build())
                        .setAudioFormat(AudioFormat.Builder().setSampleRate(rate)
                            .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                            .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build())
                        .setBufferSizeInBytes(maxOf(minimum, rate / 5))
                        .build()
                    track.play()
                    val buffer = ByteArray(rate / 25)
                    DataInputStream(stream.inputStream).use { input ->
                        while (id == session) {
                            input.readFully(buffer)
                            track.write(buffer, 0, buffer.size)
                        }
                    }
                }
            } catch (_: Exception) {
                // Retried below; video is unaffected.
            } finally {
                track?.release()
            }
            if (id == session) Thread.sleep(2000)
        }
    }

    fun stop() {
        if (connection == null && audioConnection == null) {
            session++
            return
        }
        session++
        val old = listOfNotNull(connection, audioConnection)
        connection = null
        audioConnection = null
        // Closing a socket is network work: keep it off the UI thread.
        thread { old.forEach { it.disconnect() } }
        status.text = "Đã ngắt."
    }
}
