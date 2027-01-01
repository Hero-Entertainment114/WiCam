package com.plamezz.wicam

import android.Manifest
import android.content.ClipData
import android.content.ClipboardManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.Bundle
import android.os.IBinder
import android.view.Gravity
import android.view.Surface
import android.widget.Button
import android.view.View
import android.widget.LinearLayout
import android.widget.SeekBar
import android.app.AlertDialog
import android.hardware.display.DisplayManager
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import android.graphics.drawable.GradientDrawable
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions

class MainActivity : ComponentActivity() {
    private companion object {
        val BG = 0xFF0B0F14.toInt()
        val CARD = 0xFF151C26.toInt()
        val TILE = 0xFF222C3A.toInt()
        val FIELD = 0xFF101720.toInt()
        val ON = 0xFF1F6F5B.toInt()
        val DANGER = 0xFF9B3B48.toInt()
        val TEXT = 0xFFF2F5F8.toInt()
        val MUTED = 0xFF93A3B8.toInt()
        val ACCENT = 0xFF6EE7C0.toInt()
    }
    private data class VideoPreset(val width: Int, val height: Int, val fps: Int, val jpegQuality: Int, val labelKey: String)
    private val videoPresets = listOf(
        VideoPreset(854, 480, 24, 76, "quality_480"),
        VideoPreset(640, 360, 24, 72, "quality_360"),
        VideoPreset(960, 540, 24, 80, "quality_540"),
        VideoPreset(1280, 720, 24, 82, "quality_720_24"),
        VideoPreset(1280, 720, 30, 82, "quality_720_30"),
        VideoPreset(1920, 1080, 20, 84, "quality_1080_20")
    )
    private lateinit var previewView: PreviewView
    private lateinit var statusView: TextView
    private lateinit var addressView: TextView
    private lateinit var pairingCodeView: TextView
    private lateinit var securityChallengeView: TextView
    private lateinit var performanceView: TextView
    private lateinit var adaptiveButton: Button
    private lateinit var modeButton: Button
    private lateinit var micButton: Button
    private lateinit var lensButton: Button
    private lateinit var qualityButton: Button
    private lateinit var streamButton: Button
    private lateinit var torchButton: Button
    private lateinit var liveBadge: TextView
    private lateinit var zoomBar: SeekBar
    private lateinit var updater: Updater
    private lateinit var receiver: ReceiverView
    private var switchToReceive: (Swap.Offer?) -> Unit = {}
    private val displayListener = object : DisplayManager.DisplayListener {
        override fun onDisplayAdded(displayId: Int) {}
        override fun onDisplayRemoved(displayId: Int) {}
        override fun onDisplayChanged(displayId: Int) {
            streamingService?.setTargetRotation(previewView.display?.rotation ?: return)
        }
    }
    private var streamingService: StreamingService? = null
    private var isBound = false
    private var micEnabled = false
    private var audioOnlyMode = false
    private var currentPresetIndex = 0
    private var adaptiveQualityEnabled = true
    private val uiHandler = Handler(Looper.getMainLooper())
    private val statsRunnable = object : Runnable {
        override fun run() {
            render()
            uiHandler.postDelayed(this, 1000L)
        }
    }
    private val permissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { result ->
        handlePermissionResult(result)
    }
    private var enableMicAfterPermission = false
    private var micEnableRetryScheduled = false
    private var micEnableRetryCount = 0
    private var pendingConnectQrContents: String? = null
    private var pendingQrScannerResume = false

    private val qrScanLauncher = registerForActivityResult(ScanContract()) { result ->
        pendingConnectQrContents = result.contents
        pendingQrScannerResume = true
        finishPendingQrScan()
    }

    private val connection = object : ServiceConnection {
        override fun onServiceConnected(name: ComponentName?, binder: IBinder?) {
            val local = binder as? StreamingService.LocalBinder ?: return
            streamingService = local.service()
            isBound = true
            streamingService?.setPreviewSurfaceProvider(previewView.surfaceProvider)
            streamingService?.setTargetRotation(previewView.display?.rotation ?: Surface.ROTATION_0)
            applyVideoPreset()
            micEnabled = streamingService?.isMicEnabled == true
            updateUiFromService()
            applyPendingMicrophoneEnable()
            finishPendingQrScan()
        }
        override fun onServiceDisconnected(name: ComponentName?) {
            streamingService = null
            isBound = false
            statusView.text = UiText.get(this@MainActivity, "camera_service_lost")
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        currentPresetIndex = settings().getInt("quality", 0).coerceIn(videoPresets.indices)
        adaptiveQualityEnabled = settings().getBoolean("adaptive", true)
        audioOnlyMode = settings().getBoolean("audio_only", false)
        updater = Updater(this)
        buildUi()
        getSystemService(DisplayManager::class.java).registerDisplayListener(displayListener, uiHandler)
        if (savedInstanceState == null) updater.check(manual = false)
        ensurePermissionsAndStart()
    }

    private fun buildUi() {
        window.addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        val scroll = ScrollView(this).apply {
            setBackgroundColor(BG)
            isVerticalScrollBarEnabled = false
            clipToPadding = false
            isFillViewport = true
        }
        val page = column().apply { setBackgroundColor(BG) }
        ViewCompat.setOnApplyWindowInsetsListener(page) { view, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or WindowInsetsCompat.Type.ime())
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
            insets
        }
        val root = column().apply { setPadding(dp(16), dp(12), dp(16), dp(22)) }
        scroll.addView(root)

        val header = row()
        val brand = column()
        brand.addView(label("WiCam", 28f, TEXT, true))
        brand.addView(label(UiText.get(this, "subtitle"), 9f, MUTED, true))
        header.addView(brand, LinearLayout.LayoutParams(0, -2, 1f))
        liveBadge = label(UiText.get(this, "off"), 11f, MUTED, true).apply {
            background = card(CARD, 18); setPadding(dp(12), dp(7), dp(12), dp(7))
        }
        header.addView(liveBadge)
        val languageButton = label("${(settings().getString("language", "en") ?: "en").uppercase()}  ▾", 11f, ACCENT, true).apply {
            background = card(TILE, 16); setPadding(dp(12), dp(9), dp(12), dp(9))
            setOnClickListener { chooseLanguage() }
        }
        header.addView(languageButton, LinearLayout.LayoutParams(-2, -2).apply { leftMargin = dp(8) })
        root.addView(header)

        statusView = label(UiText.get(this, "initializing"), 12f, MUTED).apply { setPadding(dp(2), dp(8), dp(2), dp(4)) }
        root.addView(statusView)

        val previewCard = column().apply {
            background = card(CARD, 22)
            setPadding(dp(12), dp(12), dp(12), dp(12))
        }
        val previewHeader = row()
        previewHeader.addView(label(UiText.get(this, "preview"), 10f, ACCENT, true),
            LinearLayout.LayoutParams(0, -2, 1f))
        previewHeader.addView(liveBadge.let { label(UiText.get(this, "preview_live_hint"), 9f, MUTED, true) })
        previewCard.addView(previewHeader)
        previewView = PreviewView(this).apply {
            implementationMode = PreviewView.ImplementationMode.PERFORMANCE
            scaleType = PreviewView.ScaleType.FIT_CENTER
            background = card(0xFF05090E.toInt(), 16)
            clipToOutline = true
        }
        val previewHeight = minOf((resources.displayMetrics.heightPixels * 0.46f).toInt(), dp(340)).coerceAtLeast(dp(200))
        previewCard.addView(previewView, LinearLayout.LayoutParams(-1, previewHeight).apply { topMargin = dp(10) })
        root.addView(previewCard, spaced(12))

        val zoomLabel = label(UiText.get(this, "zoom"), 10f, MUTED, true)
        root.addView(zoomLabel, spaced(8))
        root.addView(SeekBar(this).apply {
            max = 100
            contentDescription = UiText.get(this@MainActivity, "zoom")
            setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(bar: SeekBar?, value: Int, fromUser: Boolean) {
                    if (fromUser) streamingService?.setZoom(value / 100f)
                }
                override fun onStartTrackingTouch(bar: SeekBar?) {}
                override fun onStopTrackingTouch(bar: SeekBar?) {}
            })
            zoomBar = this
        })
        performanceView = label("", 10f, MUTED).apply { gravity = Gravity.CENTER }
        root.addView(performanceView)

        modeButton = tile(UiText.get(this, "camera_mode")) { toggleMediaMode() }
        root.addView(modeButton, spaced(10))
        streamButton = tile(UiText.get(this, "start_camera")) { toggleStreaming() }.apply {
            textSize = 16f; minHeight = dp(62); minimumHeight = dp(62); paint(this, ON)
        }
        root.addView(streamButton, spaced(8))

        micButton = tile(UiText.get(this, "mic_on")) { toggleMicrophone() }
        lensButton = tile(UiText.get(this, "rear_camera")) {
            streamingService?.let { it.switchCamera(); zoomBar.progress = 0; render() }
        }
        torchButton = tile(UiText.get(this, "flash_off")) {
            val service = streamingService ?: return@tile
            if (!service.setTorch(!service.isTorchOn)) toast(UiText.get(this, "camera_no_flash"))
            render()
        }
        qualityButton = tile(UiText.get(this, "quality")) { chooseQuality() }
        adaptiveButton = tile(UiText.get(this, "adaptive_on")) {
            adaptiveQualityEnabled = !adaptiveQualityEnabled
            settings().edit().putBoolean("adaptive", adaptiveQualityEnabled).apply()
            streamingService?.setAdaptiveQualityEnabled(adaptiveQualityEnabled)
            render()
        }
        root.addView(pair(micButton, lensButton), spaced(8))
        root.addView(pair(torchButton, qualityButton), spaced(8))
        root.addView(adaptiveButton, spaced(8))

        val pairing = column().apply {
            background = card(CARD, 22)
            setPadding(dp(16), dp(15), dp(16), dp(15))
        }
        pairing.addView(label(UiText.get(this, "pair_title"), 10f, ACCENT, true))
        pairing.addView(label(UiText.get(this, "pin_label"), 9f, MUTED, true), spaced(12))
        pairingCodeView = label("------", 34f, TEXT, true).apply {
            typeface = android.graphics.Typeface.MONOSPACE
            gravity = Gravity.CENTER
            letterSpacing = 0.12f
            background = card(FIELD, 14)
            setPadding(dp(8), dp(12), dp(8), dp(12))
        }
        pairing.addView(pairingCodeView, spaced(5))
        pairing.addView(label(UiText.get(this, "challenge_label"), 9f, MUTED, true), spaced(12))
        securityChallengeView = label(UiText.get(this, "challenge_wait"), 14f, ACCENT, true).apply {
            typeface = android.graphics.Typeface.MONOSPACE
            gravity = Gravity.CENTER
            background = card(FIELD, 14)
            setPadding(dp(10), dp(13), dp(10), dp(13))
        }
        pairing.addView(securityChallengeView, spaced(5))
        pairing.addView(label(UiText.get(this, "pair_instructions"), 11f, MUTED), spaced(10))
        addressView = label("", 10f, TEXT)
        pairing.addView(addressView, spaced(7))
        pairing.addView(pair(
            tile(UiText.get(this, "copy_pin")) { copyPairingCode() },
            tile(UiText.get(this, "new_pin")) {
                if (streamingService?.renewPairingCode() != null) render() else toast(UiText.get(this, "service_not_ready"))
            }), spaced(10))
        pairing.addView(tile(UiText.get(this, "scan_qr")) { startConnectQrScan() }, spaced(8))
        pairing.addView(tile(UiText.get(this, "obs")) { copyUrl() }, spaced(8))
        root.addView(pairing, spaced(14))

        root.addView(tile(UiText.get(this, "switch_receive")) {
            if (System.currentTimeMillis() - Swap.lastPoll > 4000) toast(UiText.get(this, "no_receiver"))
            else Swap.requested = true
        }, spaced(12))
        root.addView(tile("${UiText.get(this, "check_update")} · v${BuildConfig.VERSION_NAME}") { updater.check(manual = true) }, spaced(8))

        receiver = ReceiverView(this).apply { visibility = View.GONE }
        fun select(receiving: Boolean) {
            receiver.visibility = if (receiving) View.VISIBLE else View.GONE
            scroll.visibility = if (receiving) View.GONE else View.VISIBLE
            if (!receiving) receiver.stop()
        }
        page.addView(pair(tile(UiText.get(this, "send")) { select(false) }, tile(UiText.get(this, "receive")) { select(true) }),
            LinearLayout.LayoutParams(-1, -2).apply { leftMargin = dp(16); rightMargin = dp(16); topMargin = dp(8) })
        page.addView(scroll, LinearLayout.LayoutParams(-1, 0, 1f))
        page.addView(receiver, LinearLayout.LayoutParams(-1, 0, 1f))
        receiver.onSwap = { from ->
            select(false)
            ensurePermissionsAndStart()
            handOverWhenLive(from, 20)
        }
        switchToReceive = { offer ->
            select(true)
            streamingService?.stopStreamingNow()
            offer?.let { receiver.attach(it) }
        }
        setContentView(page)
    }

    private fun chooseLanguage() {
        if (streamingService?.isStreaming == true || (::receiver.isInitialized && receiver.isConnected())) {
            toast(UiText.get(this, "language_blocked"))
            return
        }
        AlertDialog.Builder(this)
            .setTitle(UiText.get(this, "choose_language"))
            .setItems(UiText.names.toTypedArray()) { _, which ->
                val code = UiText.codes.getOrNull(which) ?: "en"
                settings().edit().putString("language", code).apply()
                receiver.stop()
                buildUi()
                streamingService?.setPreviewSurfaceProvider(previewView.surfaceProvider)
                streamingService?.setTargetRotation(previewView.display?.rotation ?: Surface.ROTATION_0)
                render()
            }
            .show()
    }

    private fun handOverWhenLive(to: ReceiverView.Peer, tries: Int) {
        val service = streamingService
        if (service != null && service.isStreaming) {
            kotlin.concurrent.thread {
                Thread.sleep(500) // let the server socket open
                if (!receiver.handOver(to, service.sessionToken)) {
                    runOnUiThread {
                        toast(UiText.get(this, "reverse_not_ready"))
                        service.stopStreamingNow()
                        switchToReceive(null)
                        receiver.resume(to)
                    }
                }
            }
        } else if (tries > 0) uiHandler.postDelayed({ handOverWhenLive(to, tries - 1) }, 500)
        else toast(UiText.get(this, "camera_reverse_failed"))
    }

    private fun startConnectQrScan() {
        val service = streamingService
        if (service == null) {
            toast(UiText.get(this, "service_not_ready"))
            return
        }
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            ensurePermissionsAndStart()
            toast(UiText.get(this, "camera_permission_qr"))
            return
        }
        if (!service.pauseCameraForQrScan()) {
            toast(UiText.get(this, "stop_stream_before_qr"))
            return
        }
        val options = ScanOptions().apply {
            setDesiredBarcodeFormats(ScanOptions.QR_CODE)
            setPrompt(UiText.get(this@MainActivity, "qr_scan_prompt"))
            setBeepEnabled(false)
            setOrientationLocked(false)
            setBarcodeImageEnabled(false)
        }
        qrScanLauncher.launch(options)
    }

    private fun finishPendingQrScan() {
        val service = streamingService ?: return
        val raw = pendingConnectQrContents
        if (raw.isNullOrBlank()) {
            if (pendingQrScannerResume) {
                pendingQrScannerResume = false
                service.resumeCameraAfterQrScan()
            }
            return
        }
        pendingConnectQrContents = null
        pendingQrScannerResume = false
        try {
            val invite = service.parseConnectInvite(raw)
            AlertDialog.Builder(this)
                .setTitle(UiText.get(this, "qr_confirm_title"))
                .setMessage(UiText.get(this, "qr_confirm_message").replace("{name}", invite.desktopName).replace("{host}", invite.host).replace("{port}", invite.port.toString()))
                .setNegativeButton(UiText.get(this, "qr_deny"), null)
                .setPositiveButton(UiText.get(this, "qr_allow")) { _, _ ->
                    if (service.approveConnectInvite(invite)) {
                        toast(UiText.get(this, "qr_confirmed"))
                    } else {
                        toast(UiText.get(this, "qr_expired"))
                    }
                }
                .setOnDismissListener { service.resumeCameraAfterQrScan() }
                .show()
        } catch (error: Exception) {
            service.resumeCameraAfterQrScan()
            toast(UiText.get(this, "qr_invalid"))
        }
    }

    private fun chooseQuality() {
        AlertDialog.Builder(this)
            .setTitle(UiText.get(this, "quality_dialog_title"))
            .setSingleChoiceItems(videoPresets.map { UiText.get(this, it.labelKey) }.toTypedArray(), currentPresetIndex) { dialog, index ->
                currentPresetIndex = index
                settings().edit().putInt("quality", index).apply()
                applyVideoPreset()
                render()
                dialog.dismiss()
            }.show()
    }

    /** Single place that mirrors service state into the UI, including stops from the notification. */
    private fun render() {
        val service = streamingService ?: return
        val live = service.isStreaming
        liveBadge.text = if (live) "● ${UiText.get(this, "live")}" else "● ${UiText.get(this, "off")}" 
        liveBadge.setTextColor(if (live) ACCENT else MUTED)
        if (service.isStreaming) audioOnlyMode = service.isAudioOnly
        modeButton.text = if (audioOnlyMode) UiText.get(this, "audio_mode") else UiText.get(this, "camera_mode")
        paint(modeButton, if (audioOnlyMode) ON else TILE)
        previewView.visibility = if (audioOnlyMode) View.GONE else View.VISIBLE
        zoomBar.visibility = if (audioOnlyMode) View.GONE else View.VISIBLE
        performanceView.text = if (audioOnlyMode && live) UiText.get(this, "audio_only_info") else if (live) service.performanceSummary() else ""
        streamButton.text = if (live) "■ ${UiText.get(this, "stop_stream")}" else if (audioOnlyMode) "▶ ${UiText.get(this, "start_audio")}" else "▶ ${UiText.get(this, "start_camera")}" 
        paint(streamButton, if (live) DANGER else ON)
        micEnabled = service.isMicEnabled
        micButton.text = when {
            audioOnlyMode -> UiText.get(this, "mic_required")
            micEnabled -> UiText.get(this, "mic_off")
            else -> UiText.get(this, "mic_on")
        }
        micButton.isEnabled = !audioOnlyMode
        micButton.alpha = if (audioOnlyMode) 0.72f else 1.0f
        paint(micButton, if (micEnabled) ON else TILE)
        listOf(lensButton, torchButton, qualityButton, adaptiveButton).forEach { button ->
            button.isEnabled = !audioOnlyMode
            button.alpha = if (audioOnlyMode) 0.42f else 1.0f
        }
        lensButton.text = if (service.isFrontCamera) UiText.get(this, "front_camera") else UiText.get(this, "rear_camera")
        torchButton.text = if (service.isTorchOn) UiText.get(this, "flash_on") else UiText.get(this, "flash_off")
        paint(torchButton, if (service.isTorchOn) ON else TILE)
        qualityButton.text = UiText.get(this, videoPresets[currentPresetIndex].labelKey)
        adaptiveButton.text = if (adaptiveQualityEnabled) UiText.get(this, "adaptive_on") else UiText.get(this, "adaptive_off")
        paint(adaptiveButton, if (adaptiveQualityEnabled) ON else TILE)
        statusView.text = when {
            !live -> UiText.get(this, "status_stopped")
            audioOnlyMode && micEnabled -> UiText.get(this, "status_audio_live")
            audioOnlyMode -> UiText.get(this, "status_audio_wait")
            micEnabled -> UiText.get(this, "status_video_live")
            service.videoUrl.isNotBlank() -> UiText.get(this, "status_video_only")
            else -> UiText.get(this, "status_usb")
        }
        updatePairingDisplay(service)
        securityChallengeView.text = service.securityChallengeDisplay.ifBlank {
            UiText.get(this, "challenge_wait")
        }
    }

    private fun settings() = getSharedPreferences("wicam", MODE_PRIVATE)
    private fun toast(message: String) = Toast.makeText(this, message, Toast.LENGTH_SHORT).show()
    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()
    private fun column() = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
    private fun row() = LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL }
    private fun spaced(top: Int) = LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(top) }
    private fun card(color: Int, radius: Int) = GradientDrawable().apply { setColor(color); cornerRadius = dp(radius).toFloat() }
    private fun label(value: String, size: Float, color: Int, bold: Boolean = false) = TextView(this).apply {
        text = value; textSize = size.coerceAtLeast(11f); setTextColor(color)
        if (bold) setTypeface(typeface, android.graphics.Typeface.BOLD)
    }
    private fun paint(button: Button, color: Int) { button.background = card(color, 16) }
    private fun tile(value: String, action: () -> Unit) = Button(this).apply {
        text = value; textSize = 14f; isAllCaps = false; setTextColor(TEXT)
        minHeight = dp(58); minimumHeight = dp(58); stateListAnimator = null
        setPadding(dp(16), dp(12), dp(16), dp(12))
        paint(this, TILE)
        setOnClickListener { action() }
    }
    private fun pair(left: Button, right: Button) = row().apply {
        addView(left, LinearLayout.LayoutParams(0, -2, 1f).apply { rightMargin = dp(4) })
        addView(right, LinearLayout.LayoutParams(0, -2, 1f).apply { leftMargin = dp(4) })
    }

    private fun ensurePermissionsAndStart() {
        val required = mutableListOf(
            if (audioOnlyMode) Manifest.permission.RECORD_AUDIO else Manifest.permission.CAMERA
        )
        if (Build.VERSION.SDK_INT >= 33) required.add(Manifest.permission.POST_NOTIFICATIONS)
        val missing = required.filter {
            ContextCompat.checkSelfPermission(this, it) != PackageManager.PERMISSION_GRANTED
        }
        if (missing.isNotEmpty()) {
            permissionLauncher.launch(missing.toTypedArray())
        } else {
            startStreamingService()
        }
    }

    private fun handlePermissionResult(result: Map<String, Boolean>) {
        if (audioOnlyMode && !hasMicrophonePermission()) {
            enableMicAfterPermission = false
            statusView.text = UiText.get(this, "audio_only_permission")
            return
        }
        if (!audioOnlyMode && !hasCameraPermission()) {
            enableMicAfterPermission = false
            statusView.text = UiText.get(this, "camera_permission_start")
            return
        }

        if (result[Manifest.permission.RECORD_AUDIO] == true && hasMicrophonePermission()) {
            enableMicAfterPermission = true
            micEnableRetryCount = 0
        }

        // Microphone and notification permissions are optional: camera streaming
        // must still start when either of those permissions is denied.
        if (streamingService?.isStreaming == true) {
            applyPendingMicrophoneEnable()
        } else {
            startStreamingService()
        }

        if (!audioOnlyMode && !hasMicrophonePermission()) {
            Toast.makeText(this, UiText.get(this, "mic_denied_camera_ok"), Toast.LENGTH_LONG).show()
        }
    }

    private fun hasCameraPermission(): Boolean =
        ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED

    private fun applyPendingMicrophoneEnable() {
        if (!enableMicAfterPermission) return
        if (!hasMicrophonePermission()) {
            enableMicAfterPermission = false
            micEnableRetryCount = 0
            return
        }

        val service = streamingService ?: return
        if (!service.isStreaming) {
            // CameraX/HTTP startup is asynchronous. Retry briefly rather than
            // silently losing the user's microphone-enable action.
            if (micEnableRetryCount >= 20) {
                enableMicAfterPermission = false
                micEnableRetryCount = 0
                Toast.makeText(this, UiText.get(this, "camera_service_unavailable"), Toast.LENGTH_LONG).show()
                return
            }
            if (!micEnableRetryScheduled) {
                micEnableRetryScheduled = true
                micEnableRetryCount++
                uiHandler.postDelayed({
                    micEnableRetryScheduled = false
                    applyPendingMicrophoneEnable()
                }, 250L)
            }
            return
        }

        enableMicAfterPermission = false
        micEnableRetryCount = 0
        if (service.setMicEnabled(true)) {
            micEnabled = service.isMicEnabled
            micButton.text = if (micEnabled) UiText.get(this, "mic_off") else UiText.get(this, "mic_on")
            statusView.text = if (micEnabled) {
                UiText.get(this, "mic_streaming")
            } else {
                UiText.get(this, "mic_enable_failed")
            }
        } else {
            micEnabled = false
            micButton.text = UiText.get(this, "mic_on")
            Toast.makeText(this, UiText.get(this, "mic_enable_failed"), Toast.LENGTH_LONG).show()
        }
    }

    private fun startStreamingService() {
        val intent = Intent(this, StreamingService::class.java)
            .setAction(StreamingService.ACTION_START)
            .putExtra(StreamingService.EXTRA_AUDIO_ONLY, audioOnlyMode)
        try {
            ContextCompat.startForegroundService(this, intent)
            if (!isBound) isBound = bindService(intent, connection, Context.BIND_AUTO_CREATE)
            statusView.text = if (audioOnlyMode) UiText.get(this, "audio_starting") else UiText.get(this, "camera_starting")
            streamButton.text = UiText.get(this, "stream_starting")
            uiHandler.postDelayed({
                if (!isFinishing) {
                    applyPendingMicrophoneEnable()
                    updateUiFromService()
                }
            }, 400L)
        } catch (error: Exception) {
            statusView.text = UiText.get(this, "start_error").replace("{reason}", error.localizedMessage ?: "unknown error")
        }
    }

    private fun toggleStreaming() {
        val service = streamingService
        if (service?.isStreaming == true) {
            service.stopStreamingNow()
        } else {
            ensurePermissionsAndStart()
        }
        render()
    }

    private fun toggleMediaMode() {
        audioOnlyMode = !audioOnlyMode
        settings().edit().putBoolean("audio_only", audioOnlyMode).apply()
        val service = streamingService
        val restartStreaming = service?.isStreaming == true
        // Stop first so render() cannot mirror the old service mode over the user's new choice.
        if (restartStreaming) service?.stopStreamingNow()
        render()
        if (restartStreaming) {
            statusView.text = UiText.get(this, "mode_switching")
            uiHandler.postDelayed({
                if (!isFinishing) ensurePermissionsAndStart()
            }, 450L)
        }
    }

    private fun applyVideoPreset() {
        val preset = videoPresets[currentPresetIndex]
        streamingService?.setVideoQuality(preset.width, preset.height, preset.fps, preset.jpegQuality)
    }

    private fun hasMicrophonePermission(): Boolean =
        ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

    private fun toggleMicrophone() {
        if (audioOnlyMode) {
            Toast.makeText(this, UiText.get(this, "mic_required_audio_only"), Toast.LENGTH_SHORT).show()
            return
        }
        val service = streamingService
        if (service == null) {
            Toast.makeText(this, UiText.get(this, "service_not_ready"), Toast.LENGTH_SHORT).show()
            return
        }
        val currentlyEnabled = service.isMicEnabled
        if (!currentlyEnabled && !hasMicrophonePermission()) {
            settings().edit().putBoolean("mic", true).apply()
            enableMicAfterPermission = true
            micEnableRetryCount = 0
            permissionLauncher.launch(arrayOf(Manifest.permission.RECORD_AUDIO))
            return
        }
        val next = !currentlyEnabled
        settings().edit().putBoolean("mic", next).apply()
        if (service.setMicEnabled(next)) {
            micEnabled = next
            micButton.text = if (micEnabled) UiText.get(this, "mic_off") else UiText.get(this, "mic_on")
            statusView.text = if (micEnabled) UiText.get(this, "mic_streaming") else UiText.get(this, "mic_disabled")
        } else Toast.makeText(this, UiText.get(this, "mic_enable_failed"), Toast.LENGTH_LONG).show()
    }

    private fun copyPairingCode() {
        val code = streamingService?.currentPairingCode.orEmpty()
        if (code.length != 6) {
            Toast.makeText(this, UiText.get(this, "pin_not_ready"), Toast.LENGTH_SHORT).show()
            return
        }
        val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        clipboard.setPrimaryClip(ClipData.newPlainText("WiCam pairing PIN", code))
        Toast.makeText(this, UiText.get(this, "pin_copied"), Toast.LENGTH_SHORT).show()
    }

    private fun updatePairingDisplay(service: StreamingService) {
        val remaining = service.pairingCodeRemainingSeconds
        pairingCodeView.text = service.currentPairingCode.chunked(3).joinToString(" ")
        addressView.text = buildString {
            append(if (service.localAddress.isNotBlank()) UiText.get(this@MainActivity, "wifi_ip").replace("{ip}", service.localAddress) else UiText.get(this@MainActivity, "network_usb_only"))
            append(" · ")
            append(UiText.get(this@MainActivity, "pin_expires").replace("{time}", "${remaining / 60}:${String.format(java.util.Locale.US, "%02d", remaining % 60)}"))
            if (service.pairingJustSucceeded) append(" · ${UiText.get(this@MainActivity, "pairing_success")}")
        }
    }

    private fun copyUrl() {
        val url = streamingService?.obsBrowserUrl.orEmpty()
        if (url.startsWith("https://")) {
            val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            clipboard.setPrimaryClip(ClipData.newPlainText("WiCam OBS Browser Source", url))
            Toast.makeText(this, UiText.get(this, "obs_url_copied"), Toast.LENGTH_SHORT).show()
        } else Toast.makeText(
            this,
            UiText.get(this, "obs_url_missing"),
            Toast.LENGTH_LONG
        ).show()
    }

    private fun updateUiFromService() {
        streamingService?.setAdaptiveQualityEnabled(adaptiveQualityEnabled)
        render()
    }

    override fun onDestroy() {
        getSystemService(DisplayManager::class.java).unregisterDisplayListener(displayListener)
        super.onDestroy()
    }

    override fun onStart() {
        super.onStart()
        Swap.listener = { switchToReceive(it) }
        val offer = Swap.pending
        Swap.pending = null
        if (offer != null) uiHandler.post { switchToReceive(offer) } else receiver.unpause()
        val intent = Intent(this, StreamingService::class.java)
        if (!isBound && ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            isBound = bindService(intent, connection, Context.BIND_AUTO_CREATE)
        }
    }

    override fun onResume() {
        super.onResume()
        updater.resumePending()
        uiHandler.removeCallbacks(statsRunnable)
        uiHandler.post(statsRunnable)
        if (::previewView.isInitialized) {
            streamingService?.let { service ->
                service.setTargetRotation(previewView.display?.rotation ?: Surface.ROTATION_0)
                updateUiFromService()
            }
        }
    }

    override fun onStop() {
        uiHandler.removeCallbacks(statsRunnable)
        Swap.listener = null
        Swap.requested = false
        receiver.pause()
        streamingService?.setPreviewSurfaceProvider(null)
        if (isBound) {
            unbindService(connection)
            isBound = false
        }
        streamingService = null
        super.onStop()
    }
}
