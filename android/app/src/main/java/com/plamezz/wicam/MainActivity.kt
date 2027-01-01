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
        val ON = 0xFF1F6F5B.toInt()
        val DANGER = 0xFF9B3B48.toInt()
        val TEXT = 0xFFF2F5F8.toInt()
        val MUTED = 0xFF93A3B8.toInt()
        val ACCENT = 0xFF6EE7C0.toInt()
    }
    private data class VideoPreset(val width: Int, val height: Int, val fps: Int, val jpegQuality: Int, val label: String)
    private val videoPresets = listOf(
        VideoPreset(854, 480, 24, 76, "480p · 24 FPS · Cân bằng"),
        VideoPreset(640, 360, 24, 72, "360p · 24 FPS · Mượt"),
        VideoPreset(960, 540, 24, 80, "540p · 24 FPS"),
        VideoPreset(1280, 720, 24, 82, "720p · 24 FPS · Nét"),
        VideoPreset(1280, 720, 30, 82, "720p · 30 FPS · Mượt"),
        VideoPreset(1920, 1080, 20, 84, "1080p · 20 FPS · Chất lượng")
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
            statusView.text = "Mất kết nối với dịch vụ camera."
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
        }
        // Android 15 draws edge-to-edge: keep content clear of system bars and cutouts.
        val page = column().apply { setBackgroundColor(BG) }
        ViewCompat.setOnApplyWindowInsetsListener(page) { view, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or WindowInsetsCompat.Type.ime())
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
            insets
        }
        val root = column().apply { setPadding(dp(14), dp(12), dp(14), dp(18)) }
        scroll.addView(root)

        val header = row()
        header.addView(label("WiCam", 26f, TEXT, true), LinearLayout.LayoutParams(0, -2, 1f))
        liveBadge = label("● OFF", 12f, MUTED, true).apply {
            background = card(CARD, 20); setPadding(dp(12), dp(6), dp(12), dp(6))
        }
        header.addView(liveBadge)
        root.addView(header)
        statusView = label("Đang khởi tạo...", 13f, MUTED)
        root.addView(statusView, spaced(6))

        previewView = PreviewView(this).apply {
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
            scaleType = PreviewView.ScaleType.FIT_CENTER
            background = card(0xFF000000.toInt(), 20)
            clipToOutline = true
        }
        val previewHeight = minOf(resources.displayMetrics.heightPixels * 6 / 10, dp(250))
        root.addView(previewView, LinearLayout.LayoutParams(-1, previewHeight).apply { topMargin = dp(10) })
        root.addView(SeekBar(this).apply {
            max = 100
            contentDescription = "Thu phóng"
            setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(bar: SeekBar?, value: Int, fromUser: Boolean) {
                    if (fromUser) streamingService?.setZoom(value / 100f)
                }
                override fun onStartTrackingTouch(bar: SeekBar?) {}
                override fun onStopTrackingTouch(bar: SeekBar?) {}
            })
            zoomBar = this
        }, spaced(8))
        performanceView = label("", 11f, MUTED).apply { gravity = Gravity.CENTER }
        root.addView(performanceView, spaced(2))
        modeButton = tile("Chế độ: Camera + microphone") { toggleMediaMode() }
        root.addView(modeButton, spaced(8))

        streamButton = tile("Bắt đầu phát") { toggleStreaming() }
        micButton = tile("Bật microphone") { toggleMicrophone() }
        lensButton = tile("Camera sau") {
            streamingService?.let { it.switchCamera(); zoomBar.progress = 0; render() }
        }
        torchButton = tile("Đèn flash") {
            val service = streamingService ?: return@tile
            if (!service.setTorch(!service.isTorchOn)) toast("Camera này không có đèn flash.")
            render()
        }
        qualityButton = tile("Chất lượng") { chooseQuality() }
        adaptiveButton = tile("Tự tối ưu") {
            adaptiveQualityEnabled = !adaptiveQualityEnabled
            settings().edit().putBoolean("adaptive", adaptiveQualityEnabled).apply()
            streamingService?.setAdaptiveQualityEnabled(adaptiveQualityEnabled)
            render()
        }
        listOf(streamButton to micButton, lensButton to torchButton, qualityButton to adaptiveButton)
            .forEach { (left, right) -> root.addView(pair(left, right), spaced(8)) }

        val pairing = column().apply { background = card(CARD, 20); setPadding(dp(14), dp(12), dp(14), dp(12)) }
        pairing.addView(label("GHÉP ĐÔI AN TOÀN", 11f, MUTED, true))
        pairingCodeView = label("------", 34f, ACCENT, true).apply {
            typeface = android.graphics.Typeface.MONOSPACE; gravity = Gravity.CENTER; letterSpacing = 0.2f
        }
        pairing.addView(pairingCodeView, spaced(4))
        pairing.addView(label("XÁC MINH PHIÊN · 4 MÃ THAY ĐỔI MỖI LẦN", 12f, TEXT, true), spaced(8))
        securityChallengeView = label(
            "Chờ thiết bị khác yêu cầu kết nối. Bốn mã phiên sẽ xuất hiện tại đây.",
            13f, ACCENT, true
        ).apply { typeface = android.graphics.Typeface.MONOSPACE; gravity = Gravity.CENTER; setPadding(dp(4), dp(10), dp(4), dp(10)) }
        pairing.addView(securityChallengeView, spaced(4))
        pairing.addView(label("Wi-Fi: trên WiCam PC chọn Kết nối nhanh bằng QR, sau đó quét mã tại đây và xác nhận tên máy tính. Trên WiCam PC, chọn USB ADB hoặc Wi-Fi; USB ADB và phiên bản cũ vẫn dùng PIN dùng một lần và chọn mã được đánh dấu ◆ trong bốn mã xác minh như trước.", 12f, MUTED))
        addressView = label("Đang kiểm tra địa chỉ mạng...", 12f, TEXT)
        pairing.addView(addressView, spaced(6))
        pairing.addView(pair(
            tile("Sao chép PIN") { copyPairingCode() },
            tile("Tạo PIN mới") {
                if (streamingService?.renewPairingCode() != null) render() else toast("Dịch vụ chưa sẵn sàng.")
            }), spaced(8))
        pairing.addView(tile("Quét QR từ WiCam PC") { startConnectQrScan() }, spaced(8))
        pairing.addView(tile("Sao chép URL cho OBS") { copyUrl() }, spaced(8))
        root.addView(pairing, spaced(12))

        root.addView(tile("⇄ Đảo chiều (chuyển sang nhận)") {
            if (System.currentTimeMillis() - Swap.lastPoll > 4000) toast("Chưa có máy WiCam nào đang nhận.")
            else Swap.requested = true
        }, spaced(12))
        root.addView(tile("Kiểm tra cập nhật · v${BuildConfig.VERSION_NAME}") { updater.check(manual = true) }, spaced(12))
        receiver = ReceiverView(this).apply { visibility = View.GONE }
        fun select(receiving: Boolean) {
            receiver.visibility = if (receiving) View.VISIBLE else View.GONE
            scroll.visibility = if (receiving) View.GONE else View.VISIBLE
            if (!receiving) receiver.stop()
        }
        page.addView(pair(tile("Gửi") { select(false) }, tile("Nhận") { select(true) }))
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

    private fun handOverWhenLive(to: ReceiverView.Peer, tries: Int) {
        val service = streamingService
        if (service != null && service.isStreaming) {
            kotlin.concurrent.thread {
                Thread.sleep(500) // let the server socket open
                if (!receiver.handOver(to, service.sessionToken)) {
                    runOnUiThread {
                        toast("Máy kia chưa sẵn sàng đảo chiều. Hãy mở WiCam trên máy đó và thử lại.")
                        service.stopStreamingNow()
                        switchToReceive(null)
                        receiver.resume(to)
                    }
                }
            }
        } else if (tries > 0) uiHandler.postDelayed({ handOverWhenLive(to, tries - 1) }, 500)
        else toast("Chưa bật được camera để đảo chiều.")
    }

    private fun startConnectQrScan() {
        val service = streamingService
        if (service == null) {
            toast("WiCam đang khởi tạo. Hãy thử lại sau.")
            return
        }
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            ensurePermissionsAndStart()
            toast("Cần cấp quyền camera để quét QR.")
            return
        }
        if (!service.pauseCameraForQrScan()) {
            toast("Hãy ngắt phiên camera hiện tại trước khi quét QR.")
            return
        }
        val options = ScanOptions().apply {
            setDesiredBarcodeFormats(ScanOptions.QR_CODE)
            setPrompt("Quét mã WiCam Connect trên máy tính")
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
                .setTitle("Xác nhận WiCam Connect")
                .setMessage("Máy tính \"${invite.desktopName}\" đang yêu cầu ghép đôi.\n\nĐịa chỉ: ${invite.host}:${invite.port}\nMã mời có hiệu lực ngắn hạn và chỉ dùng một lần. Chỉ chấp nhận nếu bạn đang tự ghép đôi với máy tính này.")
                .setNegativeButton("Từ chối", null)
                .setPositiveButton("Cho phép ghép đôi") { _, _ ->
                    if (service.approveConnectInvite(invite)) {
                        toast("Đã xác nhận QR. Hoàn tất mã xác minh trên WiCam PC.")
                    } else {
                        toast("Mã QR đã dùng, hết hạn hoặc không hợp lệ.")
                    }
                }
                .setOnDismissListener { service.resumeCameraAfterQrScan() }
                .show()
        } catch (error: Exception) {
            service.resumeCameraAfterQrScan()
            toast(error.message ?: "Mã QR không hợp lệ.")
        }
    }

    private fun chooseQuality() {
        AlertDialog.Builder(this)
            .setTitle("Chất lượng phát")
            .setSingleChoiceItems(videoPresets.map { it.label }.toTypedArray(), currentPresetIndex) { dialog, index ->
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
        liveBadge.text = if (live) "● LIVE" else "● OFF"
        liveBadge.setTextColor(if (live) ACCENT else MUTED)
        if (service.isStreaming) audioOnlyMode = service.isAudioOnly
        modeButton.text = if (audioOnlyMode) "Chế độ: Chỉ truyền âm thanh" else "Chế độ: Camera + microphone"
        paint(modeButton, if (audioOnlyMode) ON else TILE)
        previewView.visibility = if (audioOnlyMode) View.GONE else View.VISIBLE
        zoomBar.visibility = if (audioOnlyMode) View.GONE else View.VISIBLE
        performanceView.text = if (audioOnlyMode && live) "AUDIO ONLY · Không khởi tạo hoặc truyền hình ảnh" else if (live) service.performanceSummary() else ""
        streamButton.text = if (live) "■ Dừng phát" else if (audioOnlyMode) "▶ Bắt đầu truyền âm thanh" else "▶ Bắt đầu phát camera"
        paint(streamButton, if (live) DANGER else ON)
        micEnabled = service.isMicEnabled
        micButton.text = when {
            audioOnlyMode -> "Microphone bắt buộc"
            micEnabled -> "Tắt microphone"
            else -> "Bật microphone"
        }
        micButton.isEnabled = !audioOnlyMode
        micButton.alpha = if (audioOnlyMode) 0.72f else 1.0f
        paint(micButton, if (micEnabled) ON else CARD)
        listOf(lensButton, torchButton, qualityButton, adaptiveButton).forEach { button ->
            button.isEnabled = !audioOnlyMode
            button.alpha = if (audioOnlyMode) 0.42f else 1.0f
        }
        lensButton.text = if (service.isFrontCamera) "Camera trước" else "Camera sau"
        torchButton.text = if (service.isTorchOn) "Đèn flash: BẬT" else "Đèn flash: TẮT"
        paint(torchButton, if (service.isTorchOn) ON else CARD)
        qualityButton.text = videoPresets[currentPresetIndex].label
        adaptiveButton.text = if (adaptiveQualityEnabled) "Tự tối ưu: BẬT" else "Tự tối ưu: TẮT"
        paint(adaptiveButton, if (adaptiveQualityEnabled) ON else CARD)
        statusView.text = when {
            !live -> "Đang dừng. Nhấn nút phát để kết nối lại."
            audioOnlyMode && micEnabled -> "Chỉ microphone đang truyền qua Wi-Fi hoặc USB ADB."
            audioOnlyMode -> "Chế độ âm thanh đang bật nhưng microphone chưa hoạt động."
            micEnabled -> "Camera và microphone đang truyền qua Wi-Fi hoặc USB ADB."
            service.videoUrl.isNotBlank() -> "Camera đang phát · kết nối qua Wi-Fi hoặc USB ADB."
            else -> "Đang phát · USB ADB vẫn dùng được dù không có Wi-Fi."
        }
        updatePairingDisplay(service)
        securityChallengeView.text = service.securityChallengeDisplay.ifBlank {
            "Chưa có yêu cầu xác minh phiên mới."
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
        text = value; textSize = size; setTextColor(color)
        if (bold) setTypeface(typeface, android.graphics.Typeface.BOLD)
    }
    private fun paint(button: Button, color: Int) { button.background = card(color, 16) }
    private fun tile(value: String, action: () -> Unit) = Button(this).apply {
        text = value; textSize = 13f; isAllCaps = false; setTextColor(TEXT)
        minHeight = dp(52); stateListAnimator = null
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
            statusView.text = "Chế độ chỉ âm thanh cần quyền Microphone."
            return
        }
        if (!audioOnlyMode && !hasCameraPermission()) {
            enableMicAfterPermission = false
            statusView.text = "Cần quyền Camera để khởi động chế độ hình ảnh."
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
            Toast.makeText(this, "Chưa cấp quyền microphone. Camera vẫn hoạt động bình thường.", Toast.LENGTH_LONG).show()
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
                Toast.makeText(this, "Dịch vụ camera chưa sẵn sàng. Hãy thử bật microphone lại.", Toast.LENGTH_LONG).show()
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
            micButton.text = if (micEnabled) "Tắt microphone" else "Bật microphone"
            statusView.text = if (micEnabled) {
                "Microphone đang truyền qua Wi-Fi hoặc USB ADB."
            } else {
                "Không thể bật microphone."
            }
        } else {
            micEnabled = false
            micButton.text = "Bật microphone"
            Toast.makeText(this, "Không bật được microphone. Kiểm tra quyền và thiết bị.", Toast.LENGTH_LONG).show()
        }
    }

    private fun startStreamingService() {
        val intent = Intent(this, StreamingService::class.java)
            .setAction(StreamingService.ACTION_START)
            .putExtra(StreamingService.EXTRA_AUDIO_ONLY, audioOnlyMode)
        try {
            ContextCompat.startForegroundService(this, intent)
            if (!isBound) isBound = bindService(intent, connection, Context.BIND_AUTO_CREATE)
            statusView.text = if (audioOnlyMode) "Đang bật microphone và máy chủ Wi-Fi / USB..." else "Đang bật camera và máy chủ Wi-Fi / USB..."
            streamButton.text = "Đang khởi động..."
            uiHandler.postDelayed({
                if (!isFinishing) {
                    applyPendingMicrophoneEnable()
                    updateUiFromService()
                }
            }, 400L)
        } catch (error: Exception) {
            statusView.text = "Không thể khởi động: ${error.localizedMessage}"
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
            statusView.text = "Đang đổi chế độ truyền..."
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
            Toast.makeText(this, "Microphone là nguồn bắt buộc trong chế độ chỉ âm thanh.", Toast.LENGTH_SHORT).show()
            return
        }
        val service = streamingService
        if (service == null) {
            Toast.makeText(this, "Dịch vụ camera chưa sẵn sàng.", Toast.LENGTH_SHORT).show()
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
            micButton.text = if (micEnabled) "Tắt microphone" else "Bật microphone"
            statusView.text = if (micEnabled) "Microphone đang truyền qua Wi-Fi hoặc USB ADB." else "Đã tắt truyền microphone."
        } else Toast.makeText(this, "Không bật được microphone. Kiểm tra quyền và thiết bị.", Toast.LENGTH_LONG).show()
    }

    private fun copyPairingCode() {
        val code = streamingService?.currentPairingCode.orEmpty()
        if (code.length != 6) {
            Toast.makeText(this, "PIN chưa sẵn sàng.", Toast.LENGTH_SHORT).show()
            return
        }
        val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        clipboard.setPrimaryClip(ClipData.newPlainText("WiCam pairing PIN", code))
        Toast.makeText(this, "Đã sao chép PIN ghép đôi.", Toast.LENGTH_SHORT).show()
    }

    private fun updatePairingDisplay(service: StreamingService) {
        val remaining = service.pairingCodeRemainingSeconds
        pairingCodeView.text = service.currentPairingCode.chunked(3).joinToString(" ")
        addressView.text = buildString {
            append(if (service.localAddress.isNotBlank()) "IP Wi-Fi: ${service.localAddress}" else "Không có Wi-Fi IP · USB ADB vẫn có thể kết nối qua cáp")
            append(" · PIN hết hạn sau ${remaining / 60}:${String.format(java.util.Locale.US, "%02d", remaining % 60)}")
            if (service.pairingJustSucceeded) append(" · ĐÃ GHÉP ĐÔI THÀNH CÔNG")
        }
    }

    private fun copyUrl() {
        val url = streamingService?.obsBrowserUrl.orEmpty()
        if (url.startsWith("https://")) {
            val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            clipboard.setPrimaryClip(ClipData.newPlainText("WiCam OBS Browser Source", url))
            Toast.makeText(this, "Đã sao chép URL OBS Browser Source", Toast.LENGTH_SHORT).show()
        } else Toast.makeText(
            this,
            "Chưa có URL Wi-Fi. Với USB ADB, ghép đôi trên WiCam Windows rồi sao chép URL OBS từ máy tính.",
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
