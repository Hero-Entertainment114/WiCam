package com.plamezz.wicam

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.graphics.Rect
import android.graphics.ImageFormat
import android.graphics.YuvImage
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.Build
import android.os.IBinder
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.util.Log
import android.util.Size
import android.view.Surface
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.core.UseCase
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import androidx.lifecycle.LifecycleService
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.Inet4Address
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.ArrayDeque
import java.util.Collections
import java.util.Locale
import java.util.UUID
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicLong
import java.util.concurrent.atomic.AtomicReference
import kotlin.math.max

class StreamingService : LifecycleService() {
    companion object {
        const val ACTION_START = "com.plamezz.wicam.START"
        const val ACTION_STOP = "com.plamezz.wicam.STOP"
        const val EXTRA_FRONT_CAMERA = "front_camera"
        private const val TAG = "WiCamService"
        private const val SERVER_PORT = 8765
        private const val DISCOVERY_PORT = 8766
        private const val NOTIFICATION_ID = 8765
        private const val CHANNEL_ID = "wicam_stream"
        private const val AUDIO_RATE = 16000
        private const val AUDIO_FRAME_BYTES = 640 // 20 ms, mono PCM16 at 16 kHz
        private const val AUDIO_HISTORY_LIMIT = 75 // 1.5 s max; discard stale audio to keep latency bounded
        private const val PAIRING_CODE_TTL_MS = 10 * 60 * 1000L
    }

    inner class LocalBinder : android.os.Binder() {
        fun service(): StreamingService = this@StreamingService
    }

    private val binder = LocalBinder()
    private val mainHandler = Handler(Looper.getMainLooper())
    private val cameraExecutor: ExecutorService = Executors.newSingleThreadExecutor()
    private val latestFrame = AtomicReference<FramePacket?>(null)
    private val frameNumber = AtomicLong(0)
    private val audioNumber = AtomicLong(0)
    private val accessToken = UUID.randomUUID().toString().replace("-", "").take(24)
    private val audioHistory = ArrayDeque<AudioPacket>()
    private val audioHistoryLock = Any()
    private val secureRandom = SecureRandom()
    @Volatile private var pairingCode = newPairingCode()
    @Volatile private var pairingCodeExpiresAt = System.currentTimeMillis() + PAIRING_CODE_TTL_MS
    @Volatile private var pairingCodeUsed = false
    @Volatile private var pairingAttempts = 0
    @Volatile private var pairingLockedUntil = 0L

    @Volatile private var streaming = false
    @Volatile private var micEnabled = false
    @Volatile private var currentIp: String? = null
    @Volatile private var discoveryRunning = false
    @Volatile private var discoverySocket: DatagramSocket? = null
    @Volatile private var audioRecord: AudioRecord? = null
    @Volatile private var audioThread: Thread? = null
    private var cameraProvider: ProcessCameraProvider? = null
    private var previewUseCase: Preview? = null
    private var imageAnalysis: ImageAnalysis? = null
    private var previewSurfaceProvider: Preview.SurfaceProvider? = null
    private var mjpegServer: MjpegServer? = null
    private var useFrontCamera = false
    @Volatile private var targetWidth = 1280
    @Volatile private var targetHeight = 720
    @Volatile private var targetFps = 20
    @Volatile private var jpegQuality = 76
    @Volatile private var targetRotation = Surface.ROTATION_0
    private var cpuWakeLock: PowerManager.WakeLock? = null
    @Volatile private var lastEncodedAt = 0L

    val videoUrl: String
        get() = currentIp?.let { "http://$it:$SERVER_PORT/video?token=$accessToken" } ?: ""
    val audioUrl: String
        get() = currentIp?.let { "http://$it:$SERVER_PORT/audio?token=$accessToken" } ?: ""
    val isMicEnabled: Boolean get() = micEnabled
    val isStreaming: Boolean get() = streaming
    val currentPairingCode: String get() = pairingCode

    private fun newPairingCode(): String = String.format(Locale.US, "%06d", secureRandom.nextInt(1_000_000))

    @Synchronized
    fun renewPairingCode(): String {
        pairingCode = newPairingCode()
        pairingCodeExpiresAt = System.currentTimeMillis() + PAIRING_CODE_TTL_MS
        pairingCodeUsed = false
        pairingAttempts = 0
        pairingLockedUntil = 0L
        return pairingCode
    }

    @Synchronized
    private fun consumePairingCode(candidate: String): Boolean {
        val now = System.currentTimeMillis()
        if (pairingCodeUsed || now > pairingCodeExpiresAt || now < pairingLockedUntil) return false
        val correct = MessageDigest.isEqual(
            pairingCode.toByteArray(Charsets.US_ASCII),
            candidate.toByteArray(Charsets.US_ASCII)
        )
        if (!correct) {
            pairingAttempts++
            if (pairingAttempts >= 5) {
                pairingLockedUntil = now + 30_000L
                pairingAttempts = 0
            }
            return false
        }
        pairingCodeUsed = true
        return true
    }

    override fun onBind(intent: Intent): IBinder {
        super.onBind(intent)
        return binder
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        super.onStartCommand(intent, flags, startId)
        if (intent?.action == ACTION_STOP) {
            stopStreamingNow()
            return START_NOT_STICKY
        }

        useFrontCamera = intent?.getBooleanExtra(EXTRA_FRONT_CAMERA, false) ?: useFrontCamera
        try {
            createNotificationChannel()
            updateForegroundType(hasAudioPermission())
            acquireCpuWakeLock()
            startStreamingInfrastructure()
            startCamera()
            if (hasAudioPermission()) startMicrophone() else micEnabled = false
        } catch (error: Exception) {
            Log.e(TAG, "Không thể khởi động dịch vụ WiCam", error)
            stopStreamingNow()
        }
        // Do not restart camera/microphone from a background process recreation.
        // The user must reopen the app, satisfying Android's while-in-use restrictions.
        return START_NOT_STICKY
    }

    fun setPreviewSurfaceProvider(provider: Preview.SurfaceProvider?) {
        previewSurfaceProvider = provider
        previewUseCase?.setSurfaceProvider(provider)
        if (streaming && cameraProvider != null) bindCamera()
    }

    fun switchCamera() {
        useFrontCamera = !useFrontCamera
        if (streaming) bindCamera()
    }

    fun setTargetRotation(rotation: Int) {
        if (rotation !in Surface.ROTATION_0..Surface.ROTATION_270) return
        if (targetRotation == rotation) return
        targetRotation = rotation
        if (streaming) bindCamera()
    }

    fun setVideoQuality(width: Int, height: Int, fps: Int, quality: Int) {
        if (width <= 0 || height <= 0 || fps !in 5..30) return
        if (targetWidth == width && targetHeight == height && targetFps == fps && jpegQuality == quality) return
        targetWidth = width
        targetHeight = height
        targetFps = fps
        jpegQuality = quality.coerceIn(45, 90)
        lastEncodedAt = 0L
        if (streaming) bindCamera()
    }

    fun stopStreamingNow() {
        stopMicrophone()
        stopInfrastructure()
        latestFrame.set(null)
        try { cameraProvider?.unbindAll() } catch (_: Exception) {}
        previewUseCase = null
        imageAnalysis = null
        try { stopForeground(STOP_FOREGROUND_REMOVE) } catch (_: Exception) {}
        releaseCpuWakeLock()
        // If an Activity is still bound it can restart this same service instance.
        // Once it unbinds, Android can destroy the now-idle service cleanly.
        stopSelf()
    }

    private fun acquireCpuWakeLock() {
        if (cpuWakeLock?.isHeld == true) return
        val powerManager = getSystemService(PowerManager::class.java)
        cpuWakeLock = powerManager.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "WiCam::Streaming").apply {
            setReferenceCounted(false)
            acquire()
        }
    }

    private fun releaseCpuWakeLock() {
        try { if (cpuWakeLock?.isHeld == true) cpuWakeLock?.release() } catch (_: Exception) {}
        cpuWakeLock = null
    }

    fun setMicEnabled(enabled: Boolean): Boolean {
        if (!streaming) {
            if (!enabled) {
                stopMicrophone()
                return true
            }
            return false
        }
        if (enabled) {
            if (!hasAudioPermission()) return false
            return startMicrophone()
        }
        stopMicrophone()
        updateForegroundType(false)
        return true
    }

    private fun publishAudio(bytes: ByteArray) {
        val packet = AudioPacket(audioNumber.incrementAndGet(), bytes)
        synchronized(audioHistoryLock) {
            while (audioHistory.size >= AUDIO_HISTORY_LIMIT) audioHistory.removeFirst()
            audioHistory.addLast(packet)
        }
    }

    private fun nextAudioPacket(afterSequence: Long): AudioPacket? = synchronized(audioHistoryLock) {
        audioHistory.firstOrNull { it.sequence > afterSequence }
    }

    private fun startStreamingInfrastructure() {
        if (!streaming) {
            val server = MjpegServer(
                SERVER_PORT,
                accessToken,
                frameProvider = { latestFrame.get() },
                audioProvider = { afterSequence -> nextAudioPacket(afterSequence) },
                audioSequenceProvider = { audioNumber.get() },
                audioActiveProvider = { micEnabled },
                pairingProvider = { code -> consumePairingCode(code) },
                pairingResultProvider = {
                    val ip = currentIp ?: findLocalIpv4()
                    if (ip == null) null else JSONObject()
                        .put("app", "WiCam")
                        .put("video_url", "http://$ip:$SERVER_PORT/video?token=$accessToken")
                        .put("audio_url", "http://$ip:$SERVER_PORT/audio?token=$accessToken")
                        .toString()
                }
            )
            server.start()
            mjpegServer = server
            streaming = true
        }
        currentIp = findLocalIpv4()
        startDiscoveryResponder()
    }

    private fun startCamera() {
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            Log.w(TAG, "Camera permission missing")
            return
        }
        val future = ProcessCameraProvider.getInstance(this)
        future.addListener({
            try {
                cameraProvider = future.get()
                bindCamera()
            } catch (error: Exception) {
                Log.e(TAG, "Không khởi tạo được CameraX", error)
            }
        }, ContextCompat.getMainExecutor(this))
    }

    private fun bindCamera() {
        val provider = cameraProvider ?: return
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) return
        try {
            provider.unbindAll()
            val analysis = ImageAnalysis.Builder()
                .setTargetRotation(targetRotation)
                .setTargetResolution(Size(targetWidth, targetHeight))
                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                .build()

            analysis.setAnalyzer(cameraExecutor) { image ->
                try {
                    val now = android.os.SystemClock.elapsedRealtime()
                    val frameIntervalMs = 1000L / targetFps.coerceIn(5, 30)
                    if (now - lastEncodedAt >= frameIntervalMs) {
                        lastEncodedAt = now
                        encodeAndPublish(image)
                    }
                } catch (error: Exception) {
                    Log.w(TAG, "Bỏ qua frame camera", error)
                } finally {
                    image.close()
                }
            }
            imageAnalysis = analysis

            val preview = Preview.Builder()
                .setTargetRotation(targetRotation)
                .build()
                .also { it.setSurfaceProvider(previewSurfaceProvider) }
            previewUseCase = preview
            val selector = if (useFrontCamera) CameraSelector.DEFAULT_FRONT_CAMERA else CameraSelector.DEFAULT_BACK_CAMERA
            val useCases = if (previewSurfaceProvider != null) arrayOf<UseCase>(preview, analysis) else arrayOf<UseCase>(analysis)
            provider.bindToLifecycle(this, selector, *useCases)
        } catch (error: Exception) {
            Log.e(TAG, "Không bind được camera", error)
            if (useFrontCamera) {
                useFrontCamera = false
                try {
                    provider.unbindAll()
                    val analysis = imageAnalysis ?: return
                    provider.bindToLifecycle(this, CameraSelector.DEFAULT_BACK_CAMERA, analysis)
                } catch (fallbackError: Exception) {
                    Log.e(TAG, "Không thể chuyển về camera sau", fallbackError)
                }
            }
        }
    }

    private fun encodeAndPublish(image: ImageProxy) {
        val width = image.width
        val height = image.height
        val planes = image.planes
        if (planes.size < 3) return

        val yPlane = planes[0]
        val uPlane = planes[1]
        val vPlane = planes[2]
        val yBuffer = yPlane.buffer
        val uBuffer = uPlane.buffer
        val vBuffer = vPlane.buffer
        val yBase = yBuffer.position()
        val uBase = uBuffer.position()
        val vBase = vBuffer.position()
        val nv21 = ByteArray(width * height * 3 / 2)
        var outputIndex = 0

        for (row in 0 until height) {
            val rowStart = yBase + row * yPlane.rowStride
            for (col in 0 until width) {
                nv21[outputIndex++] = yBuffer.get(rowStart + col * yPlane.pixelStride)
            }
        }
        for (row in 0 until height / 2) {
            val uRowStart = uBase + row * uPlane.rowStride
            val vRowStart = vBase + row * vPlane.rowStride
            for (col in 0 until width / 2) {
                nv21[outputIndex++] = vBuffer.get(vRowStart + col * vPlane.pixelStride)
                nv21[outputIndex++] = uBuffer.get(uRowStart + col * uPlane.pixelStride)
            }
        }

        val jpegBytes = ByteArrayOutputStream()
        YuvImage(nv21, ImageFormat.NV21, width, height, null)
            .compressToJpeg(Rect(0, 0, width, height), jpegQuality, jpegBytes)
        val rawJpeg = jpegBytes.toByteArray()
        val rotation = image.imageInfo.rotationDegrees
        val readyJpeg = if (rotation == 0) rawJpeg else rotateJpeg(rawJpeg, rotation)
        if (readyJpeg.isNotEmpty()) {
            latestFrame.set(FramePacket(frameNumber.incrementAndGet(), readyJpeg))
        }
    }

    private fun rotateJpeg(data: ByteArray, degrees: Int): ByteArray {
        val source = BitmapFactory.decodeByteArray(data, 0, data.size) ?: return data
        var rotated: Bitmap? = null
        try {
            val matrix = Matrix().apply { postRotate(degrees.toFloat()) }
            rotated = Bitmap.createBitmap(source, 0, 0, source.width, source.height, matrix, true)
            val output = ByteArrayOutputStream()
            rotated.compress(Bitmap.CompressFormat.JPEG, jpegQuality, output)
            return output.toByteArray()
        } finally {
            source.recycle()
            if (rotated !== source) rotated?.recycle()
        }
    }

    private fun hasAudioPermission(): Boolean =
        ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

    @Synchronized
    private fun startMicrophone(): Boolean {
        if (!hasAudioPermission() || !streaming) return false
        if (audioRecord != null && micEnabled) return true

        var recorder: AudioRecord? = null
        try {
            updateForegroundType(true)
            val minBuffer = AudioRecord.getMinBufferSize(
                AUDIO_RATE,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT
            )
            if (minBuffer <= 0) throw IllegalStateException("Thiết bị không hỗ trợ ghi âm 16 kHz")

            recorder = AudioRecord(
                MediaRecorder.AudioSource.MIC,
                AUDIO_RATE,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                max(minBuffer, AUDIO_FRAME_BYTES * 4)
            )
            if (recorder.state != AudioRecord.STATE_INITIALIZED) {
                throw IllegalStateException("Không khởi tạo được microphone")
            }
            val activeRecorder = recorder ?: throw IllegalStateException("Không tạo được AudioRecord")
            activeRecorder.startRecording()
            audioRecord = activeRecorder
            micEnabled = true

            val worker = Thread({
                val buffer = ByteArray(AUDIO_FRAME_BYTES)
                try {
                    while (micEnabled && !Thread.currentThread().isInterrupted) {
                        val count = activeRecorder.read(buffer, 0, buffer.size, AudioRecord.READ_BLOCKING)
                        if (count > 0) {
                            // PCM16 samples are 2 bytes. Keep the queue bounded to avoid
                            // unbounded latency if Wi-Fi or the desktop briefly falls behind.
                            val alignedCount = count - (count % 2)
                            if (alignedCount > 0) publishAudio(buffer.copyOf(alignedCount))
                        } else if (count < 0) {
                            throw IllegalStateException("AudioRecord read error: $count")
                        }
                    }
                } catch (error: Exception) {
                    if (micEnabled && !Thread.currentThread().isInterrupted) {
                        Log.e(TAG, "Microphone worker stopped unexpectedly", error)
                    }
                } finally {
                    // A failed recorder must not leave the UI/HTTP endpoint claiming
                    // that audio is still available. Ignore callbacks from an old session.
                    mainHandler.post {
                        if (audioRecord === activeRecorder) {
                            stopMicrophone()
                            try {
                                if (streaming) updateForegroundType(false)
                            } catch (updateError: Exception) {
                                Log.w(TAG, "Không thể cập nhật foreground sau lỗi microphone", updateError)
                            }
                        }
                    }
                }
            }, "WiCam-microphone").apply { isDaemon = true }
            audioThread = worker
            worker.start()
            return true
        } catch (error: Exception) {
            micEnabled = false
            if (audioRecord === recorder) audioRecord = null
            audioThread = null
            try { recorder?.release() } catch (_: Exception) {}
            try {
                if (streaming) updateForegroundType(false)
            } catch (updateError: Exception) {
                Log.w(TAG, "Không thể phục hồi foreground type sau lỗi microphone", updateError)
            }
            Log.e(TAG, "Không bật được microphone", error)
            return false
        }
    }

    @Synchronized
    private fun stopMicrophone() {
        micEnabled = false
        synchronized(audioHistoryLock) { audioHistory.clear() }
        val recorder = audioRecord
        audioRecord = null
        if (recorder != null) {
            try { if (recorder.recordingState == AudioRecord.RECORDSTATE_RECORDING) recorder.stop() } catch (_: Exception) {}
            try { recorder.release() } catch (_: Exception) {}
        }
        audioThread?.interrupt()
        audioThread = null
    }

    private fun updateForegroundType(includeMicrophone: Boolean) {
        val notification = buildNotification(includeMicrophone)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            var types = ServiceInfo.FOREGROUND_SERVICE_TYPE_CAMERA
            if (includeMicrophone && hasAudioPermission()) types = types or ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE
            ServiceCompat.startForeground(this, NOTIFICATION_ID, notification, types)
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val manager = getSystemService(NotificationManager::class.java)
            val channel = NotificationChannel(CHANNEL_ID, "WiCam camera stream", NotificationManager.IMPORTANCE_LOW)
            channel.description = "Thông báo khi WiCam đang phát camera và microphone"
            manager.createNotificationChannel(channel)
        }
    }

    private fun buildNotification(includeMicrophone: Boolean): Notification {
        val stopIntent = Intent(this, StreamingService::class.java).setAction(ACTION_STOP)
        val stopPending = PendingIntent.getService(
            this, 1, stopIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_menu_camera)
            .setContentTitle("WiCam đang phát")
            .setContentText(if (includeMicrophone) "Camera + microphone đang truyền qua Wi-Fi" else "Camera đang truyền qua Wi-Fi")
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .addAction(android.R.drawable.ic_media_pause, "Dừng phát", stopPending)
            .build()
    }

    private fun startDiscoveryResponder() {
        if (discoveryRunning) return
        try {
            val socket = DatagramSocket(null)
            socket.reuseAddress = true
            socket.broadcast = true
            socket.bind(InetSocketAddress(DISCOVERY_PORT))
            discoverySocket = socket
            discoveryRunning = true
            Thread({
                val buffer = ByteArray(256)
                while (discoveryRunning) {
                    try {
                        val packet = DatagramPacket(buffer, buffer.size)
                        socket.receive(packet)
                        val message = String(packet.data, packet.offset, packet.length, Charsets.UTF_8).trim()
                        if (message == "WICAM_DISCOVER_V1") {
                            val ip = findLocalIpv4() ?: currentIp ?: continue
                            currentIp = ip
                            val payload = JSONObject()
                                .put("app", "WiCam")
                                .put("name", "WiCam · ${Build.MODEL}")
                                .put("ip", ip)
                                .put("port", SERVER_PORT)
                                .put("base_url", "http://$ip:$SERVER_PORT")
                                .put("pairing_required", true)
                                .toString()
                                .toByteArray(Charsets.UTF_8)
                            socket.send(DatagramPacket(payload, payload.size, packet.address, packet.port))
                        }
                    } catch (_: java.net.SocketException) {
                        if (discoveryRunning) Log.w(TAG, "Discovery socket closed unexpectedly")
                        break
                    } catch (error: Exception) {
                        if (discoveryRunning) Log.w(TAG, "Discovery error", error)
                    }
                }
            }, "WiCam-discovery").apply { isDaemon = true; start() }
        } catch (error: Exception) {
            Log.w(TAG, "Không bật được tự tìm thiết bị", error)
        }
    }

    private fun findLocalIpv4(): String? {
        return try {
            Collections.list(NetworkInterface.getNetworkInterfaces())
                .filter { it.isUp && !it.isLoopback }
                .sortedByDescending { it.name.startsWith("wlan", ignoreCase = true) }
                .asSequence()
                .flatMap { Collections.list(it.inetAddresses).asSequence() }
                .filterIsInstance<Inet4Address>()
                .firstOrNull { !it.isLoopbackAddress && !it.isLinkLocalAddress }
                ?.hostAddress
        } catch (_: Exception) {
            null
        }
    }

    private fun stopInfrastructure() {
        streaming = false
        mjpegServer?.stop()
        mjpegServer = null
        discoveryRunning = false
        try { discoverySocket?.close() } catch (_: Exception) {}
        discoverySocket = null
    }

    override fun onDestroy() {
        stopStreamingNow()
        cameraExecutor.shutdown()
        super.onDestroy()
    }
}

data class FramePacket(val sequence: Long, val jpeg: ByteArray)
data class AudioPacket(val sequence: Long, val pcm: ByteArray)

private class MjpegServer(
    private val port: Int,
    private val token: String,
    private val frameProvider: () -> FramePacket?,
    private val audioProvider: (Long) -> AudioPacket?,
    private val audioSequenceProvider: () -> Long,
    private val audioActiveProvider: () -> Boolean,
    private val pairingProvider: (String) -> Boolean,
    private val pairingResultProvider: () -> String?
) {
    @Volatile private var running = false
    @Volatile private var serverSocket: java.net.ServerSocket? = null
    private val activeClients = java.util.concurrent.atomic.AtomicInteger(0)
    private val clients = java.util.concurrent.ConcurrentHashMap.newKeySet<java.net.Socket>()
    private val maxClients = 4

    fun start() {
        if (running) return
        val listener = java.net.ServerSocket()
        listener.reuseAddress = true
        listener.bind(InetSocketAddress("0.0.0.0", port), 8)
        serverSocket = listener
        running = true
        Thread({
            try {
                while (running) {
                    val client = try { listener.accept() } catch (_: Exception) { if (running) Log.w("WiCam", "HTTP accept failed"); break }
                    if (activeClients.incrementAndGet() > maxClients) {
                        activeClients.decrementAndGet()
                        try {
                            client.getOutputStream().write("HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".toByteArray(Charsets.US_ASCII))
                        } catch (_: Exception) {}
                        try { client.close() } catch (_: Exception) {}
                        continue
                    }
                    clients.add(client)
                    Thread({
                        try { handleClient(client) }
                        finally {
                            clients.remove(client)
                            activeClients.decrementAndGet()
                        }
                    }, "WiCam-client").apply { isDaemon = true; start() }
                }
            } finally {
                running = false
                try { listener.close() } catch (_: Exception) {}
                serverSocket = null
            }
        }, "WiCam-http").apply { isDaemon = true; start() }
    }

    fun stop() {
        running = false
        try { serverSocket?.close() } catch (_: Exception) {}
        serverSocket = null
        // Closing accepted sockets also unblocks clients stuck in a slow network write.
        clients.toList().forEach { socket ->
            try { socket.close() } catch (_: Exception) {}
        }
        clients.clear()
    }

    private fun handleClient(client: java.net.Socket) {
        client.use { socket ->
            try {
                socket.soTimeout = 10_000
                val reader = socket.getInputStream().bufferedReader(Charsets.US_ASCII)
                val requestLine = reader.readLine() ?: return
                val requestParts = requestLine.split(' ')
                val method = requestParts.getOrNull(0) ?: "GET"
                val target = requestParts.getOrNull(1) ?: "/"
                while (true) { val line = reader.readLine() ?: break; if (line.isEmpty()) break }
                val path = target.substringBefore('?')
                val query = target.substringAfter('?', "")
                val suppliedToken = query.split('&').firstOrNull { it.startsWith("token=") }?.substringAfter('=') ?: ""

                if (path == "/pair") {
                    val code = query.split('&').firstOrNull { it.startsWith("code=") }?.substringAfter('=') ?: ""
                    val out = socket.getOutputStream()
                    // Resolve the LAN address before consuming the one-time code.
                    // A transient network-interface lookup failure must not burn a valid PIN.
                    val pairingDetails = if (method == "GET" && code.length == 6) pairingResultProvider() else null
                    val paired = pairingDetails != null && pairingProvider(code)
                    val payload = if (paired) pairingDetails else null
                    if (payload != null) {
                        val body = payload.toByteArray(Charsets.UTF_8)
                        out.write(("HTTP/1.1 200 OK\r\nContent-Type: application/json; charset=utf-8\r\nContent-Length: ${body.size}\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n").toByteArray(Charsets.US_ASCII))
                        out.write(body)
                    } else {
                        out.write("HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n".toByteArray(Charsets.US_ASCII))
                    }
                    out.flush()
                    return
                }

                if (!MessageDigest.isEqual(token.toByteArray(), suppliedToken.toByteArray())) {
                    val out = socket.getOutputStream()
                    out.write("HTTP/1.1 401 Unauthorized\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".toByteArray(Charsets.US_ASCII))
                    out.flush()
                    return
                }

                if (path == "/" || path == "/index.html") {
                    val html = """<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>WiCam</title></head><body style="margin:0;background:#111;color:#eee;font:16px sans-serif"><p style="padding:12px">WiCam đang phát camera.</p><img style="width:100%;height:auto" src="/video?token=$token"></body></html>""".toByteArray(Charsets.UTF_8)
                    val out = socket.getOutputStream()
                    out.write("HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: ${html.size}\r\nConnection: close\r\n\r\n".toByteArray(Charsets.US_ASCII))
                    out.write(html); out.flush(); return
                }

                if (path == "/snapshot.jpg") {
                    val frame = frameProvider()
                    val out = socket.getOutputStream()
                    if (frame == null) out.write("HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\n\r\n".toByteArray())
                    else {
                        out.write("HTTP/1.1 200 OK\r\nContent-Type: image/jpeg\r\nContent-Length: ${frame.jpeg.size}\r\nConnection: close\r\n\r\n".toByteArray(Charsets.US_ASCII))
                        out.write(frame.jpeg); out.flush()
                    }
                    return
                }

                if (path == "/audio") {
                    val out = socket.getOutputStream()
                    if (!audioActiveProvider()) {
                        out.write("HTTP/1.1 409 Conflict\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".toByteArray(Charsets.US_ASCII))
                        out.flush()
                        return
                    }
                    out.write(("HTTP/1.1 200 OK\r\n" +
                        "Cache-Control: no-store, no-cache\r\n" +
                        "Connection: close\r\n" +
                        "Content-Type: application/octet-stream\r\n" +
                        "X-WiCam-Audio-Format: pcm_s16le; rate=16000; channels=1\r\n" +
                        "Transfer-Encoding: chunked\r\n\r\n").toByteArray(Charsets.US_ASCII))
                    out.flush()
                    var lastSequence = audioSequenceProvider()
                    while (running && !socket.isClosed && audioActiveProvider()) {
                        val packet = audioProvider(lastSequence)
                        if (packet != null) {
                            out.write((packet.pcm.size.toString(16) + "\r\n").toByteArray(Charsets.US_ASCII))
                            out.write(packet.pcm)
                            out.write("\r\n".toByteArray(Charsets.US_ASCII))
                            out.flush()
                            lastSequence = packet.sequence
                        } else Thread.sleep(3)
                    }
                    return
                }

                if (path != "/video") {
                    socket.getOutputStream().write("HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".toByteArray())
                    return
                }

                val out = socket.getOutputStream()
                out.write(("HTTP/1.1 200 OK\r\n" +
                    "Cache-Control: no-store, no-cache, must-revalidate\r\n" +
                    "Pragma: no-cache\r\n" +
                    "Connection: close\r\n" +
                    "Content-Type: multipart/x-mixed-replace; boundary=frame\r\n\r\n").toByteArray(Charsets.US_ASCII))
                out.flush()
                var lastSequence = -1L
                while (running && !socket.isClosed) {
                    val frame = frameProvider()
                    if (frame != null && frame.sequence != lastSequence) {
                        out.write("--frame\r\nContent-Type: image/jpeg\r\nContent-Length: ${frame.jpeg.size}\r\n\r\n".toByteArray(Charsets.US_ASCII))
                        out.write(frame.jpeg); out.write("\r\n".toByteArray(Charsets.US_ASCII)); out.flush()
                        lastSequence = frame.sequence
                    } else Thread.sleep(10)
                }
            } catch (_: java.net.SocketException) {
                // The client disconnected.
            } catch (_: Exception) {
                // One slow/disconnected client must not stop the other streams.
            }
        }
    }
}
