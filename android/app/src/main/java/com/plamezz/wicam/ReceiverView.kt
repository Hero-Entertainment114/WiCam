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
import java.security.SecureRandom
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

    /** The device we are receiving from. */
    class Peer(val base: String, val token: String, val tls: SSLContext)
    var onSwap: (Peer) -> Unit = {}
    @Volatile private var peer: Peer? = null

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
        button("⇄ Đảo chiều (chuyển sang gửi)") {
            peer?.let { onSwap(it) } ?: run { status.text = "Hãy kết nối trước." }
        }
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
        status.text = "Đang tạo mã xác minh phiên..."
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
                val context = Tls.client(certificate)
                tls = context
                val nonceBytes = ByteArray(16).also { SecureRandom().nextBytes(it) }
                val nonce = nonceBytes.joinToString("") { "%02x".format(it.toInt() and 0xFF) }
                val expected = Tls.sessionChallenge(certificate, nonce)
                val challengeResponse = open("https://$host:8765/challenge?nonce=$nonce")
                if (challengeResponse.responseCode != 200) throw IllegalStateException("Máy gửi không tạo được mã phiên.")
                val challengeJson = JSONObject(challengeResponse.inputStream.bufferedReader().use { it.readText() })
                val optionsJson = challengeJson.optJSONArray("options") ?: throw IllegalStateException("Thiếu bốn mã xác minh.")
                val options = (0 until optionsJson.length()).map { optionsJson.getString(it) }
                if (options != expected.options) {
                    throw SecurityException("Bốn mã phiên không trùng với chứng chỉ TLS. Hãy dừng kết nối.")
                }
                activity.runOnUiThread {
                    if (id != session) return@runOnUiThread
                    val selected = intArrayOf(-1)
                    AlertDialog.Builder(activity)
                        .setTitle("Chọn mã khác biệt")
                        .setMessage("Trên WiCam đang gửi, một mã được đánh dấu ◆. Đối chiếu bốn mã, sau đó chọn mã được đánh dấu ở bên kia. Nếu danh sách không trùng, hãy hủy.")
                        .setSingleChoiceItems(options.toTypedArray(), -1) { _, which -> selected[0] = which }
                        .setPositiveButton("Xác minh") { _, _ ->
                            if (selected[0] !in 0..3) {
                                show(id, "Chưa chọn mã. Kết nối đã hủy.")
                            } else {
                                verifyChallengeAndPair(host, code, nonce, selected[0], id)
                            }
                        }
                        .setNegativeButton("Hủy") { _, _ -> show(id, "Đã hủy xác minh.") }
                        .show()
                }
            } catch (error: Exception) {
                show(id, "Xác minh thất bại: ${error.localizedMessage ?: "lỗi kết nối"}")
            }
        }
    }

    private fun verifyChallengeAndPair(host: String, code: String, nonce: String, choice: Int, id: Int) {
        status.text = "Đang xác minh mã phiên..."
        thread {
            try {
                val verify = open("https://$host:8765/challenge/verify?nonce=$nonce&choice=$choice")
                if (verify.responseCode != 200) throw SecurityException("Mã đã chọn không trùng mã được đánh dấu trên thiết bị gửi.")
                pair(host, code, nonce, id)
            } catch (error: Exception) {
                show(id, "Không xác minh được: ${error.localizedMessage ?: "hãy thử lại"}")
            }
        }
    }

    private fun pair(host: String, code: String, nonce: String, id: Int) {
        status.text = "Đang ghép đôi..."
        thread {
            try {
                val pair = open("https://$host:8765/pair?code=$code&nonce=$nonce")
                if (pair.responseCode != 200) {
                    show(id, "PIN sai, hết hạn hoặc đang tạm khóa.")
                    return@thread
                }
                val video = JSONObject(pair.inputStream.bufferedReader().use { it.readText() }).getString("video_url")
                require(video.startsWith("https://$host:8765/"))
                activity.runOnUiThread {
                    if (id == session) start(Peer("https://$host:8765", video.substringAfter("token="), checkNotNull(tls)), id)
                }
            } catch (_: Exception) {
                show(id, "Không kết nối được. Kiểm tra cùng Wi-Fi và địa chỉ.")
            }
        }
    }

    /** Connect to a device that just handed the sending role to us: no new PIN needed. */
    fun attach(offer: Swap.Offer) {
        stop()
        val id = ++session
        status.text = "Đang chuyển sang nhận..."
        val base = "https://${offer.host}:${offer.port}"
        thread {
            try {
                var der: ByteArray? = null
                java.net.Socket().use { raw ->
                    raw.connect(java.net.InetSocketAddress(offer.host, offer.port), 5000)
                    raw.soTimeout = 5000
                    (Tls.client(null) { der = it }.socketFactory.createSocket(raw, offer.host, offer.port, true) as SSLSocket)
                        .use { it.startHandshake() }
                }
                val certificate = checkNotNull(der)
                require(Tls.fingerprint(certificate) == offer.fingerprint)
                val context = Tls.client(certificate)
                activity.runOnUiThread { if (id == session) start(Peer(base, offer.token, context), id) }
            } catch (_: Exception) {
                show(id, "Không chuyển sang nhận được. Hãy ghép đôi lại.")
            }
        }
    }

    private fun start(next: Peer, id: Int) {
        tls = next.tls
        peer = next
        thread { playAudio("${next.base}/audio?token=${next.token}", id) }
        thread { watchSwap(next, id) }
        thread {
            while (id == session) {
                try {
                    val stream = open("${next.base}/video?token=${next.token}")
                    connection = stream
                    if (stream.responseCode == 401) {
                        show(id, "Phiên đã hết hạn. Ghép đôi lại.")
                        break
                    }
                    show(id, "Đang nhận hình")
                    DataInputStream(BufferedInputStream(stream.inputStream)).use { read(it, id) }
                } catch (_: Exception) {
                    show(id, "Mất kết nối, đang thử lại...")
                }
                if (id == session) Thread.sleep(1500)
            }
        }
    }

    /** The sending device can ask to swap roles. */
    private fun watchSwap(next: Peer, id: Int) {
        while (id == session) {
            Thread.sleep(1000)
            try {
                val reply = open("${next.base}/session?token=${next.token}")
                if (JSONObject(reply.inputStream.bufferedReader().use { it.readText() }).optBoolean("swap")) {
                    activity.runOnUiThread { if (id == session) onSwap(next) }
                }
            } catch (_: Exception) {}
        }
    }

    /** A failed swap goes back to receiving in the same session. */
    fun resume(previous: Peer) {
        stop()
        start(previous, ++session)
    }

    /** Tell the old sender that this phone sends now. Call off the UI thread. */
    fun handOver(to: Peer, ownToken: String): Boolean = try {
        val connection = URL("${to.base}/switch?token=${to.token}&peer=$ownToken&port=8765&fp=${Tls.ownFingerprint}" +
            if (to.base.startsWith("https://127.0.0.1:")) "&host=127.0.0.1" else "")
            .openConnection(Proxy.NO_PROXY) as HttpsURLConnection
        connection.sslSocketFactory = to.tls.socketFactory
        connection.setHostnameVerifier { _, _ -> true }
        connection.connectTimeout = 5000
        connection.readTimeout = 5000
        connection.responseCode == 200
    } catch (_: Exception) {
        false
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

    private var paused: Peer? = null

    /** Leaving the app stops playback but keeps the session for when it returns. */
    fun pause() {
        val current = peer
        stop()
        paused = current
    }

    fun unpause() {
        paused?.let { resume(it) }
    }

    fun stop() {
        paused = null
        peer = null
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
