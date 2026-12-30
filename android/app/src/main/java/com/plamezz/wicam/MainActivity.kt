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
    private lateinit var performanceView: TextView
    private lateinit var adaptiveButton: Button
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
        pairing.addView(label("Mã bảo mật (đối chiếu khi ghép đôi): ${Tls.code}", 13f, TEXT, true))
        pairing.addView(label("Trên WiCam PC, chọn USB ADB hoặc Wi-Fi, nhập 6 số này rồi nhấn Ghép đôi. PIN chỉ dùng một lần.", 12f, MUTED))
        addressView = label("Đang kiểm tra địa chỉ mạng...", 12f, TEXT)
        pairing.addView(addressView, spaced(6))
        pairing.addView(pair(
            tile("Sao chép PIN") { copyPairingCode() },
            tile("Tạo PIN mới") {
                if (streamingService?.renewPairingCode() != null) render() else toast("Dịch vụ chưa sẵn sàng.")
            }), spaced(8))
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
        performanceView.text = if (live) service.performanceSummary() else ""
        streamButton.text = if (live) "■ Dừng phát" else "▶ Bắt đầu phát"
        paint(streamButton, if (live) DANGER else ON)
        micEnabled = service.isMicEnabled
        micButton.text = if (micEnabled) "Tắt microphone" else "Bật microphone"
        paint(micButton, if (micEnabled) ON else CARD)
        lensButton.text = if (service.isFrontCamera) "Camera trước" else "Camera sau"
        torchButton.text = if (service.isTorchOn) "Đèn flash: BẬT" else "Đèn flash: TẮT"
        paint(torchButton, if (service.isTorchOn) ON else CARD)
        qualityButton.text = videoPresets[currentPresetIndex].label
        adaptiveButton.text = if (adaptiveQualityEnabled) "Tự tối ưu: BẬT" else "Tự tối ưu: TẮT"
        paint(adaptiveButton, if (adaptiveQualityEnabled) ON else CARD)
        statusView.text = when {
            !live -> "Đang dừng. Nhấn Bắt đầu phát để kết nối lại."
            micEnabled -> "Microphone đang truyền qua Wi-Fi hoặc USB ADB."
            service.videoUrl.isNotBlank() -> "Đang phát · kết nối qua Wi-Fi hoặc USB ADB."
            else -> "Đang phát · USB ADB vẫn dùng được dù không có Wi-Fi."
        }
        updatePairingDisplay(service)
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
        val required = mutableListOf(Manifest.permission.CAMERA, Manifest.permission.RECORD_AUDIO)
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
        if (!hasCameraPermission()) {
            enableMicAfterPermission = false
            statusView.text = "Cần quyền Camera để khởi động WiCam."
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

        if (!hasMicrophonePermission()) {
            Toast.makeText(
                this,
                "Chưa cấp quyền microphone. Hình ảnh vẫn hoạt động bình thường.",
                Toast.LENGTH_LONG
            ).show()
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
        try {
            ContextCompat.startForegroundService(this, intent)
            if (!isBound) isBound = bindService(intent, connection, Context.BIND_AUTO_CREATE)
            statusView.text = "Đang bật camera và máy chủ Wi-Fi / USB..."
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

    private fun applyVideoPreset() {
        val preset = videoPresets[currentPresetIndex]
        streamingService?.setVideoQuality(preset.width, preset.height, preset.fps, preset.jpegQuality)
    }

    private fun hasMicrophonePermission(): Boolean =
        ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

    private fun toggleMicrophone() {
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
