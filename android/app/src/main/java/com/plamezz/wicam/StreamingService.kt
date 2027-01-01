package com.plamezz.wicam

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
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
import android.net.wifi.WifiManager
import android.util.Log
import android.util.Size
import android.view.Surface
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.core.UseCase
import androidx.camera.core.resolutionselector.AspectRatioStrategy
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import androidx.lifecycle.LifecycleService
import org.json.JSONObject
import org.json.JSONArray
import java.io.ByteArrayOutputStream
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.Inet4Address
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.URI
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
        const val EXTRA_AUDIO_ONLY = "audio_only"
        private const val TAG = "WiCamService"
        private const val SERVER_PORT = 8765
        private const val DISCOVERY_PORT = 8766
        private const val NOTIFICATION_ID = 8765
        private const val CHANNEL_ID = "wicam_stream"
        private val AUDIO_RATE_CANDIDATES = intArrayOf(48000, 44100, 32000, 16000)
        private const val AUDIO_FRAME_DURATION_MS = 20
        private const val AUDIO_HISTORY_LIMIT = 12 // 240 ms max; discard stale audio to keep latency bounded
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
    val sessionToken: String get() = accessToken
    private val installationId: String by lazy {
        val prefs = getSharedPreferences("wicam_identity", MODE_PRIVATE)
        prefs.getString("installation_id", null)?.takeIf { value ->
            runCatching { UUID.fromString(value).toString().equals(value, ignoreCase = true) }.getOrDefault(false)
        }
            ?: UUID.randomUUID().toString().lowercase(Locale.US).also {
                prefs.edit().putString("installation_id", it).apply()
            }
    }
    private val audioHistory = ArrayDeque<AudioPacket>()
    private val audioHistoryLock = Any()
    private val secureRandom = SecureRandom()
    private val connectSessions = ConnectSessionManager()
    private val approvedInviteHosts = java.util.concurrent.ConcurrentHashMap<String, String>()
    @Volatile private var qrScanPaused = false
    private data class PendingSessionChallenge(
        val nonce: String,
        val options: List<String>,
        val answerIndex: Int,
        val expiresAtMs: Long,
        @Volatile var verified: Boolean = false
    )
    @Volatile private var pendingSessionChallenge: PendingSessionChallenge? = null
    val securityChallengeDisplay: String
        get() = pendingSessionChallenge?.takeIf { it.expiresAtMs >= System.currentTimeMillis() }
            ?.let { challenge -> challenge.options.getOrNull(challenge.answerIndex).orEmpty() } ?: ""
    @Volatile private var pairingCode = newPairingCode()
    @Volatile private var pairingCodeExpiresAt = System.currentTimeMillis() + PAIRING_CODE_TTL_MS
    @Volatile private var pairingCodeUsed = false
    @Volatile private var pairingAttempts = 0
    @Volatile private var pairingLockedUntil = 0L
    @Volatile private var pairingSucceededAt = 0L

    @Volatile private var streaming = false
    @Volatile private var audioOnlyMode = false
    @Volatile private var micEnabled = false
    @Volatile private var currentIp: String? = null
    @Volatile private var discoveryRunning = false
    @Volatile private var discoverySocket: DatagramSocket? = null
    @Volatile private var audioRecord: AudioRecord? = null
    @Volatile private var audioThread: Thread? = null
    @Volatile private var activeAudioRate = 48000
    private var cameraProvider: ProcessCameraProvider? = null
    private var previewUseCase: Preview? = null
    private var imageAnalysis: ImageAnalysis? = null
    @Volatile private var previewBound = false
    // Scratch buffers are only used by the single-threaded cameraExecutor.
    private var nv21Scratch = ByteArray(0)
    private val jpegOutput = ByteArrayOutputStream(512 * 1024)
    private var previewSurfaceProvider: Preview.SurfaceProvider? = null
    @Volatile private var mjpegServer: MjpegServer? = null
    @Volatile private var localWebRtcSender: LocalWebRtcSender? = null
    private val localWebRtcLock = Any()
    private var useFrontCamera = false
    @Volatile private var targetWidth = 640
    @Volatile private var targetHeight = 360
    @Volatile private var targetFps = 24
    @Volatile private var effectiveFps = 24
    @Volatile private var jpegQuality = 76
    @Volatile private var preferredJpegQuality = 76
    @Volatile private var adaptiveQualityEnabled = true
    @Volatile private var encodeAverageMs = 0.0
    @Volatile private var encodedFps = 0.0
    @Volatile private var cameraInputFps = 0.0
    @Volatile private var lastCameraFrameAtMs = 0L
    @Volatile private var lastCameraBindAtMs = 0L
    private var encodeWindowStartMs = 0L
    private var encodeWindowFrames = 0
    private var lastAdaptiveAdjustMs = 0L
    @Volatile private var targetRotation = Surface.ROTATION_0
    private var cpuWakeLock: PowerManager.WakeLock? = null
    private var wifiLock: WifiManager.WifiLock? = null
    @Volatile private var lastEncodedAt = 0L

    // CameraX may stop delivering frames after a preview surface is detached by Home/task switch.
    // Keep the background graph analysis-only and recover a stalled camera without touching mic/network.
    private val cameraWatchdog = object : Runnable {
        override fun run() {
            if (!streaming) return
            if (qrScanPaused || audioOnlyMode) {
                mainHandler.postDelayed(this, CAMERA_WATCHDOG_INTERVAL_MS)
                return
            }
            val now = android.os.SystemClock.elapsedRealtime()
            val server = mjpegServer
            val hasViewer = server?.hasVideoClients == true
            val lastCameraActivity = max(lastCameraFrameAtMs, lastCameraBindAtMs)
            if (hasViewer && cameraProvider != null && now - lastCameraActivity > CAMERA_STALL_TIMEOUT_MS) {
                Log.w(TAG, "Không nhận frame camera trong ${now - lastCameraActivity}ms; đang khôi phục camera graph")
                bindCamera()
            }
            mainHandler.postDelayed(this, CAMERA_WATCHDOG_INTERVAL_MS)
        }
    }

    val videoUrl: String
        get() = if (audioOnlyMode) "" else currentIp?.let { "https://$it:$SERVER_PORT/video?token=$accessToken" } ?: ""
    val obsBrowserUrl: String
        get() = if (audioOnlyMode) "" else currentIp?.let { "https://$it:$SERVER_PORT/?token=$accessToken" } ?: ""
    val audioUrl: String
        get() = currentIp?.let { "https://$it:$SERVER_PORT/audio?token=$accessToken" } ?: ""
    val isMicEnabled: Boolean get() = micEnabled
    val isStreaming: Boolean get() = streaming
    val isAudioOnly: Boolean get() = audioOnlyMode
    val currentPairingCode: String get() = pairingCode
    val localAddress: String get() = currentIp.orEmpty()
    val pairingJustSucceeded: Boolean get() = System.currentTimeMillis() - pairingSucceededAt in 0..45_000L
    val pairingCodeRemainingSeconds: Long
        get() = ((pairingCodeExpiresAt - System.currentTimeMillis()).coerceAtLeast(0L) / 1000L)
    fun performanceSummary(): String = String.format(
        Locale.US, "Camera %.1f FPS · phát %.1f FPS · encode %.1f ms · JPEG %d%%",
        cameraInputFps, encodedFps, encodeAverageMs, jpegQuality
    )

    private fun newPairingCode(): String = String.format(Locale.US, "%06d", secureRandom.nextInt(1_000_000))

    @Synchronized
    fun renewPairingCode(): String {
        pairingCode = newPairingCode()
        pairingCodeExpiresAt = System.currentTimeMillis() + PAIRING_CODE_TTL_MS
        pairingCodeUsed = false
        pairingAttempts = 0
        pairingLockedUntil = 0L
        pairingSucceededAt = 0L
        pendingSessionChallenge = null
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
        pairingSucceededAt = now
        // Rotate to a fresh one-time PIN immediately after a successful exchange.
        // The paired desktop keeps its opaque access token; the next device gets a new PIN.
        pairingCode = newPairingCode()
        pairingCodeExpiresAt = now + PAIRING_CODE_TTL_MS
        pairingCodeUsed = false
        pairingAttempts = 0
        pairingLockedUntil = 0L
        return true
    }

    /** Resolve the request's reachable origin for either LAN or adb-forward transport. */
    private fun pairingBaseUrlFromHost(requestHost: String?): String? {
        val rawHost = requestHost?.trim()?.takeIf { it.isNotEmpty() } ?: return null
        val uri = try { URI("https://$rawHost") } catch (_: Exception) { return null }
        val host = uri.host ?: return null
        if (uri.rawUserInfo != null || (uri.rawPath.isNotEmpty() && uri.rawPath != "/") || uri.rawQuery != null || uri.rawFragment != null) return null
        val port = if (uri.port == -1) SERVER_PORT else uri.port
        if (port !in 1..65535) return null

        // For USB ADB forwarding, the Windows client connects through loopback
        // and ADB maps that ephemeral host port to the phone's SERVER_PORT.
        // For Wi-Fi, accept only the phone's own current IPv4 address/port.
        val isLoopback = host == "127.0.0.1" || host.equals("localhost", ignoreCase = true)
        val localIps = localIpv4List().toSet()
        if (isLoopback) return "https://$host:$port"
        if (host !in localIps || port != SERVER_PORT) return null
        currentIp = host
        return "https://$host:$port"
    }

    /** Create a one-use visual challenge bound to this TLS certificate and random client nonce. */
    @Synchronized
    private fun createSessionChallenge(nonce: String, requestHost: String?): String? {
        if (pairingBaseUrlFromHost(requestHost) == null) return null
        if (!nonce.matches(Regex("[0-9a-f]{32}"))) return null
        val challenge = try { Tls.sessionChallenge(Tls.ownCertificateDer, nonce) }
            catch (error: Exception) { Log.w(TAG, "Không tạo được mã phiên", error); return null }
        pendingSessionChallenge = PendingSessionChallenge(
            nonce, challenge.options, challenge.answerIndex, System.currentTimeMillis() + 60_000L
        )
        return JSONObject()
            .put("options", JSONArray(challenge.options))
            .put("expires_in", 60)
            .toString()
    }

    @Synchronized
    private fun verifySessionChallenge(nonce: String, choice: Int): Boolean {
        val challenge = pendingSessionChallenge ?: return false
        if (challenge.nonce != nonce || challenge.expiresAtMs < System.currentTimeMillis() || challenge.verified) {
            pendingSessionChallenge = null
            return false
        }
        if (choice !in 0..3 || choice != challenge.answerIndex) {
            pendingSessionChallenge = null
            return false
        }
        challenge.verified = true
        return true
    }

    /** Validate and consume both the session challenge and one-time PIN atomically. */
    @Synchronized
    private fun exchangePairingCode(candidate: String, requestHost: String?, nonce: String): String? {
        if (!candidate.matches(Regex("[0-9]{6}")) || !nonce.matches(Regex("[0-9a-f]{32}"))) return null
        val endpointBase = pairingBaseUrlFromHost(requestHost) ?: return null
        val challenge = pendingSessionChallenge ?: return null
        if (challenge.nonce != nonce || !challenge.verified || challenge.expiresAtMs < System.currentTimeMillis()) return null
        if (!consumePairingCode(candidate)) return null
        pendingSessionChallenge = null
        return JSONObject()
            .put("app", "WiCam")
            .put("paired", true)
            .put("device", Build.MODEL)
            .put("installation_id", installationId)
            .put("tls_fingerprint", Tls.ownFingerprint)
            .put("video_url", if (audioOnlyMode) "" else "$endpointBase/video?token=$accessToken")
            .put("audio_url", "$endpointBase/audio?token=$accessToken")
            .put("browser_url", if (audioOnlyMode) "" else "$endpointBase/?token=$accessToken")
            .put("media_mode", if (audioOnlyMode) "audio_only" else "video_audio")
            .put("audio_sample_rate", activeAudioRate)
            .toString()
    }

    @Synchronized
    private fun isQrInviteApproved(ticket: String, requestHost: String?): Boolean {
        val endpointBase = pairingBaseUrlFromHost(requestHost) ?: return false
        val normalizedHost = try { URI(endpointBase).host } catch (_: Exception) { null } ?: return false
        val inviteApproved = connectSessions.isApproved(ticket)
        if (!inviteApproved) approvedInviteHosts.remove(ticket)
        return inviteApproved && connectSessionsInviteHost(ticket) == normalizedHost
    }

    private fun connectSessionsInviteHost(ticket: String): String? {
        // Do not expose the pending invite map. A ticket is approved only after the app
        // validated its device fingerprint and the endpoint address before storing it.
        return approvedInviteHosts[ticket]
    }

    @Synchronized
    private fun exchangeQrInvite(ticket: String, requestHost: String?, nonce: String): String? {
        if (!nonce.matches(Regex("[0-9a-f]{32}"))) return null
        val endpointBase = pairingBaseUrlFromHost(requestHost) ?: return null
        val normalizedHost = try { URI(endpointBase).host } catch (_: Exception) { null } ?: return null
        val challenge = pendingSessionChallenge ?: return null
        if (challenge.nonce != nonce || !challenge.verified || challenge.expiresAtMs < System.currentTimeMillis()) return null
        if (connectSessionsInviteHost(ticket) != normalizedHost) return null
        val invite = connectSessions.consume(ticket) ?: run {
            approvedInviteHosts.remove(ticket)
            return null
        }
        approvedInviteHosts.remove(ticket)
        if (invite.host != normalizedHost || invite.tlsFingerprint != Tls.ownFingerprint) return null
        pendingSessionChallenge = null
        pairingSucceededAt = System.currentTimeMillis()
        return pairedSessionPayload(endpointBase)
    }

    private fun pairedSessionPayload(endpointBase: String): String = JSONObject()
        .put("app", "WiCam")
        .put("paired", true)
        .put("device", Build.MODEL)
        .put("installation_id", installationId)
        .put("tls_fingerprint", Tls.ownFingerprint)
        .put("video_url", if (audioOnlyMode) "" else "$endpointBase/video?token=$accessToken")
        .put("audio_url", "$endpointBase/audio?token=$accessToken")
        .put("browser_url", if (audioOnlyMode) "" else "$endpointBase/?token=$accessToken")
        .put("media_mode", if (audioOnlyMode) "audio_only" else "video_audio")
        .put("audio_sample_rate", activeAudioRate)
        .toString()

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
        audioOnlyMode = intent?.getBooleanExtra(EXTRA_AUDIO_ONLY, false) ?: audioOnlyMode
        try {
            if (audioOnlyMode && !hasAudioPermission()) {
                throw SecurityException("Chế độ chỉ âm thanh cần quyền microphone.")
            }
            createNotificationChannel()
            Swap.background = { announceSwap() }
            val wantMic = audioOnlyMode || getSharedPreferences("wicam", MODE_PRIVATE).getBoolean("mic", true)
            updateForegroundType(wantMic && hasAudioPermission(), includeCamera = !audioOnlyMode)
            acquireCpuWakeLock()
            acquireWifiLock()
            startStreamingInfrastructure()
            if (!audioOnlyMode) startCamera()
            if (wantMic && hasAudioPermission()) {
                val microphoneStarted = startMicrophone()
                if (audioOnlyMode && !microphoneStarted) {
                    throw IllegalStateException("Không khởi động được microphone ở chế độ chỉ âm thanh.")
                }
            } else {
                micEnabled = false
            }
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
        if (qrScanPaused) return
        if (provider == null) {
            // Do not keep a Preview use-case bound to a dead Activity Surface. Rebind only
            // at this state transition, with ImageAnalysis alone, so background capture
            // continues independently of the Activity/Preview lifecycle.
            previewUseCase?.setSurfaceProvider(null)
            if (streaming && cameraProvider != null && previewBound) bindCamera()
        } else if (streaming && cameraProvider != null && !previewBound) {
            // Recreate the preview use-case when the Activity returns to the foreground.
            bindCamera()
        } else {
            previewUseCase?.setSurfaceProvider(provider)
        }
    }

    val isFrontCamera: Boolean get() = useFrontCamera
    private var camera: androidx.camera.core.Camera? = null
    var isTorchOn = false
        private set
    val hasTorch: Boolean get() = camera?.cameraInfo?.hasFlashUnit() == true

    fun setTorch(on: Boolean): Boolean {
        val active = camera ?: return false
        if (!active.cameraInfo.hasFlashUnit()) return false
        active.cameraControl.enableTorch(on)
        isTorchOn = on
        return true
    }

    fun setZoom(linear: Float) {
        camera?.cameraControl?.setLinearZoom(linear.coerceIn(0f, 1f))
    }

    /** Release CameraX briefly so the QR scanner can use the camera without fighting the stream. */
    fun pauseCameraForQrScan(): Boolean {
        if (audioOnlyMode || mjpegServer?.hasVideoClients == true || qrScanPaused) return false
        qrScanPaused = true
        try { cameraProvider?.unbindAll() } catch (error: Exception) {
            qrScanPaused = false
            Log.w(TAG, "Không tạm nhả camera cho QR", error)
            return false
        }
        camera = null
        previewUseCase = null
        imageAnalysis = null
        previewBound = false
        return true
    }

    fun resumeCameraAfterQrScan() {
        if (!qrScanPaused) return
        qrScanPaused = false
        mainHandler.post { if (streaming && !audioOnlyMode) bindCamera() }
    }

    fun parseConnectInvite(raw: String): ConnectInvite = ConnectCore.parseInvite(
        raw, Tls.ownFingerprint, localIpv4List().toSet()
    )

    @Synchronized
    fun approveConnectInvite(invite: ConnectInvite): Boolean {
        if (invite.port != SERVER_PORT || invite.host !in localIpv4List()) return false
        approvedInviteHosts.entries.removeIf { !connectSessions.isApproved(it.key) }
        val accepted = connectSessions.approve(invite)
        if (accepted) approvedInviteHosts[invite.ticket] = invite.host
        return accepted
    }

    fun switchCamera() {
        useFrontCamera = !useFrontCamera
        if (streaming && !qrScanPaused) bindCamera()
    }

    fun setTargetRotation(rotation: Int) {
        if (rotation !in Surface.ROTATION_0..Surface.ROTATION_270) return
        if (targetRotation == rotation) return
        targetRotation = rotation
        if (streaming && !qrScanPaused) bindCamera()
    }

    fun setVideoQuality(width: Int, height: Int, fps: Int, quality: Int) {
        if (width <= 0 || height <= 0 || fps !in 5..30) return
        if (targetWidth == width && targetHeight == height && targetFps == fps && preferredJpegQuality == quality.coerceIn(55, 90)) return
        targetWidth = width
        targetHeight = height
        targetFps = fps
        effectiveFps = fps
        preferredJpegQuality = quality.coerceIn(55, 90)
        jpegQuality = preferredJpegQuality
        encodeAverageMs = 0.0
        encodedFps = 0.0
        lastEncodedAt = 0L
        if (streaming && !qrScanPaused) bindCamera()
    }

    fun setAdaptiveQualityEnabled(enabled: Boolean) {
        adaptiveQualityEnabled = enabled
        if (!enabled) {
            jpegQuality = preferredJpegQuality
            effectiveFps = targetFps
        }
    }

    fun isAdaptiveQualityEnabled(): Boolean = adaptiveQualityEnabled

    fun stopStreamingNow() {
        pendingSessionChallenge = null
        connectSessions.clear()
        approvedInviteHosts.clear()
        qrScanPaused = false
        stopMicrophone()
        synchronized(localWebRtcLock) {
            try { localWebRtcSender?.close() } catch (_: Exception) {}
            localWebRtcSender = null
        }
        stopInfrastructure()
        latestFrame.set(null)
        try { cameraProvider?.unbindAll() } catch (_: Exception) {}
        previewUseCase = null
        imageAnalysis = null
        previewBound = false
        camera = null
        isTorchOn = false
        try { stopForeground(STOP_FOREGROUND_REMOVE) } catch (_: Exception) {}
        releaseCpuWakeLock()
        releaseWifiLock()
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

    private fun acquireWifiLock() {
        if (wifiLock?.isHeld == true) return
        try {
            val wifiManager = applicationContext.getSystemService(WIFI_SERVICE) as WifiManager
            wifiLock = wifiManager.createWifiLock(
                WifiManager.WIFI_MODE_FULL_HIGH_PERF,
                "WiCam::StreamingWifi"
            ).apply {
                setReferenceCounted(false)
                acquire()
            }
        } catch (error: Exception) {
            // Wi-Fi lock is an optimization, never a reason to stop the camera.
            Log.w(TAG, "Không lấy được Wi-Fi performance lock", error)
        }
    }

    private fun releaseWifiLock() {
        try { if (wifiLock?.isHeld == true) wifiLock?.release() } catch (_: Exception) {}
        wifiLock = null
    }

    fun setMicEnabled(enabled: Boolean): Boolean {
        if (audioOnlyMode && !enabled) return false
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

    private fun createLocalWebRtcAnswer(offerSdp: String): String? {
        if (audioOnlyMode || !streaming) return null
        return try {
            synchronized(localWebRtcLock) {
                val sender = localWebRtcSender ?: LocalWebRtcSender(this).also { localWebRtcSender = it }
                sender.createAnswer(offerSdp)
            }
        } catch (error: Exception) {
            Log.w(TAG, "Local WebRTC offer failed", error)
            synchronized(localWebRtcLock) {
                try { localWebRtcSender?.close() } catch (_: Exception) {}
                localWebRtcSender = null
            }
            null
        }
    }

    private fun startStreamingInfrastructure() {
        if (!streaming) {
            val server = MjpegServer(
                SERVER_PORT,
                accessToken,
                installationId = installationId,
                frameProvider = { latestFrame.get() },
                videoActiveProvider = { !audioOnlyMode },
                audioProvider = { afterSequence -> nextAudioPacket(afterSequence) },
                audioSequenceProvider = { audioNumber.get() },
                audioActiveProvider = { micEnabled },
                audioRateProvider = { activeAudioRate },
                challengeProvider = { nonce, requestHost -> createSessionChallenge(nonce, requestHost) },
                challengeVerifyProvider = { nonce, choice -> verifySessionChallenge(nonce, choice) },
                pairingExchangeProvider = { code, requestHost, nonce -> exchangePairingCode(code, requestHost, nonce) },
                qrStatusProvider = { ticket, requestHost -> isQrInviteApproved(ticket, requestHost) },
                qrPairingExchangeProvider = { ticket, requestHost, nonce -> exchangeQrInvite(ticket, requestHost, nonce) },
                webrtcOfferProvider = { offer -> createLocalWebRtcAnswer(offer) },
                securityQuarantineProvider = { reason -> quarantineFromDesktop(reason) },
                securityAlertProvider = { peer -> notifySecurityAlert(peer) }
            )
            server.start()
            mjpegServer = server
            streaming = true
            mainHandler.removeCallbacks(cameraWatchdog)
            mainHandler.postDelayed(cameraWatchdog, CAMERA_WATCHDOG_INTERVAL_MS)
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
                if (streaming && !qrScanPaused) bindCamera()
            } catch (error: Exception) {
                Log.e(TAG, "Không khởi tạo được CameraX", error)
            }
        }, ContextCompat.getMainExecutor(this))
    }

    private fun bindCamera() {
        if (!streaming || qrScanPaused) return
        val provider = cameraProvider ?: return
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) return
        lastCameraBindAtMs = android.os.SystemClock.elapsedRealtime()
        lastCameraFrameAtMs = 0L
        try {
            provider.unbindAll()
            val resolutionSelector = ResolutionSelector.Builder()
                .setAspectRatioStrategy(AspectRatioStrategy.RATIO_16_9_FALLBACK_AUTO_STRATEGY)
                .setResolutionStrategy(
                    ResolutionStrategy(
                        Size(targetWidth, targetHeight),
                        ResolutionStrategy.FALLBACK_RULE_CLOSEST_LOWER_THEN_HIGHER
                    )
                )
                .build()
            val analysis = ImageAnalysis.Builder()
                .setTargetRotation(targetRotation)
                .setOutputImageRotationEnabled(true)
                .setResolutionSelector(resolutionSelector)
                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                .build()

            analysis.setAnalyzer(cameraExecutor) { image ->
                try {
                    val now = android.os.SystemClock.elapsedRealtime()
                    if (lastCameraFrameAtMs > 0L) {
                        val delta = (now - lastCameraFrameAtMs).coerceAtLeast(1L)
                        val instantFps = 1000.0 / delta.toDouble()
                        cameraInputFps = if (cameraInputFps <= 0.0) instantFps
                        else cameraInputFps * 0.85 + instantFps * 0.15
                    }
                    lastCameraFrameAtMs = now
                    val frameIntervalMs = 1000L / effectiveFps.coerceIn(5, 30)
                    val mjpegActive = mjpegServer?.hasVideoClients == true
                    val webRtcSender = localWebRtcSender
                    val webRtcActive = webRtcSender?.hasPeer == true
                    // Reuse this CameraX analysis graph for either transport. Never bind a second camera.
                    if ((mjpegActive || webRtcActive) && now - lastEncodedAt >= frameIntervalMs) {
                        lastEncodedAt = now
                        if (mjpegActive) encodeAndPublish(image)
                        if (webRtcActive) webRtcSender?.sendFrame(image)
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
            camera = provider.bindToLifecycle(this, selector, *useCases)
            if (isTorchOn && hasTorch) camera?.cameraControl?.enableTorch(true) else isTorchOn = false
            previewBound = previewSurfaceProvider != null
        } catch (error: Exception) {
            previewBound = false
            Log.e(TAG, "Không bind được camera", error)
            if (useFrontCamera) {
                useFrontCamera = false
                try {
                    provider.unbindAll()
                    val analysis = imageAnalysis ?: return
                    val preview = previewUseCase
                    if (preview != null && previewSurfaceProvider != null) {
                        camera = provider.bindToLifecycle(this, CameraSelector.DEFAULT_BACK_CAMERA, preview, analysis)
                        previewBound = true
                    } else {
                        camera = provider.bindToLifecycle(this, CameraSelector.DEFAULT_BACK_CAMERA, analysis)
                        previewBound = false
                    }
                } catch (fallbackError: Exception) {
                    Log.e(TAG, "Không thể chuyển về camera sau", fallbackError)
                }
            }
        }
    }

    private fun encodeAndPublish(image: ImageProxy) {
        val encodeStartedAt = android.os.SystemClock.elapsedRealtime()
        val width = image.width
        val height = image.height
        val planes = image.planes
        if (planes.size < 3 || width <= 0 || height <= 0 || width % 2 != 0 || height % 2 != 0) return

        // CameraX delivers YUV_420_888. Copy the luma plane a row at a time
        // (normally pixelStride == 1) instead of a ByteBuffer.get() per pixel.
        // Chroma planes are interleaved per pixel stride and are copied into NV21.
        val yPlane = planes[0]
        val uPlane = planes[1]
        val vPlane = planes[2]
        val yBuffer = yPlane.buffer.duplicate()
        val uBuffer = uPlane.buffer.duplicate()
        val vBuffer = vPlane.buffer.duplicate()
        val yBase = yBuffer.position()
        val uBase = uBuffer.position()
        val vBase = vBuffer.position()
        val requiredBytes = width * height * 3 / 2
        if (nv21Scratch.size != requiredBytes) nv21Scratch = ByteArray(requiredBytes)
        val nv21 = nv21Scratch
        var outputIndex = 0

        if (yPlane.pixelStride == 1) {
            for (row in 0 until height) {
                val rowStart = yBase + row * yPlane.rowStride
                if (rowStart + width > yBuffer.limit()) return
                yBuffer.position(rowStart)
                yBuffer.get(nv21, outputIndex, width)
                outputIndex += width
            }
        } else {
            for (row in 0 until height) {
                val rowStart = yBase + row * yPlane.rowStride
                for (col in 0 until width) {
                    val position = rowStart + col * yPlane.pixelStride
                    if (position >= yBuffer.limit()) return
                    nv21[outputIndex++] = yBuffer.get(position)
                }
            }
        }

        for (row in 0 until height / 2) {
            val uRowStart = uBase + row * uPlane.rowStride
            val vRowStart = vBase + row * vPlane.rowStride
            for (col in 0 until width / 2) {
                val uPosition = uRowStart + col * uPlane.pixelStride
                val vPosition = vRowStart + col * vPlane.pixelStride
                if (uPosition >= uBuffer.limit() || vPosition >= vBuffer.limit()) return
                nv21[outputIndex++] = vBuffer.get(vPosition)
                nv21[outputIndex++] = uBuffer.get(uPosition)
            }
        }

        jpegOutput.reset()
        val compressed = YuvImage(nv21, ImageFormat.NV21, width, height, null)
            .compressToJpeg(Rect(0, 0, width, height), jpegQuality, jpegOutput)
        if (!compressed) return
        val jpeg = jpegOutput.toByteArray()
        if (jpeg.isNotEmpty()) {
            // CameraX rotates ImageProxy output before analysis, avoiding the old
            // JPEG -> Bitmap -> rotate -> JPEG round-trip on every frame.
            latestFrame.set(FramePacket(frameNumber.incrementAndGet(), jpeg))
            recordEncodeMetrics(android.os.SystemClock.elapsedRealtime() - encodeStartedAt)
        }
    }

    @Synchronized
    private fun recordEncodeMetrics(durationMs: Long) {
        val now = android.os.SystemClock.elapsedRealtime()
        encodeAverageMs = if (encodeAverageMs <= 0.0) durationMs.toDouble()
        else encodeAverageMs * 0.82 + durationMs * 0.18
        if (encodeWindowStartMs == 0L) encodeWindowStartMs = now
        encodeWindowFrames++
        val elapsed = now - encodeWindowStartMs
        if (elapsed >= 1000L) {
            encodedFps = encodeWindowFrames * 1000.0 / elapsed.toDouble()
            encodeWindowFrames = 0
            encodeWindowStartMs = now
        }
        if (adaptiveQualityEnabled && now - lastAdaptiveAdjustMs >= 2000L) {
            val frameBudgetMs = 1000.0 / targetFps.coerceIn(5, 30)
            when {
                encodeAverageMs > frameBudgetMs * 0.82 ||
                    (encodedFps > 0.0 && encodedFps < effectiveFps * 0.78 && cameraInputFps >= effectiveFps * 0.85) -> {
                    effectiveFps = (effectiveFps - 2).coerceAtLeast(max(8, targetFps - 10))
                    if (jpegQuality > 55) jpegQuality = (jpegQuality - 3).coerceAtLeast(55)
                }
                encodeAverageMs < frameBudgetMs * 0.42 -> {
                    if (effectiveFps < targetFps) effectiveFps = (effectiveFps + 1).coerceAtMost(targetFps)
                    else if (jpegQuality < preferredJpegQuality) jpegQuality = (jpegQuality + 1).coerceAtMost(preferredJpegQuality)
                }
            }
            lastAdaptiveAdjustMs = now
        }
    }

    private fun hasAudioPermission(): Boolean =
        ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

    @Synchronized
    private fun startMicrophone(): Boolean {
        // Keep an explicit permission check at the AudioRecord call site for Android Lint.
        if (!streaming) return false
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO)
            != PackageManager.PERMISSION_GRANTED
        ) {
            micEnabled = false
            return false
        }
        if (audioRecord != null && micEnabled) return true

        var recorder: AudioRecord? = null
        try {
            updateForegroundType(true)
            var selectedRate = 0
            var selectedFrameBytes = 0
            for (rate in AUDIO_RATE_CANDIDATES) {
                if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO)
                    != PackageManager.PERMISSION_GRANTED
                ) throw SecurityException("RECORD_AUDIO permission is not granted")
                val minBuffer = AudioRecord.getMinBufferSize(
                    rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT
                )
                if (minBuffer <= 0) continue
                val frameBytes = rate / (1000 / AUDIO_FRAME_DURATION_MS) * 2
                val candidate = try {
                    AudioRecord(
                        MediaRecorder.AudioSource.MIC,
                        rate,
                        AudioFormat.CHANNEL_IN_MONO,
                        AudioFormat.ENCODING_PCM_16BIT,
                        max(minBuffer, frameBytes * 4)
                    )
                } catch (security: SecurityException) {
                    throw security
                } catch (error: Exception) {
                    Log.w(TAG, "Không tạo được AudioRecord ở $rate Hz", error)
                    null
                }
                if (candidate != null && candidate.state == AudioRecord.STATE_INITIALIZED) {
                    try {
                        candidate.startRecording()
                        if (candidate.recordingState == AudioRecord.RECORDSTATE_RECORDING) {
                            recorder = candidate
                            selectedRate = rate
                            selectedFrameBytes = frameBytes
                            break
                        }
                    } catch (error: Exception) {
                        Log.w(TAG, "Không bắt đầu ghi âm được ở $rate Hz", error)
                    }
                }
                try { candidate?.release() } catch (_: Exception) {}
            }

            val activeRecorder = recorder ?: throw IllegalStateException("Thiết bị không khởi tạo được microphone ở 48/44.1/32/16 kHz")
            activeAudioRate = selectedRate
            audioRecord = activeRecorder
            micEnabled = true

            val worker = Thread({
                val buffer = ByteArray(selectedFrameBytes)
                try {
                    while (micEnabled && !Thread.currentThread().isInterrupted) {
                        val count = activeRecorder.read(buffer, 0, buffer.size, AudioRecord.READ_BLOCKING)
                        if (count > 0) {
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

    private fun updateForegroundType(includeMicrophone: Boolean, includeCamera: Boolean = !audioOnlyMode) {
        val notification = buildNotification(includeMicrophone)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            var types = 0
            if (includeCamera) types = types or ServiceInfo.FOREGROUND_SERVICE_TYPE_CAMERA
            if (includeMicrophone && hasAudioPermission()) types = types or ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE
            if (types == 0) {
                // Audio-only mode must never silently claim CAMERA as a fallback type.
                if (audioOnlyMode) {
                    if (!hasAudioPermission()) throw SecurityException("Audio-only mode requires microphone permission")
                    types = ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE
                } else {
                    types = ServiceInfo.FOREGROUND_SERVICE_TYPE_CAMERA
                }
            }
            ServiceCompat.startForeground(this, NOTIFICATION_ID, notification, types)
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
    }

    /** A screen is needed to show the other device's video: stop sending and ask to be opened. */
    private fun announceSwap() {
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel("wicam_swap", "Đảo chiều", NotificationManager.IMPORTANCE_HIGH))
        val open = PendingIntent.getActivity(this, 7,
            Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        manager.notify(7, NotificationCompat.Builder(this, "wicam_swap")
            .setSmallIcon(android.R.drawable.ic_menu_view)
            .setContentTitle("Máy kia đã chuyển sang gửi")
            .setContentText("Chạm để mở WiCam và xem hình")
            .setContentIntent(open)
            .setAutoCancel(true)
            .build())
        stopStreamingNow()
    }

    private fun quarantineFromDesktop(reason: String) {
        Log.e(TAG, "Security quarantine requested by the paired desktop: ${reason.take(96)}")
        notifySecurityQuarantine(reason)
        mainHandler.post { stopStreamingNow() }
    }

    private fun notifySecurityQuarantine(reason: String) {
        try {
            val manager = getSystemService(NotificationManager::class.java)
            val channelId = "wicam_security"
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                manager.createNotificationChannel(NotificationChannel(
                    channelId, UiText.get(this, "security_alert_title"), NotificationManager.IMPORTANCE_HIGH
                ).apply { description = UiText.get(this@StreamingService, "security_quarantine_title") })
            }
            val open = PendingIntent.getActivity(this, 20,
                Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
            manager.notify(8767, NotificationCompat.Builder(this, channelId)
                .setSmallIcon(android.R.drawable.ic_lock_lock)
                .setContentTitle(UiText.get(this, "security_quarantine_title"))
                .setContentText(UiText.get(this, "security_quarantine_message").replace("{reason}", reason.take(96)))
                .setContentIntent(open)
                .setAutoCancel(true)
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .build())
        } catch (error: Exception) {
            Log.w(TAG, "Could not show WiCam quarantine notification", error)
        }
    }

    private fun notifySecurityAlert(peer: String) {
        try {
            val manager = getSystemService(NotificationManager::class.java)
            val channelId = "wicam_security"
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                manager.createNotificationChannel(NotificationChannel(
                    channelId, UiText.get(this, "security_alert_title"), NotificationManager.IMPORTANCE_HIGH
                ).apply { description = UiText.get(this@StreamingService, "security_alert_message").replace("{peer}", "WiCam") })
            }
            val open = PendingIntent.getActivity(this, 19,
                Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
            manager.notify(8766, NotificationCompat.Builder(this, channelId)
                .setSmallIcon(android.R.drawable.ic_lock_lock)
                .setContentTitle(UiText.get(this, "security_alert_title"))
                .setContentText(UiText.get(this, "security_alert_content").replace("{peer}", peer.take(72)))
                .setStyle(NotificationCompat.BigTextStyle().bigText(
                    UiText.get(this, "security_alert_message").replace("{peer}", peer.take(96))
                ))
                .setContentIntent(open)
                .setAutoCancel(true)
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .build())
        } catch (error: Exception) {
            Log.w(TAG, "Could not show WiCam security notification", error)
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
        val openIntent = Intent(this, MainActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
        }
        val openPending = PendingIntent.getActivity(
            this, 2, openIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_menu_camera)
            .setContentTitle(if (audioOnlyMode) "WiCam đang truyền âm thanh" else "WiCam đang phát")
            .setContentText(when {
                audioOnlyMode -> "Chỉ microphone đang truyền qua Wi-Fi / USB ADB"
                includeMicrophone -> "Camera + microphone đang truyền qua Wi-Fi / USB ADB"
                else -> "Camera đang truyền qua Wi-Fi / USB ADB"
            })
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setContentIntent(openPending)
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
                            val ip = (try { DatagramSocket().use { it.connect(packet.address, packet.port); it.localAddress.hostAddress } }
                                catch (_: Exception) { null }) ?: findLocalIpv4() ?: currentIp ?: continue
                            currentIp = ip
                            val payload = JSONObject()
                                .put("app", "WiCam")
                                .put("name", "WiCam · ${Build.MODEL}")
                                .put("ip", ip)
                                .put("port", SERVER_PORT)
                                .put("base_url", "https://$ip:$SERVER_PORT")
                                .put("pairing_required", true)
                                .put("device_id", installationId)
                                .put("installation_id", installationId)
                                .put("tls_fingerprint", Tls.ownFingerprint)
                                .put("connect_protocol", 1)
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

    private fun findLocalIpv4(): String? = localIpv4List().firstOrNull()

    /** Wi-Fi, hotspot and tethering adapters first; mobile data and VPN last. */
    private fun localIpv4List(): List<String> = try {
        val lan = listOf("wlan", "swlan", "ap", "rndis", "usb", "eth")
        Collections.list(NetworkInterface.getNetworkInterfaces())
            .filter { it.isUp && !it.isLoopback }
            .sortedBy { nic -> lan.indexOfFirst { nic.name.startsWith(it) }.let { if (it < 0) lan.size else it } }
            .flatMap { Collections.list(it.inetAddresses) }
            .filterIsInstance<Inet4Address>()
            .filter { !it.isLoopbackAddress && !it.isLinkLocalAddress }
            .mapNotNull { it.hostAddress }
    } catch (_: Exception) {
        emptyList()
    }

    private fun stopInfrastructure() {
        streaming = false
        mainHandler.removeCallbacks(cameraWatchdog)
        mjpegServer?.stop()
        mjpegServer = null
        discoveryRunning = false
        try { discoverySocket?.close() } catch (_: Exception) {}
        discoverySocket = null
    }

    override fun onDestroy() {
        Swap.background = null
        stopStreamingNow()
        cameraExecutor.shutdown()
        super.onDestroy()
    }
}

data class FramePacket(val sequence: Long, val jpeg: ByteArray)
data class AudioPacket(val sequence: Long, val pcm: ByteArray)

private const val CAMERA_STALL_TIMEOUT_MS = 3_500L
private const val CAMERA_WATCHDOG_INTERVAL_MS = 1_500L

private const val PAIR_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>WiCam · Secure pairing</title><style>
:root{color-scheme:dark;--bg:#080d14;--card:#111b28;--line:#26364a;--text:#edf4fb;--muted:#9aacc0;--accent:#69e3bf}*{box-sizing:border-box}body{margin:0;min-height:100vh;padding:28px 16px;background:radial-gradient(ellipse at 50% -20%,#1c3444 0,transparent 55%),var(--bg);color:var(--text);font:16px system-ui,sans-serif}main{width:min(100%,520px);margin:5vh auto;background:var(--card);border:1px solid var(--line);border-radius:22px;padding:28px;box-shadow:0 22px 80px #0008}.brand{font-size:30px;font-weight:800;letter-spacing:-1px;color:var(--accent)}.eyebrow{color:var(--muted);font-size:12px;font-weight:700;letter-spacing:1.4px;text-transform:uppercase}h1{font-size:22px;margin:8px 0}p{color:var(--muted);line-height:1.55}label{display:block;margin:22px 0 7px;font-size:13px;font-weight:700}input{width:100%;border:1px solid var(--line);background:#0b121c;color:var(--text);border-radius:12px;padding:14px;font:700 24px ui-monospace,monospace;letter-spacing:5px;text-align:center}.code{margin:18px 0;padding:24px 12px;border:1px solid var(--line);background:#0a131e;border-radius:16px;text-align:center;font:800 28px ui-monospace,monospace;letter-spacing:2px}button{width:100%;border:0;border-radius:12px;padding:14px 16px;margin-top:9px;font-weight:750;font-size:15px;cursor:pointer;background:#24364a;color:var(--text)}button.primary{background:var(--accent);color:#06130f}button:disabled{opacity:.45;cursor:not-allowed}#step{font-size:12px;font-weight:800;letter-spacing:1px;color:var(--accent)}#m{min-height:26px;margin-top:16px;font-size:13px}
</style><body><main><div class="brand">WiCam</div><div class="eyebrow">Secure device pairing</div><h1>Connect to this camera</h1><p>Enter the six-digit PIN shown on the sending device. Compare each candidate code with the single verification code displayed there. Each candidate appears once, for up to four checks.</p><label for="p">6-digit PIN</label><input id="p" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="••••••"><button class="primary" id="begin">Start verification</button><div id="step"></div><div class="code" id="candidate">------</div><button class="primary" id="match" disabled>Codes match</button><button id="next" disabled>No match · Next</button><p id="m" role="status" aria-live="polite"></p></main>
<script>
let nonce='',options=[],index=0;const $=id=>document.getElementById(id),message=$('m');function say(value){message.textContent=value;}function show(){if(index>=options.length){$('candidate').textContent='—';$('step').textContent='';$('match').disabled=true;$('next').disabled=true;say('No matching code was found. Pairing has been cancelled.');return;}$('step').textContent='CHECK '+(index+1)+' OF 4';$('candidate').textContent=options[index];$('match').disabled=false;$('next').disabled=false;$('next').textContent=index===3?'No match · Finish':'No match · Next';}
$('begin').addEventListener('click',async()=>{try{if(!window.crypto?.getRandomValues)throw new Error('Secure random generation is unavailable.');const health=await fetch('/health',{cache:'no-store'});if(!health.ok)throw new Error('The sending device is not ready.');const status=await health.json();if(status.media_mode==='audio_only')throw new Error('Audio Only is active. Use WiCam Desktop to receive audio.');const bytes=crypto.getRandomValues(new Uint8Array(16));nonce=Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');const response=await fetch('/challenge?nonce='+nonce,{cache:'no-store'});if(!response.ok)throw new Error('Could not create a verification session.');const data=await response.json();if(!Array.isArray(data.options)||data.options.length!==4)throw new Error('The device returned an invalid challenge.');options=data.options;index=0;$('begin').disabled=true;show();say('Compare the code above with the code on the sending device.');}catch(error){say(error.message);$('begin').disabled=false;}});
$('next').addEventListener('click',()=>{index++;show();});
$('match').addEventListener('click',async()=>{try{if(!nonce||index>=4)throw new Error('Start a new verification first.');$('match').disabled=true;$('next').disabled=true;let response=await fetch('/challenge/verify?nonce='+nonce+'&choice='+index,{cache:'no-store'});if(!response.ok)throw new Error('The code did not match. Pairing was rejected.');const code=$('p').value.replace(/[^0-9]/g,'');if(!/^[0-9]{6}$/.test(code))throw new Error('Enter the six-digit PIN shown on the sending device.');response=await fetch('/pair?code='+code+'&nonce='+nonce,{cache:'no-store'});if(!response.ok)throw new Error('The PIN is invalid, expired, or already used.');const data=await response.json();if(data.media_mode==='audio_only'||!data.browser_url)throw new Error('Audio Only is active. Use WiCam Desktop to receive audio.');location.href=data.browser_url;}catch(error){say(error.message);$('candidate').textContent='—';$('step').textContent='';$('match').disabled=true;$('next').disabled=true;$('begin').disabled=false;nonce='';options=[];index=0;}});
</script></body></html>"""

private class MjpegServer(
    private val port: Int,
    private val token: String,
    private val installationId: String,
    private val frameProvider: () -> FramePacket?,
    private val videoActiveProvider: () -> Boolean,
    private val audioProvider: (Long) -> AudioPacket?,
    private val audioSequenceProvider: () -> Long,
    private val audioActiveProvider: () -> Boolean,
    private val audioRateProvider: () -> Int,
    private val challengeProvider: (String, String?) -> String?,
    private val challengeVerifyProvider: (String, Int) -> Boolean,
    private val pairingExchangeProvider: (String, String?, String) -> String?,
    private val qrStatusProvider: (String, String?) -> Boolean,
    private val qrPairingExchangeProvider: (String, String?, String) -> String?,
    private val webrtcOfferProvider: (String) -> String?,
    private val securityQuarantineProvider: (String) -> Unit,
    private val securityAlertProvider: (String) -> Unit
) {
    @Volatile private var running = false
    @Volatile private var serverSocket: java.net.ServerSocket? = null
    private val activeClients = java.util.concurrent.atomic.AtomicInteger(0)
    private val activeVideoClients = java.util.concurrent.atomic.AtomicInteger(0)
    val hasVideoClients: Boolean get() = activeVideoClients.get() > 0
    private val clients = java.util.concurrent.ConcurrentHashMap.newKeySet<java.net.Socket>()
    private val maxClients = 16  // browsers open spare connections
    private val failedAuthByIp = java.util.concurrent.ConcurrentHashMap<String, java.util.ArrayDeque<Long>>()
    private val blockedUntilByIp = java.util.concurrent.ConcurrentHashMap<String, Long>()
    @Volatile private var lastAuthorizedPeerIp: String? = null

    private fun isPeerBlocked(ip: String): Boolean =
        (blockedUntilByIp[ip] ?: 0L) > System.currentTimeMillis()

    private fun registerFailedAuth(ip: String): Boolean {
        val now = System.currentTimeMillis()
        val attempts = failedAuthByIp.computeIfAbsent(ip) { java.util.ArrayDeque<Long>() }
        synchronized(attempts) {
            while (attempts.isNotEmpty() && now - (attempts.peekFirst() ?: now) > 60_000L) attempts.removeFirst()
            attempts.addLast(now)
            if (attempts.size >= 8) {
                blockedUntilByIp[ip] = now + 60_000L
                attempts.clear()
                return true
            }
        }
        return false
    }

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

    private fun redirectPlainHttp(client: java.net.Socket): Boolean = try {
        android.os.ParcelFileDescriptor.fromSocket(client).use { handle ->
            val wait = android.system.StructPollfd().apply {
                fd = handle.fileDescriptor
                events = android.system.OsConstants.POLLIN.toShort()
            }
            val first = ByteArray(1)
            val msgPeek = 2 // Linux MSG_PEEK: look without consuming
            if (android.system.Os.poll(arrayOf(wait), 10_000) <= 0 ||
                android.system.Os.recvfrom(handle.fileDescriptor, first, 0, 1, msgPeek, null) != 1 ||
                first[0] == 0x16.toByte()) false
            else {
                client.getInputStream().read(ByteArray(4096))
                val target = "https://${client.localAddress.hostAddress}:$port/"
                client.getOutputStream().write(("HTTP/1.1 301 Moved Permanently\r\nLocation: $target\r\n" +
                    "Content-Length: 0\r\nConnection: close\r\n\r\n").toByteArray(Charsets.US_ASCII))
                client.close()
                true
            }
        }
    } catch (error: Exception) {
        Log.w("WiCam", "Không đọc được yêu cầu", error)
        false
    }

    private fun handleClient(client: java.net.Socket) {
        var countedVideoClient = false
        try {
            client.soTimeout = 10_000
            client.tcpNoDelay = true
            client.keepAlive = true
            client.sendBufferSize = 64 * 1024
        } catch (_: Exception) {}
        val peerIp = client.inetAddress?.hostAddress ?: "unknown"
        if (isPeerBlocked(peerIp)) {
            try { client.close() } catch (_: Exception) {}
            return
        }
        if (redirectPlainHttp(client)) return
        val secured = try { Tls.wrap(client) } catch (error: Exception) {
            Log.w("WiCam", "TLS không khởi tạo được", error)
            try { client.close() } catch (_: Exception) {}
            return
        }
        secured.use { socket ->
            try {
                val reader = socket.getInputStream().bufferedReader(Charsets.US_ASCII)
                val requestLine = reader.readLine() ?: return
                val requestParts = requestLine.split(' ')
                val method = requestParts.getOrNull(0) ?: "GET"
                val target = requestParts.getOrNull(1) ?: "/"
                var requestHost: String? = null
                var contentLength = 0
                while (true) {
                    val line = reader.readLine() ?: break
                    if (line.isEmpty()) break
                    if (line.startsWith("Host:", ignoreCase = true)) {
                        requestHost = line.substringAfter(':').trim()
                    } else if (line.startsWith("Content-Length:", ignoreCase = true)) {
                        contentLength = line.substringAfter(':').trim().toIntOrNull() ?: -1
                    }
                }
                val path = target.substringBefore('?')
                val query = target.substringAfter('?', "")
                val suppliedToken = query.split('&').firstOrNull { it.startsWith("token=") }?.substringAfter('=') ?: ""

                // A non-secret health endpoint lets the desktop distinguish network/firewall
                // problems from an invalid PIN without exposing the session access token.
                if (method == "GET" && path == "/health") {
                    val body = JSONObject()
                        .put("app", "WiCam")
                        .put("ready", running)
                        .put("streaming", true)
                        .put("installation_id", installationId)
                        .put("tls_fingerprint", Tls.ownFingerprint)
                        .put("media_mode", if (videoActiveProvider()) "video_audio" else "audio_only")
                        .toString()
                        .toByteArray(Charsets.UTF_8)
                    val out = socket.getOutputStream()
                    out.write(("HTTP/1.1 200 OK\r\nContent-Type: application/json; charset=utf-8\r\n" +
                        "Content-Length: ${body.size}\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n").toByteArray(Charsets.US_ASCII))
                    out.write(body)
                    out.flush()
                    return
                }

                if (method == "GET" && path == "/qr/status") {
                    val ticket = query.split('&').firstOrNull { it.startsWith("ticket=") }?.substringAfter('=') ?: ""
                    val approved = qrStatusProvider(ticket, requestHost)
                    val body = JSONObject().put("approved", approved).toString().toByteArray(Charsets.UTF_8)
                    val out = socket.getOutputStream()
                    out.write(("HTTP/1.1 200 OK\r\nContent-Type: application/json; charset=utf-8\r\n" +
                        "Content-Length: ${body.size}\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n").toByteArray(Charsets.US_ASCII))
                    out.write(body); out.flush(); return
                }

                if (method == "GET" && path == "/pair/qr") {
                    val ticket = query.split('&').firstOrNull { it.startsWith("ticket=") }?.substringAfter('=') ?: ""
                    val nonce = query.split('&').firstOrNull { it.startsWith("nonce=") }?.substringAfter('=') ?: ""
                    val payload = qrPairingExchangeProvider(ticket, requestHost, nonce)
                    val out = socket.getOutputStream()
                    if (payload != null) {
                        val body = payload.toByteArray(Charsets.UTF_8)
                        out.write(("HTTP/1.1 200 OK\r\nContent-Type: application/json; charset=utf-8\r\n" +
                            "Content-Length: ${body.size}\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n").toByteArray(Charsets.US_ASCII))
                        out.write(body)
                    } else {
                        out.write("HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n".toByteArray(Charsets.US_ASCII))
                    }
                    out.flush(); return
                }

                if (path == "/challenge") {
                    val nonce = query.split('&').firstOrNull { it.startsWith("nonce=") }?.substringAfter('=') ?: ""
                    val payload = if (method == "GET") challengeProvider(nonce, requestHost) else null
                    val out = socket.getOutputStream()
                    if (payload != null) {
                        val body = payload.toByteArray(Charsets.UTF_8)
                        out.write(("HTTP/1.1 200 OK\r\nContent-Type: application/json; charset=utf-8\r\nContent-Length: ${body.size}\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n").toByteArray(Charsets.US_ASCII))
                        out.write(body)
                    } else {
                        out.write("HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n".toByteArray(Charsets.US_ASCII))
                    }
                    out.flush()
                    return
                }

                if (path == "/challenge/verify") {
                    val nonce = query.split('&').firstOrNull { it.startsWith("nonce=") }?.substringAfter('=') ?: ""
                    val choiceText = query.split('&').firstOrNull { it.startsWith("choice=") }?.substringAfter('=') ?: "-1"
                    val choice = choiceText.toIntOrNull() ?: -1
                    val accepted = method == "GET" && challengeVerifyProvider(nonce, choice)
                    val out = socket.getOutputStream()
                    val reply = (if (accepted) "HTTP/1.1 200 OK" else "HTTP/1.1 403 Forbidden") +
                        "\r\nContent-Length: 0\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n"
                    out.write(reply.toByteArray(Charsets.US_ASCII))
                    out.flush()
                    return
                }

                if (path == "/pair") {
                    val code = query.split('&').firstOrNull { it.startsWith("code=") }?.substringAfter('=') ?: ""
                    val nonce = query.split('&').firstOrNull { it.startsWith("nonce=") }?.substringAfter('=') ?: ""
                    val out = socket.getOutputStream()
                    // One atomic operation validates the verified visual challenge, consumes
                    // the one-time PIN, and issues the authenticated session URLs.
                    val payload = if (method == "GET" && code.length == 6) pairingExchangeProvider(code, requestHost, nonce) else null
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

                if (path == "/" && suppliedToken.isEmpty()) {
                    val page = PAIR_PAGE.toByteArray(Charsets.UTF_8)
                    val out = socket.getOutputStream()
                    out.write(("HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: ${page.size}\r\n" +
                        "Cache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nReferrer-Policy: no-referrer\r\n" +
                        "Content-Security-Policy: default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'self'; frame-ancestors 'none'\r\n" +
                        "Connection: close\r\n\r\n").toByteArray(Charsets.US_ASCII))
                    out.write(page); out.flush()
                    return
                }

                if (!MessageDigest.isEqual(token.toByteArray(), suppliedToken.toByteArray())) {
                    if (registerFailedAuth(peerIp)) {
                        securityAlertProvider(peerIp)
                        // Only a previously authenticated peer can trigger a camera-wide
                        // fail-closed stop. Untrusted scanners are rate-limited and notified
                        // without gaining a trivial remote kill switch.
                        if (peerIp == lastAuthorizedPeerIp) {
                            securityQuarantineProvider("Repeated invalid session-token requests from the previously authenticated peer")
                        }
                    }
                    val out = socket.getOutputStream()
                    out.write("HTTP/1.1 401 Unauthorized\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".toByteArray(Charsets.US_ASCII))
                    out.flush()
                    return
                }
                lastAuthorizedPeerIp = peerIp
                failedAuthByIp.remove(peerIp)

                if (method == "POST" && path == "/security/quarantine") {
                    val reason = query.split('&').firstOrNull { it.startsWith("reason=") }
                        ?.substringAfter('=')?.take(96) ?: "peer identity mismatch"
                    securityQuarantineProvider(reason)
                    val out = socket.getOutputStream()
                    out.write("HTTP/1.1 200 OK\r\nContent-Length: 0\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n".toByteArray(Charsets.US_ASCII))
                    out.flush()
                    return
                }

                if (path == "/webrtc/offer") {
                    val out = socket.getOutputStream()
                    if (method != "POST" || contentLength !in 2..512_000) {
                        out.write("HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n".toByteArray(Charsets.US_ASCII))
                        out.flush()
                        return
                    }
                    val bodyChars = CharArray(contentLength)
                    var bodyRead = 0
                    while (bodyRead < contentLength) {
                        val count = reader.read(bodyChars, bodyRead, contentLength - bodyRead)
                        if (count <= 0) break
                        bodyRead += count
                    }
                    if (bodyRead != contentLength) {
                        out.write("HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".toByteArray(Charsets.US_ASCII))
                        out.flush()
                        return
                    }
                    val offerSdp = try { JSONObject(String(bodyChars)).optString("sdp") } catch (_: Exception) { "" }
                    val answerSdp = if (offerSdp.length in 100..512_000) webrtcOfferProvider(offerSdp) else null
                    if (answerSdp.isNullOrBlank()) {
                        out.write("HTTP/1.1 409 Conflict\r\nContent-Length: 0\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n".toByteArray(Charsets.US_ASCII))
                    } else {
                        val body = JSONObject().put("type", "answer").put("sdp", answerSdp).toString().toByteArray(Charsets.UTF_8)
                        out.write(("HTTP/1.1 200 OK\r\nContent-Type: application/json; charset=utf-8\r\n" +
                            "Content-Length: ${body.size}\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n").toByteArray(Charsets.US_ASCII))
                        out.write(body)
                    }
                    out.flush()
                    return
                }

                if (path == "/session" || path == "/switch") {
                    var status = "200 OK"
                    var body = ""
                    if (path == "/session") {
                        Swap.lastPoll = System.currentTimeMillis()
                        body = "{\"swap\":${Swap.requested}}"
                        Swap.requested = false
                    } else {
                        val values = query.split('&').associate { it.substringBefore('=') to it.substringAfter('=') }
                        if (!Swap.offer(values, client.inetAddress.hostAddress ?: "")) status = "409 Conflict"
                    }
                    val out = socket.getOutputStream()
                    out.write("HTTP/1.1 $status\r\nContent-Length: ${body.length}\r\nConnection: close\r\n\r\n$body".toByteArray(Charsets.US_ASCII))
                    out.flush()
                    return
                }

                if (path == "/" || path == "/index.html") {
                    val html = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>WiCam OBS Source</title><style>html,body{width:100%;height:100%;margin:0;padding:0;background:#000;overflow:hidden}img{display:block;width:100%;height:100%;object-fit:contain}</style></head><body><img id="cam" alt="WiCam camera" src="/video?token=$token"><script>var cam=document.getElementById('cam');cam.onerror=function(){setTimeout(function(){cam.src='/video?token=$token&r='+Date.now();},1000);};</script></body></html>""".toByteArray(Charsets.UTF_8)
                    val out = socket.getOutputStream()
                    out.write(("HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: ${html.size}\r\n" +
                        "Cache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nReferrer-Policy: no-referrer\r\n" +
                        "Content-Security-Policy: default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self'; base-uri 'none'; frame-ancestors 'none'\r\n" +
                        "Connection: close\r\n\r\n").toByteArray(Charsets.US_ASCII))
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
                        "X-WiCam-Audio-Format: pcm_s16le; rate=${audioRateProvider()}; channels=1\r\n" +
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
                if (!videoActiveProvider()) {
                    socket.getOutputStream().write("HTTP/1.1 409 Conflict\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".toByteArray(Charsets.US_ASCII))
                    return
                }

                countedVideoClient = true
                activeVideoClients.incrementAndGet()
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
            } finally {
                if (countedVideoClient) activeVideoClients.decrementAndGet()
            }
        }
    }
}
