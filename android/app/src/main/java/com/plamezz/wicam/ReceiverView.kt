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
        orientation = VERTICAL
        setBackgroundColor(0xFF0B0F14.toInt())
        setPadding(dp(14), dp(12), dp(14), dp(14))
        val top = LinearLayout(activity).apply {
            orientation = VERTICAL
            background = rounded(0xFF151C26.toInt(), 20)
            setPadding(dp(16), dp(15), dp(16), dp(15))
        }
        top.addView(TextView(activity).apply {
            text = t("receiver_title"); textSize = 18f; setTextColor(0xFFF2F5F8.toInt())
            setTypeface(typeface, android.graphics.Typeface.BOLD)
        })
        address = field(t("receiver_address"), InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI, top)
        val topActions = LinearLayout(activity).apply { orientation = HORIZONTAL }
        topActions.addView(styledButton(t("receiver_search")) { find() }, LayoutParams(0, dp(54), 1f).apply { rightMargin = dp(5) })
        topActions.addView(styledButton(t("receiver_connect")) { if (connection == null) connect() else stop() }, LayoutParams(0, dp(54), 1f).apply { leftMargin = dp(5) })
        top.addView(topActions, LayoutParams(-1, -2).apply { topMargin = dp(8) })
        pin = field(t("receiver_pin"), InputType.TYPE_CLASS_NUMBER, top)
        top.addView(styledButton(t("receiver_switch")) {
            peer?.let { onSwap(it) } ?: run { status.text = t("receiver_idle") }
        }, LayoutParams(-1, dp(54)).apply { topMargin = dp(8) })
        addView(top, LayoutParams(-1, -2))

        status = TextView(activity).apply {
            text = t("receiver_idle"); textSize = 12f; setTextColor(0xFF69E3BF.toInt())
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(4), dp(10), dp(4), dp(10))
        }
        addView(status, LayoutParams(-1, -2))
        val preview = LinearLayout(activity).apply {
            orientation = VERTICAL
            background = rounded(0xFF151C26.toInt(), 20)
            setPadding(dp(8), dp(8), dp(8), dp(8))
        }
        image = ImageView(activity).apply {
            setBackground(rounded(0xFF05080C.toInt(), 14))
            scaleType = ImageView.ScaleType.FIT_CENTER
            clipToOutline = true
        }
        preview.addView(image, LayoutParams(-1, 0, 1f))
        addView(preview, LayoutParams(-1, 0, 1f))
    }

    private fun t(key: String): String = UiText.get(activity, key)
    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()
    private fun rounded(color: Int, radius: Int) = android.graphics.drawable.GradientDrawable().apply {
        setColor(color); cornerRadius = dp(radius).toFloat()
    }
    private fun styledButton(textValue: String, action: () -> Unit) = Button(activity).apply {
        text = textValue; isAllCaps = false; textSize = 14f; setTextColor(0xFFF2F5F8.toInt())
        minHeight = dp(54); minimumHeight = dp(54)
        setPadding(dp(14), dp(12), dp(14), dp(12))
        background = rounded(0xFF222C3A.toInt(), 14); stateListAnimator = null
        setOnClickListener { action() }
    }
    private fun field(hintText: String, type: Int, parent: LinearLayout) = EditText(activity).apply {
        hint = hintText; inputType = type; setSingleLine()
        textSize = 14f; setPadding(dp(13), dp(12), dp(13), dp(12))
        setTextColor(0xFFF2F5F8.toInt()); setHintTextColor(0xFF93A3B8.toInt())
        background = rounded(0xFF222C3A.toInt(), 12)
        parent.addView(this, LayoutParams(-1, dp(54)).apply { topMargin = dp(8) })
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
        status.text = t("receiver_finding")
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
                        activity.runOnUiThread { address.setText(host); status.text = t("receiver_found").replace("{name}", name) }
                        break
                    }
                }
            } catch (_: Exception) {
                show(id, t("receiver_not_found"))
            }
        }
    }

    private fun connect() {
        val host = address.text.toString().trim().removePrefix("https://").substringBefore('/').substringBefore(':')
        val code = pin.text.toString().trim()
        if (!host.matches(Regex("[A-Za-z0-9.-]+")) || code.length != 6) {
            status.text = t("receiver_bad_input")
            return
        }
        val id = ++session
        status.text = t("receiver_verifying")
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
                if (challengeResponse.responseCode != 200) throw IllegalStateException(t("sender_no_challenge"))
                val challengeJson = JSONObject(challengeResponse.inputStream.bufferedReader().use { it.readText() })
                val optionsJson = challengeJson.optJSONArray("options") ?: throw IllegalStateException(t("challenge_options_missing"))
                val options = (0 until optionsJson.length()).map { optionsJson.getString(it) }
                if (options != expected.options) {
                    throw SecurityException(t("challenge_tls_mismatch"))
                }
                activity.runOnUiThread {
                    if (id != session) return@runOnUiThread
                    showChallengeStep(host, code, nonce, options, 0, id)
                }
            } catch (error: Exception) {
                show(id, t("challenge_verify_error").replace("{reason}", error.localizedMessage ?: "connection error"))
            }
        }
    }

    private fun showChallengeStep(host: String, code: String, nonce: String, options: List<String>, index: Int, id: Int) {
        if (id != session) return
        if (index >= options.size) {
            invalidateChallenge(host, nonce)
            show(id, t("challenge_none"))
            return
        }
        val candidate = options[index]
        activity.runOnUiThread {
            if (id != session) return@runOnUiThread
            val dialog = AlertDialog.Builder(activity)
                .setTitle(t("challenge_title").replace("{step}", (index + 1).toString()))
                .setMessage(t("challenge_body") + "\n\n$candidate")
                .setPositiveButton(t("challenge_match")) { _, _ -> verifyChallengeAndPair(host, code, nonce, index, id) }
                .setNegativeButton(if (index == 3) t("challenge_finish") else t("challenge_next")) { _, _ ->
                    showChallengeStep(host, code, nonce, options, index + 1, id)
                }
                .setNeutralButton(t("challenge_cancel")) { _, _ ->
                    invalidateChallenge(host, nonce)
                    show(id, t("challenge_cancelled"))
                }
                .create()
            dialog.setOnCancelListener {
                if (id == session) {
                    invalidateChallenge(host, nonce)
                    show(id, t("challenge_cancelled"))
                }
            }
            dialog.show()
        }
    }

    private fun invalidateChallenge(host: String, nonce: String) {
        thread {
            try {
                val request = open("https://$host:8765/challenge/verify?nonce=$nonce&choice=-1")
                try {
                    // Read the response before disconnecting so the server consumes the
                    // one-shot cancellation request instead of dropping it mid-flight.
                    request.responseCode
                } finally {
                    request.disconnect()
                }
            } catch (_: Exception) { /* The short-lived challenge expires automatically if offline. */ }
        }
    }

    private fun verifyChallengeAndPair(host: String, code: String, nonce: String, choice: Int, id: Int) {
        status.text = t("receiver_verifying")
        thread {
            try {
                val verify = open("https://$host:8765/challenge/verify?nonce=$nonce&choice=$choice")
                if (verify.responseCode != 200) throw SecurityException(t("challenge_tls_mismatch"))
                pair(host, code, nonce, id)
            } catch (error: Exception) {
                show(id, t("challenge_verify_error").replace("{reason}", error.localizedMessage ?: "try again"))
            }
        }
    }

    private fun pair(host: String, code: String, nonce: String, id: Int) {
        status.text = t("receiver_connecting")
        thread {
            try {
                val pair = open("https://$host:8765/pair?code=$code&nonce=$nonce")
                if (pair.responseCode != 200) {
                    show(id, t("challenge_pin_invalid"))
                    return@thread
                }
                val video = JSONObject(pair.inputStream.bufferedReader().use { it.readText() }).getString("video_url")
                require(video.startsWith("https://$host:8765/"))
                activity.runOnUiThread {
                    if (id == session) start(Peer("https://$host:8765", video.substringAfter("token="), checkNotNull(tls)), id)
                }
            } catch (_: Exception) {
                show(id, t("receiver_connection_error"))
            }
        }
    }

    /** Connect to a device that just handed the sending role to us: no new PIN needed. */
    fun attach(offer: Swap.Offer) {
        stop()
        val id = ++session
        status.text = t("receiver_switching")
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
                show(id, t("receiver_switch_error"))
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
                        show(id, t("receiver_session_expired"))
                        break
                    }
                    show(id, t("receiver_live"))
                    DataInputStream(BufferedInputStream(stream.inputStream)).use { read(it, id) }
                } catch (_: Exception) {
                    show(id, t("receiver_reconnecting"))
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

    fun isConnected(): Boolean = peer != null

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
        status.text = t("receiver_disconnected")
    }
}
